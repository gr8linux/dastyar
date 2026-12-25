#!/usr/bin/env python3
"""Internal HTTP interface for Dastyar chat."""
import io
import re
import threading
import json
import logging
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import requests

from dastyar import Assistant, SYSTEM, ROOT
from transcript import clean_transcript

HOST = "0.0.0.0"
PORT = int(os.getenv("PORT", "8080"))
MODEL = os.getenv("DASTYAR_LLM", "qwen3:8b")
OLLAMA_URL = "http://ollama:11434"
MAX_BODY_BYTES = 16 * 1024
MAX_TEXT_LENGTH = 4000
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("dastyar.chat_api")


voice = Assistant(SimpleNamespace(
    ollama_url=OLLAMA_URL, stt_path=None, stt=os.getenv("DASTYAR_STT", "nava"), interactive=True, device="cpu",
    compute_type="int8", threads=4, tts_path=ROOT / "models/tts/fa_IR-mana-medium.onnx"
), allowed_hosts=("ollama",))
recognizers = {voice.args.stt: voice}
for name in ("nava", "small"):
    if name not in recognizers:
        args = SimpleNamespace(**{**vars(voice.args), "stt": name})
        recognizers[name] = Assistant(args, allowed_hosts=("ollama",))

# The models have independent inference state. A cancelled transcription may
# finish in the background without blocking playback, and vice versa.
transcription_lock = threading.Lock()
synthesis_lock = threading.Lock()


def generate(text):
    args = SimpleNamespace(ollama_url=OLLAMA_URL, llm=MODEL)
    return Assistant(args, allowed_hosts=("ollama",)).ask(text)


def installed_models():
    session = requests.Session()
    session.trust_env = False
    response = session.get(OLLAMA_URL + "/api/tags", timeout=(2, 2))
    response.raise_for_status()
    models = response.json().get("models", [])
    return [model["name"] for model in models]


def ollama_is_ready():
    return MODEL in installed_models()


def stream_reply(model, history, text, conversational=False):
    prompt = SYSTEM
    if conversational:
        prompt += (" متن کاربر از گفتار تبدیل شده است. اگر منظور روشن نیست، یک سؤال کوتاه بپرس."
                   " در یک یا دو جمله کوتاه و مستقیم پاسخ بده.")
    messages = [{"role": "system", "content": prompt}, *history,
                {"role": "user", "content": text}]
    with requests.Session() as session:
        session.trust_env = False
        with session.post(OLLAMA_URL + "/api/chat", stream=True, timeout=(5, 180),
                          allow_redirects=False, json={
                              "model": model, "messages": messages, "think": False,
                              "stream": True, "options": {"num_ctx": 4096,
                              "num_predict": 96 if conversational else 256, "temperature": 0.2}}) as response:
            response.raise_for_status()
            for line in response.iter_lines(chunk_size=1):
                if not line:
                    continue
                event = json.loads(line)
                if "error" in event:
                    raise RuntimeError(event["error"])
                yield event["message"]["content"]
                if event.get("done"):
                    return
            raise RuntimeError("Incomplete Ollama response")


class ChatHandler(BaseHTTPRequestHandler):
    server_version = "DastyarChat/1.0"

    def send_json(self, status, body):
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.path == "/":
            page = Path(__file__).with_name("index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        elif self.path == "/models":
            try:
                self.send_json(200, {"default": MODEL, "models": installed_models()})
            except (requests.RequestException, ValueError):
                self.send_json(503, {"error": "Models unavailable"})
        elif self.path == "/healthz":
            self.send_json(200, {"status": "ok"})
        elif self.path == "/readyz":
            try:
                ready = ollama_is_ready()
            except (requests.RequestException, ValueError) as exc:
                logger.warning("Ollama readiness check failed: %s", exc)
                ready = False
            self.send_json(200 if ready else 503, {"ready": ready})
        else:
            self.send_json(404, {"error": "not found"})

    def handle_voice(self):
        listening = self.path == "/voice/transcribe"
        expected = "application/octet-stream" if listening else "application/json"
        if self.headers.get_content_type() != expected:
            self.send_json(415, {"error": "Unsupported voice format"})
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = 0
        if not 0 < size <= (30 * 16000 * 2 if listening else MAX_BODY_BYTES):
            self.send_json(413, {"error": "Invalid voice request size"})
            return
        data = self.rfile.read(size)
        if listening:
            recognizer = recognizers.get(self.headers.get("X-Speech-Model", voice.args.stt))
            if recognizer is None:
                self.send_json(400, {"error": "Unknown speech model"})
                return
            if len(data) % 2 or len(data) < 8000:
                self.send_json(400, {"error": "Record at least a quarter second"})
                return
        else:
            try:
                payload = json.loads(data)
            except ValueError:
                payload = None
            text = payload.get("text") if isinstance(payload, dict) else None
            if not isinstance(text, str) or not text.strip() or len(text) > 1600:
                self.send_json(400, {"error": "Use 1 to 1600 characters"})
                return
            text = re.sub(r"[^\w\s.,!?،؛؟:‌-]", " ", text)
            if not re.search(r"\w", text):
                self.send_json(400, {"error": "No readable words"})
                return
        voice_lock = transcription_lock if listening else synthesis_lock
        if not voice_lock.acquire(timeout=3):
            self.send_json(429, {"error": "Voice engine busy"})
            return
        try:
            if listening:
                import numpy as np
                samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
                transcript = recognizer.listen(samples)
            else:
                audio = io.BytesIO()
                voice.speak(text, audio)
        except Exception:
            logger.exception("Voice inference failed")
            self.send_json(503, {"error": "Voice unavailable"})
            return
        finally:
            voice_lock.release()
        if listening:
            cleaned = clean_transcript(transcript)
            result = {"text": cleaned}
            if cleaned != transcript:
                result["original"] = transcript
            self.send_json(200, result)
        else:
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(audio.getvalue())))
            self.end_headers()
            self.wfile.write(audio.getvalue())

    def do_POST(self):
        if self.path in ("/voice/transcribe", "/voice/speak"):
            try:
                self.handle_voice()
            except (BrokenPipeError, ConnectionResetError):
                logger.info("Voice client disconnected")
            return
        if self.path not in ("/chat", "/chat/stream"):
            self.send_json(404, {"error": "not found"})
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "content type must be application/json"})
            return
        try:
            body_length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.send_json(400, {"error": "invalid content length"})
            return
        limit = MAX_BODY_BYTES if self.path == "/chat" else 128 * 1024
        if not 1 <= body_length <= limit:
            self.send_json(413, {"error": f"request body must be between 1 and {limit} bytes"})
            return
        try:
            payload = json.loads(self.rfile.read(body_length))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(400, {"error": "request body must be valid JSON"})
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
            self.send_json(400, {"error": "JSON body must contain a text string"})
            return
        text = payload["text"].strip()
        if not text or len(text) > MAX_TEXT_LENGTH:
            self.send_json(400, {"error": "text must contain 1 to 4000 characters"})
            return
        if self.path == "/chat/stream":
            self.stream_chat(payload, text)
            return
        try:
            answer = generate(text)
        except Exception:
            logger.exception("Chat inference failed")
            self.send_json(502, {"error": "chat inference failed"})
            return
        self.send_json(200, {"answer": answer, "model": MODEL})

    def stream_chat(self, payload, text):
        history = payload.get("history", [])
        model = payload.get("model", MODEL)
        if (not isinstance(history, list) or len(history) > 6 or len(history) % 2
                or any(not isinstance(m, dict) or set(m) != {"role", "content"}
                       or m["role"] != ("user", "assistant")[i % 2]
                       or not isinstance(m["content"], str)
                       or len(m["content"]) > MAX_TEXT_LENGTH
                       for i, m in enumerate(history))):
            self.send_json(400, {"error": "Invalid history"})
            return
        try:
            if model not in installed_models():
                self.send_json(400, {"error": "Model unavailable"})
                return
        except (requests.RequestException, ValueError):
            self.send_json(503, {"error": "Models unavailable"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            for token in stream_reply(model, history, text, conversational=payload.get("voice") is True):
                self.wfile.write((json.dumps({"text": token}) + "\n").encode())
            self.wfile.write(b'{"done":true}\n')
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            logger.exception("Streaming failed")
            self.wfile.write(b'{"error":"Inference failed"}\n')

    def log_message(self, format_string, *args):
        logger.info("%s - %s", self.address_string(), format_string % args)


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), ChatHandler)
    logger.info("Dastyar chat API listening on %s:%s", HOST, PORT)
    server.serve_forever()
