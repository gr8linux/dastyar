"""Opt-in integration test using generated Persian speech and six real chat turns."""
import io
import os
import time
import json

import requests
from faster_whisper.audio import decode_audio


def run():
    base = os.getenv("URL", "http://127.0.0.1:8080")
    client = requests.Session()
    client.trust_env = False

    def post(path, **kwargs):
        response = client.post(base + path, timeout=(5, 95), **kwargs)
        response.raise_for_status()
        return response

    def speak(text):
        wav = post("/voice/speak", json={"text": text}).content
        assert wav.startswith(b"RIFF") and len(wav) > 1024
        return wav

    history = []
    for question in ("سلام، حال شما چطوره؟", "پایتخت کشور آلمان کجاست؟",
                     "دو به علاوه دو چند میشه؟", "پایتخت ایران کجاست؟",
                     "آسمان چه رنگیه؟", "سه تا سیب دارم، یکی بخورم چند تا میمونه؟"):
        samples = decode_audio(io.BytesIO(speak(question)))
        data = (samples * 32767).astype("<i2").tobytes()
        start = time.monotonic()
        text = post("/voice/transcribe", data=data,
                    headers={"Content-Type": "application/octet-stream"}).json()["text"]
        assert text.strip()
        print(f"STT {time.monotonic()-start:.1f}s  {text}", flush=True)
        request = {"text": text, "history": history[-6:], "voice": True}
        answer = ""
        done = False
        with post("/chat/stream", json=request, stream=True) as response:
            for line in response.iter_lines(chunk_size=1):
                event = json.loads(line)
                assert "error" not in event
                answer += event.get("text", "")
                done = event.get("done", False)
        assert answer.strip() and done
        speak(answer)
        print(f"Turn {time.monotonic()-start:.1f}s  {answer}", flush=True)
        history.extend([{"role": "user", "content": text},
                        {"role": "assistant", "content": answer}])


if __name__ == "__main__":
    run()
