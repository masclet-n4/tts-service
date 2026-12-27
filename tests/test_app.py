"""Smoke test sin modelo real: voz falsa + servidor local sirviendo el JSON.

Ejecutar: .venv/bin/python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))
from app import ApiError, JobManager, PiperAdapter  # noqa: E402


class FakeVoice:
    config = SimpleNamespace(sample_rate=22050)

    def synthesize(self, text, syn_config=None):
        yield SimpleNamespace(audio_int16_bytes=b"\x01\x00" * 2205,
                              sample_rate=22050)


SCRIPT = {"schema_version": 1, "lines": [
    {"speaker": "A", "text": "Buenas tardes."},
    {"speaker": "B", "text": "Hola, ¿qué tal?"},
]}


class ScriptServer:
    payload = SCRIPT

    def __enter__(self):
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(outer.payload).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/script.json"
        return self.url

    def __exit__(self, *a):
        self.server.shutdown()


class TestJobs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.manager = JobManager(
            {"piper": PiperAdapter(voice_factory=lambda: FakeVoice())},
            Path(self.tmp.name))

    def wait_done(self, job_id):
        for _ in range(100):
            job = self.manager.get(job_id)
            if job["status"] in ("done", "error"):
                return job
            time.sleep(0.05)
        self.fail("job did not finish")

    def test_job_produces_mp3_and_idempotency(self):
        with ScriptServer() as url:
            allowed = {urllib.request.urlsplit(url).netloc}
            self.manager.allowed = allowed
            job_id = self.manager.create(
                {"adapter": "piper", "input": {"kind": "script", "url": url},
                 "idempotency_key": "k1"})
            again = self.manager.create(
                {"adapter": "piper", "input": {"kind": "script", "url": url},
                 "idempotency_key": "k1"})
            self.assertEqual(job_id, again)
        job = self.wait_done(job_id)
        self.assertEqual(job["status"], "done")
        self.assertTrue(self.manager.audio_path(job_id).read_bytes()[:2])

    def test_unknown_speaker_rejected_at_intake(self):
        adapter = self.manager.adapters["piper"]
        bad = {"schema_version": 1, "lines": [{"speaker": "C", "text": "x"}]}
        with self.assertRaises(ApiError) as ctx:
            adapter.validate(bad)
        self.assertEqual(ctx.exception.status, 400)

    def test_disallowed_host_rejected(self):
        with self.assertRaises(ApiError) as ctx:
            self.manager.create({"adapter": "piper", "input": {
                "kind": "script", "url": "http://169.254.169.254/script.json"}})
        self.assertEqual(ctx.exception.status, 403)


if __name__ == "__main__":
    unittest.main()
