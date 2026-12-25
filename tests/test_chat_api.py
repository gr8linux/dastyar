import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from chat_api import ChatHandler


class TestChatApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), ChatHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def post(self, body, content_type="application/json", path="/chat"):
        request = Request(
            self.base_url + path,
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            return urlopen(request, timeout=2)
        except HTTPError as exc:
            return exc

    @patch("chat_api.generate", return_value="سلام!")
    def test_chat_response(self, generate):
        response = self.post(json.dumps({"text": "سلام"}).encode())
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.read()), {
            "answer": "سلام!",
            "model": "qwen3:8b",
        })
        generate.assert_called_once_with("سلام")

    def test_home(self):
        with urlopen(self.base_url, timeout=2) as page:
            self.assertEqual(page.headers.get_content_type(), "text/html")
            self.assertIn(b"Message Dastyar", page.read())

    @patch("chat_api.installed_models", return_value=["test"])
    @patch("chat_api.stream_reply", return_value=["س", "لام"])
    def test_stream(self, stream, models):
        body = json.dumps({"model": "test", "text": "Hi"}).encode()
        response = self.post(body, path="/chat/stream")
        self.assertEqual([json.loads(line) for line in response],
                         [{"text":"س"}, {"text":"لام"}, {"done":True}])
        stream.assert_called_once_with("test", [], "Hi", conversational=False)

    @patch("chat_api.installed_models", return_value=["test"])
    def test_stream_rejects_bad_model_and_history(self, models):
        for body in ({"model":"other"}, {"model":"test","history":[
                {"role":"system","content":"x"}, {"role":"assistant","content":"y"}]}):
            data = json.dumps({"text":"Hi", **body}).encode()
            self.assertEqual(self.post(data, path="/chat/stream").status, 400)

    @patch("chat_api.voice.speak")
    def test_transcription_does_not_block_playback(self, speak):
        from chat_api import transcription_lock
        speak.side_effect = lambda text, audio: audio.write(b"RIFF")
        with transcription_lock:
            with self.post(b'{"text":"Hi!"}', path="/voice/speak") as response:
                self.assertEqual(response.read(), b"RIFF")

    @patch("chat_api.recognizers")
    def test_speech_selection(self, models):
        models.get.return_value.listen.return_value = "سلام"
        request = Request(self.base_url + "/voice/transcribe", data=bytes(32000),
                          headers={"Content-Type": "application/octet-stream",
                                   "X-Speech-Model": "small"})
        with urlopen(request, timeout=2) as response:
            self.assertEqual(json.load(response)["text"], "سلام")
        models.get.assert_called_once_with("small")

    def test_voice_limits(self):
        for data in (b"xx", bytes(8001), bytes(960002)):
            with self.post(data, "application/octet-stream", "/voice/transcribe") as r:
                self.assertIn(r.status, (400, 413))
        with self.post(b'{"text":"  "}', path="/voice/speak") as r:
            self.assertEqual(r.status, 400)
        with self.post(b"{}", path="/voice/transcribe") as r:
            self.assertEqual(r.status, 415)

    @patch("chat_api.voice.speak")
    def test_speak(self, speak):
        speak.side_effect = lambda text, audio: audio.write(b"RIFF")
        with self.post(b'{"text":"Hi!"}', path="/voice/speak") as response:
            self.assertEqual(response.headers.get_content_type(), "audio/wav")
            self.assertEqual(response.read(), b"RIFF")

    @patch("chat_api.voice.listen", return_value="سلام")
    def test_transcribe(self, listen):
        with self.post(bytes(32000), "application/octet-stream", "/voice/transcribe") as response:
            self.assertEqual(json.load(response), {"text": "سلام"})
        self.assertEqual(len(listen.call_args.args[0]), 16000)

    @patch("chat_api.voice.listen", return_value="پای تخد کشفره آلمان چیو")
    def test_voice_cleanup(self, listen):
        with self.post(bytes(32000), "application/octet-stream", "/voice/transcribe") as response:
            self.assertEqual(json.load(response), {
                "text": "پایتخت کشور آلمان کجاست؟",
                "original": "پای تخد کشفره آلمان چیو",
            })

    def test_invalid_chat_payload_is_rejected(self):
        response = self.post(b'{"text":""}')
        self.assertEqual(response.status, 400)
        self.assertEqual(response.headers["Content-Type"], "application/json; charset=utf-8")

    def test_non_json_content_type_is_rejected(self):
        response = self.post(b'{"text":"hello"}', "text/plain")
        self.assertEqual(response.status, 415)

    def test_health_endpoint_does_not_require_ollama(self):
        with patch("chat_api.ollama_is_ready", side_effect=AssertionError):
            response = urlopen(self.base_url + "/healthz", timeout=2)
        self.assertEqual(response.status, 200)


if __name__ == "__main__":
    unittest.main()
