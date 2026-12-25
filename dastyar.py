#!/usr/bin/env python3
"""Dastyar: Persian offline voice-assistant quality baseline."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
SYSTEM = ("تو دستیار هستی، یک دستیار صوتی فارسی‌زبان. به فارسی روان و محاوره‌ای ایرانی "
          "جواب بده. جواب را کوتاه، طبیعی و مناسب خواندن با صدا بنویس. "
          "از جدول، نشانه‌های مارک‌داون و ایموجی استفاده نکن. اگر مطمئن نیستی، بگو نمی‌دانم.")
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"


def normalize(text):
    return re.sub(r"\s+", " ", text.translate(str.maketrans("يك", "یک"))).strip()


def local_url(url, allowed_hosts=()):
    parsed = urlparse(url)
    if parsed.scheme != "http" or (parsed.hostname not in ("localhost", "127.0.0.1", "::1") and parsed.hostname not in allowed_hosts) or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("Ollama URL must be a local HTTP origin (e.g. http://127.0.0.1:11434)")
    return url.rstrip("/")


def record(path, seconds, device):
    cmd = ["arecord", "-q", "-t", "wav", "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", str(seconds)]
    if device:
        cmd += ["-D", device]
    subprocess.run(cmd + [str(path)], check=True)


def play(path, device):
    cmd = ["aplay", "-q"]
    if device:
        cmd += ["-D", device]
    subprocess.run(cmd + [str(path)], check=True)


class Assistant:
    def __init__(self, args, allowed_hosts=()):
        self.args = args
        self.url = local_url(args.ollama_url, allowed_hosts)
        self.stt = self.tts = self.session = None
        self.history = []

    def listen(self, path):
        if self.stt is None:
            from faster_whisper import WhisperModel
            directory = Path(self.args.stt_path or ROOT / "models" / f"whisper-{self.args.stt}")
            if not (directory / "model.bin").is_file():
                raise FileNotFoundError(f"Missing Whisper weights: {directory}; run setup.sh")
            self.stt = WhisperModel(str(directory), device=self.args.device, compute_type=self.args.compute_type, cpu_threads=self.args.threads, local_files_only=True)
        audio = str(path) if isinstance(path, (str, Path)) else path
        options = {"beam_size": 5}
        if getattr(self.args, "interactive", False):
            # Voice clips are bounded to 30s. Avoid Whisper's repeated temperature
            # fallback on noisy input and limit pathological token generation.
            seconds = len(audio) / 16000
            options = {"beam_size": 1, "temperature": 0.0, "without_timestamps": True,
                       "max_new_tokens": min(224, 32 + int(10 * seconds))}
        segments, _ = self.stt.transcribe(
            audio, language="fa", task="transcribe", vad_filter=True,
            condition_on_previous_text=False, **options)
        return normalize(" ".join(s.text for s in segments))

    def speak(self, text, path):
        if self.tts is None:
            try:
                from piper_tts import PiperVoice
            except ImportError:
                from piper import PiperVoice
            model = Path(self.args.tts_path)
            if not model.is_file() or not Path(str(model) + ".json").is_file():
                raise FileNotFoundError(f"Missing Piper model/config: {model}; run setup.sh")
            self.tts = PiperVoice.load(str(model))
        if isinstance(path, (str, Path)):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            path = str(path)
        with wave.open(path, "wb") as f:
            self.tts.synthesize_wav(normalize(text), f)

    def ask(self, text):
        if self.session is None:
            import requests
            self.session = requests.Session()
            self.session.trust_env = False
        user = {"role": "user", "content": text}
        messages = [{"role": "system", "content": SYSTEM}] + self.history[-6:] + [user]
        res = self.session.post(self.url + "/api/chat", json={"model": self.args.llm, "messages": messages,
            "stream": False, "think": False, "options": {"num_ctx": 4096, "num_predict": 256, "temperature": 0.3},
            "keep_alive": "5m"}, timeout=(5, 180), allow_redirects=False)
        if res.is_redirect:
            raise RuntimeError("Unexpected redirect from Ollama")
        res.raise_for_status()
        answer = normalize(res.json()["message"]["content"])
        if not answer:
            raise RuntimeError("Ollama returned an empty answer")
        self.history = (self.history + [user, {"role": "assistant", "content": answer}])[-6:]
        return answer


def timed(fn, *args):
    start = time.perf_counter()
    result = fn(*args)
    return result, round(time.perf_counter() - start, 3)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stt", choices=("tiny", "base", "small", "medium"), default=os.getenv("DASTYAR_STT", "small"))
    p.add_argument("--stt-path", default=os.getenv("DASTYAR_STT_PATH"))
    p.add_argument("--tts-path", default=os.getenv("DASTYAR_TTS_PATH", str(ROOT / "models/tts/fa_IR-mana-medium.onnx")))
    p.add_argument("--llm", default=os.getenv("DASTYAR_LLM", "qwen3:1.7b"))
    p.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    p.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    p.add_argument("--compute-type", default="int8")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--mic", default=os.getenv("DASTYAR_MIC"))
    p.add_argument("--speaker", default=os.getenv("DASTYAR_SPEAKER"))
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("tts"); s.add_argument("text"); s.add_argument("--out", type=Path, default=ROOT / "results/tts.wav"); s.add_argument("--play", action="store_true")
    s = sub.add_parser("stt"); s.add_argument("audio", type=Path, nargs="?"); s.add_argument("--seconds", type=int, default=7)
    s = sub.add_parser("chat"); s.add_argument("text")
    s = sub.add_parser("voice"); s.add_argument("--seconds", type=int, default=7)
    s = sub.add_parser("benchmark"); s.add_argument("--out", type=Path, default=ROOT / "results/benchmark"); s.add_argument("--play", action="store_true")
    return p


def main():
    args = parser().parse_args()
    if not 1 <= getattr(args, "seconds", 7) <= 120:
        raise ValueError("Recording duration must be 1–120 seconds")
    a = Assistant(args)
    if args.command == "tts":
        _, elapsed = timed(a.speak, args.text, args.out)
        print(f"Saved {args.out} | TTS {elapsed}s")
        if args.play: play(args.out, args.speaker)
    elif args.command == "chat":
        answer, elapsed = timed(a.ask, args.text)
        print(f"{answer}\nLLM {elapsed}s")
    elif args.command == "stt":
        with tempfile.TemporaryDirectory() as d:
            path = args.audio or Path(d) / "input.wav"
            if args.audio is None:
                print(f"Recording {args.seconds}s ...", flush=True)
                record(path, args.seconds, args.mic)
            text, elapsed = timed(a.listen, path)
            print(f"{text}\nSTT {elapsed}s")
    elif args.command == "voice":
        print("Enter = record; /reset = clear conversation; /quit = exit.")
        with tempfile.TemporaryDirectory() as d:
            inp, out = Path(d) / "input.wav", Path(d) / "output.wav"
            while True:
                cmd = input("\nDastyar > ").strip()
                if cmd == "/quit": break
                if cmd == "/reset": a.history.clear(); continue
                if cmd: continue
                print(f"Listening for {args.seconds}s ...", flush=True)
                record(inp, args.seconds, args.mic)
                text, st = timed(a.listen, inp)
                if not text:
                    print("No speech detected."); continue
                print("You:", text, flush=True)
                answer, ll = timed(a.ask, text)
                print("Dastyar:", answer, flush=True)
                _, tt = timed(a.speak, answer, out)
                print(f"STT {st}s | LLM {ll}s | TTS {tt}s | total {st+ll+tt:.2f}s")
                play(out, args.speaker)
    elif args.command == "benchmark":
        args.out.mkdir(parents=True, exist_ok=True)
        cases = json.loads((ROOT / "samples.json").read_text(encoding="utf-8"))
        for i, case in enumerate(cases, 1):
            path = args.out / f"{i:02d}.wav"
            a.history.clear()
            answer, ll = timed(a.ask, case["prompt"])
            _, tt = timed(a.speak, case["tts"], path)
            case.update(answer=answer, llm_seconds=ll, tts_seconds=tt, audio=path.name)
            print(f"{i}. {case['prompt']}\n   {answer}\n   LLM {ll}s | TTS {tt}s", flush=True)
            if args.play: play(path, args.speaker)
        (args.out / "report.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved {args.out / 'report.json'} and reference speech WAVs")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
