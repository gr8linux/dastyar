# Dastyar · دستیار

A local Persian voice assistant with a browser chat interface and a Linux command-line client. Speak Persian, review a transcript, or have a hands-free conversation with spoken replies.

دستیار یک دستیار صوتی محلی برای گفت‌وگو به زبان فارسی است. می‌توانید پیام خود را تایپ کنید، با میکروفون بگویید یا در حالت مکالمهٔ بدون دخالت دست، پاسخ را بشنوید.

The web app runs speech recognition, chat and speech synthesis on your machine. It downloads models during setup. Inference uses the local chat service and Ollama. CPU response times vary, especially when models first load. Transcripts and answers can be wrong.

| Web component | Default | Alternative |
| --- | --- | --- |
| Speech recognition | [Nava](https://huggingface.co/Nimruz/Nava-ct2) for Persian | [Whisper Small](https://huggingface.co/Systran/faster-whisper-small) for speed |
| Chat | [Qwen3 8B](https://ollama.com/library/qwen3:8b) via Ollama | Other models installed in the same Ollama instance |
| Speech synthesis | [Mana Persian](https://huggingface.co/MahtaFetrat/Mana-Persian-Piper) via [Piper](https://github.com/OHF-Voice/piper1-gpl) | Text-only replies for typed messages |

## Run the web app

Start from the repository root with Docker, kind and kubectl installed. Use a Linux x86-64 host with enough space for several gigabytes of downloads, Docker layers and the kind node. The [manifest](k8s/dastyar.yaml) requests 7 GiB of RAM across both pods, allows up to 14 GiB and uses a 16 GiB persistent volume for Ollama. Leave additional memory for Kubernetes and the operating system.

Create a local cluster once. If you already have a kind cluster, set `CLUSTER` to its name and skip the creation command.

```sh
CLUSTER=dastyar
kind create cluster --name "$CLUSTER"
```

Build and deploy in the same terminal. The image tag must match the manifest because the chat pod uses a locally loaded image.

```sh
docker build -t dastyar-chat:voice-v2 .
kind load docker-image dastyar-chat:voice-v2 --name "$CLUSTER"
kubectl --context "kind-$CLUSTER" apply -f k8s/dastyar.yaml
kubectl --context "kind-$CLUSTER" -n dastyar-test rollout status deployment/ollama --timeout=20m
kubectl --context "kind-$CLUSTER" -n dastyar-test rollout status deployment/dastyar-chat --timeout=20m
kubectl --context "kind-$CLUSTER" -n dastyar-test port-forward --address 127.0.0.1 service/dastyar-chat 8080:8080
```

Keep the terminal open and visit [Dastyar on localhost](http://127.0.0.1:8080/). The first startup downloads Qwen3 into the volume. The chat image already contains the speech models. A separate host Ollama installation is unnecessary for this path.

### Choose a conversation mode

| Control | Behavior |
| --- | --- |
| **Hands-free** | Speak and pause for about one second. Wait for **Listening** before each new turn. Use **Skip reply** or enable **Interrupt by voice** with headphones. |
| **Talk** | Take turns speaking. The session ends after 15 seconds of silence while listening. |
| **Microphone** | Click to start and stop dictation. Review the text and press Send. |
| **Read aloud** | Replay a reply. **Typed voice** enables automatic playback for typed messages. |

Allow microphone access when prompted. Hands-free keeps the microphone active between turns. Each clip is limited to 30 seconds. Press **End** or Escape, or leave the tab to stop. Hands-free also recognizes «خداحافظ» when spoken alone.

### Data and privacy

- Use the unauthenticated API on a trusted local machine. The manifest creates internal services. Keep the port forward on loopback.
- The web app stores conversations, including any original transcripts, in browser local storage. **Clear chat** removes the selected conversation. The browser sends up to three prior exchanges for context.
- Voice recordings are processed in memory. Local spelling rules can change a transcript. Expand **Original transcript** to compare when a correction was made.
- The CLI writes generated audio and benchmark reports under `results/`. Keep recordings, chat exports, credentials and model files out of commits and issue reports.

### Troubleshooting

If the page is unavailable, check the port forward and inspect the pods in another terminal. Change the example context if you used another cluster.

```sh
kubectl --context kind-dastyar -n dastyar-test get pods,pvc
kubectl --context kind-dastyar -n dastyar-test logs deployment/ollama --tail=50
kubectl --context kind-dastyar -n dastyar-test logs deployment/dastyar-chat --tail=50
curl -fsS http://127.0.0.1:8080/readyz
```

If the chat pod restarts, restart the port forward. Linux users can instead install the optional [systemd user service](k8s/dastyar-forward.service). Stop the manual forward first. The service expects kubectl on the service search path and defaults to `kind-dastyar`. To override it, set `DASTYAR_CONTEXT=kind-your-cluster` in `~/.config/dastyar/forward.env`.

```sh
install -Dm644 k8s/dastyar-forward.service ~/.config/systemd/user/dastyar-forward.service
systemctl --user daemon-reload
systemctl --user enable --now dastyar-forward.service
```

Stop automatic forwarding with `systemctl --user disable --now dastyar-forward.service`.

## Run the Linux CLI

Use this path for terminal chat, local audio files and benchmarks. Install Python 3.12 with venv support, curl, ALSA utilities and [Ollama](https://ollama.com/). Start Ollama on port 11434 before setup. This client defaults to Whisper Small and Qwen3 1.7B. Set `DASTYAR_LLM` before setup and when running the client to use another model.

```sh
bash setup.sh
source .venv/bin/activate
python dastyar.py chat 'سلام، خودتو معرفی کن'
python dastyar.py tts 'سلام، خوبی؟' --play
python dastyar.py stt results/tts.wav
python dastyar.py voice --seconds 7
python dastyar.py benchmark
```

The benchmark uses [sample prompts](samples.json) and generates reference audio independently of model answers. Run `python dastyar.py --help` for model paths and device options.

## HTTP API

```sh
curl -fsS http://127.0.0.1:8080/chat \
  -H 'Content-Type: application/json' \
  -d '{"text":"پایتخت ایران کجاست؟"}'
```

| Endpoint | Purpose |
| --- | --- |
| GET `/healthz`, `/readyz` | Check the process and availability of the default Ollama model |
| GET `/models` | List installed chat models and the default |
| POST `/chat` | Send a JSON `text` field of up to 4,000 characters for a single reply |
| POST `/chat/stream` | Stream newline-delimited JSON with optional `history`, `model` and `voice` fields |
| POST `/voice/transcribe` | Send 16 kHz mono signed little-endian 16-bit PCM as `application/octet-stream`. Select `nava` or `small` via `X-Speech-Model` |
| POST `/voice/speak` | Send a JSON `text` field of up to 1,600 characters for WAV output |

## Tests

Run the unit tests using Python 3.12 and Node.js 22 or later. These tests use loopback sockets and simulated audio. They do not download models.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-chat.txt
python -m unittest discover -s tests
node tests/voice_ui.cjs
```

For integration tests, start the web app and port forward, then run these commands in the virtual environment. The tests generate Persian speech and exercise the live models without using a microphone.

```sh
python -m pip install -r requirements.txt
python tests/voice_roundtrip.py
python tests/voice_session.py
```

## Third-party components

Model weights are downloaded separately. See the linked model cards and the upstream projects for terms and attribution, including [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://github.com/ollama/ollama) and [Piper](https://github.com/OHF-Voice/piper1-gpl).
