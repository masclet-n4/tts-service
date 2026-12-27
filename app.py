"""Servicio TTS agnóstico por adaptador.

POST /tts/jobs {adapter, input:{kind,url}, idempotency_key?} -> 202 {job_id}
GET  /tts/jobs/{id}          -> estado del job
GET  /tts/jobs/{id}/audio    -> MP3 (409 si no ha terminado)
GET  /alive                  -> {"status":"ok","model_loaded":bool}

La entrada (guion JSON) se descarga de una URL firmada de RustFS al crear el
job: nunca se manda el texto en el POST y la caducidad de la URL no afecta a
un job en cola. Los jobs viven en memoria: si el proceso reinicia se pierden
y el productor reenvía una URL nueva (el guion vive en PocketBase, no aquí).
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_DOWNLOAD_BYTES = int(os.environ.get("TTS_DOWNLOAD_MAX_BYTES", "1000000"))
MAX_QUEUE = 3  # pendientes; a partir de ahí, 503
MAX_LINES, MAX_LINE_CHARS, MAX_TOTAL_CHARS = 40, 500, 8000
DEFAULT_PAUSE_MS = 400


def allowed_hosts() -> set[str]:
    hosts = set()
    for var in ("TTS_ALLOWED_HOSTS", "RUSTFS_ENDPOINT", "RUSTFS_PUBLIC_ENDPOINT"):
        raw = os.environ.get(var, "")
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            hosts.add(part if "://" not in part else urllib.parse.urlsplit(part).netloc)
    return hosts


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed: set[str]):
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).netloc not in self.allowed:
            raise ApiError(403, "host_not_allowed", "Redirect to a non-allowed host.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_json(url: str, allowed: set[str]) -> object:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or parsed.netloc not in allowed:
        raise ApiError(403, "host_not_allowed", "URL host is not in the allowlist.")
    opener = urllib.request.build_opener(_RedirectGuard(allowed))
    try:
        with opener.open(url, timeout=15) as resp:
            data = resp.read(MAX_DOWNLOAD_BYTES + 1)
    except ApiError:
        raise
    except Exception:
        raise ApiError(400, "download_failed", "Could not download the input.")
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ApiError(413, "input_too_large", "Input exceeds the size limit.")
    try:
        return json.loads(data.decode("utf-8"))
    except Exception:
        raise ApiError(400, "invalid_json", "Input is not valid JSON.")


class PiperAdapter:
    """Adapter 'piper': consume el schema de líneas. Futuros adaptadores
    (notebooklm, vast) declararán su propio input_kind y validación."""

    name = "piper"
    input_kind = "script"
    # Una sola voz/modelo: A y B son hablantes del mismo modelo sharvard.
    voices = {"A": 0, "B": 1}
    credits = ["sharvard (CC BY 4.0 / CC BY 3.0), Piper"]
    model_path = os.environ.get(
        "TTS_MODEL_PATH", "modelos/es_ES-sharvard-medium.onnx")

    def __init__(self, voice_factory=None):
        self._factory = voice_factory
        self._voice = None

    @property
    def loaded(self) -> bool:
        return self._voice is not None

    def _load(self):
        if self._voice is None:
            if self._factory:
                self._voice = self._factory()
            else:
                from piper_tts import PiperVoice
                self._voice = PiperVoice.load(
                    self.model_path, config_path=f"{self.model_path}.json")
        return self._voice

    def validate(self, payload) -> list[dict]:
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise ApiError(400, "validation_failed", "Expected schema_version 1.")
        lines = payload.get("lines")
        if not isinstance(lines, list) or not (1 <= len(lines) <= MAX_LINES):
            raise ApiError(400, "validation_failed", "lines must have 1-40 items.")
        total = 0
        out = []
        for line in lines:
            if not isinstance(line, dict):
                raise ApiError(400, "validation_failed", "Each line must be an object.")
            speaker, text = line.get("speaker"), line.get("text")
            if speaker not in self.voices:
                raise ApiError(400, "validation_failed", f"Unknown speaker: {speaker!r}.")
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_LINE_CHARS:
                raise ApiError(400, "validation_failed", "Line text empty or too long.")
            pause = line.get("pause_ms", DEFAULT_PAUSE_MS)
            if not isinstance(pause, int) or not (0 <= pause <= 2000):
                raise ApiError(400, "validation_failed", "pause_ms must be 0-2000.")
            total += len(text)
            out.append({"speaker": speaker, "text": text.strip(), "pause_ms": pause})
        if total > MAX_TOTAL_CHARS:
            raise ApiError(400, "validation_failed", "Total characters exceeded.")
        return out

    def synthesize(self, lines: list[dict], out_dir: Path) -> Path:
        from piper_tts import SynthesisConfig
        voice = self._load()
        sr = voice.config.sample_rate
        wav_path, mp3_path = out_dir / "audio.wav", out_dir / "audio.mp3"
        with wave.open(str(wav_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sr)
            for i, line in enumerate(lines):
                chunks = voice.synthesize(
                    line["text"],
                    syn_config=SynthesisConfig(speaker_id=self.voices[line["speaker"]]))
                for chunk in chunks:
                    wav.writeframes(chunk.audio_int16_bytes)
                if i < len(lines) - 1 and line["pause_ms"]:
                    wav.writeframes(b"\x00\x00" * int(sr * line["pause_ms"] / 1000))
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(wav_path),
             "-codec:a", "libmp3lame", "-b:a", "128k", str(mp3_path)],
            check=True, timeout=300)
        wav_path.unlink(missing_ok=True)
        return mp3_path


class JobManager:
    def __init__(self, adapters: dict, jobs_dir: Path, downloader=download_json,
                 allowed=None):
        self.adapters = adapters
        self.jobs_dir = Path(jobs_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.downloader = downloader
        self.allowed = allowed if allowed is not None else allowed_hosts()
        self.jobs: dict[str, dict] = {}
        self.by_idempotency: dict[str, str] = {}
        self.queue: queue.Queue[str] = queue.Queue(maxsize=MAX_QUEUE)
        self.lock = threading.Lock()
        threading.Thread(target=self._worker, daemon=True).start()

    def create(self, payload: dict) -> str:
        adapter_name = payload.get("adapter")
        adapter = self.adapters.get(adapter_name)
        if adapter is None:
            raise ApiError(400, "unknown_adapter", f"Unknown adapter: {adapter_name!r}.")
        inp = payload.get("input") or {}
        if inp.get("kind") != adapter.input_kind or not inp.get("url"):
            raise ApiError(400, "validation_failed",
                           f"Adapter {adapter_name} expects input.kind={adapter.input_kind} with url.")
        idem = payload.get("idempotency_key")
        if idem:
            with self.lock:
                if idem in self.by_idempotency:
                    return self.by_idempotency[idem]
        raw = self.downloader(inp["url"], self.allowed)  # síncrono: URL firmada recién creada
        lines = adapter.validate(raw)
        job_id = uuid.uuid4().hex
        job_dir = self.jobs_dir / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "script.json").write_text(
            json.dumps({"schema_version": 1, "lines": lines}, ensure_ascii=False),
            encoding="utf-8")
        job = {"job_id": job_id, "adapter": adapter_name, "status": "queued",
               "phase": "queued", "lines": lines, "dir": job_dir,
               "audio": None, "error": None, "credits": adapter.credits}
        with self.lock:
            self.jobs[job_id] = job
            if idem:
                self.by_idempotency[idem] = job_id
        try:
            self.queue.put_nowait(job_id)
        except queue.Full:
            with self.lock:
                job["status"], job["phase"] = "error", "error"
                job["error"] = {"code": "queue_full", "message": "Queue is full."}
            raise ApiError(503, "queue_full", "Queue is full, retry later.")
        return job_id

    def _worker(self):
        while True:
            job_id = self.queue.get()
            with self.lock:
                job = self.jobs[job_id]
                job["status"], job["phase"] = "processing", "synthesizing"
            try:
                audio = self.adapters[job["adapter"]].synthesize(job["lines"], job["dir"])
                with self.lock:
                    job["status"], job["phase"], job["audio"] = "done", "done", audio
            except Exception as exc:  # sin detalle al cliente ni textos en logs
                print(f"job {job_id} failed: {type(exc).__name__}", file=sys.stderr)
                with self.lock:
                    job["status"], job["phase"] = "error", "error"
                    job["error"] = {"code": "internal", "message": "Synthesis failed."}
            finally:
                self.queue.task_done()

    def get(self, job_id: str) -> dict:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise ApiError(404, "not_found", "Unknown job_id.")
            out = {"job_id": job_id, "adapter": job["adapter"], "status": job["status"],
                   "phase": job["phase"], "credits": job["credits"], "error": job["error"]}
            if job["status"] == "done":
                out["audio_url"] = f"/tts/jobs/{job_id}/audio"
            return out

    def audio_path(self, job_id: str) -> Path:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise ApiError(404, "not_found", "Unknown job_id.")
            if job["status"] != "done":
                raise ApiError(409, "conflict", "Audio not ready.")
            return job["audio"]


def make_handler(manager: JobManager):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # sin query strings (URLs firmadas) en logs
            print(f"{self.command} {urllib.parse.urlsplit(self.path).path}", file=sys.stderr)

        def _send_json(self, status: int, obj: dict):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _error(self, exc: ApiError):
            self._send_json(exc.status, {"error": {"code": exc.code, "message": exc.message}})

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            try:
                if path == "/alive":
                    adapter = manager.adapters.get("piper")
                    self._send_json(200, {"status": "ok",
                                          "model_loaded": bool(adapter and adapter.loaded)})
                    return
                m = re.fullmatch(r"/tts/jobs/([0-9a-f]+)(/audio)?", path)
                if not m:
                    raise ApiError(404, "not_found", "Unknown route.")
                job_id, is_audio = m.group(1), m.group(2)
                if is_audio:
                    data = manager.audio_path(job_id).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/mpeg")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self._send_json(200, manager.get(job_id))
            except ApiError as exc:
                self._error(exc)

        def do_POST(self):
            path = urllib.parse.urlsplit(self.path).path
            try:
                if path != "/tts/jobs":
                    raise ApiError(404, "not_found", "Unknown route.")
                length = int(self.headers.get("Content-Length", "0"))
                if length > 65536:
                    raise ApiError(413, "input_too_large", "Request body too large.")
                try:
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                except Exception:
                    raise ApiError(400, "invalid_json", "Body is not valid JSON.")
                job_id = manager.create(payload)
                self._send_json(202, {"job_id": job_id})
            except ApiError as exc:
                self._error(exc)

    return Handler


def main():
    port = int(os.environ.get("TTS_PORT", os.environ.get("PORT", "8000")))
    jobs_dir = Path(os.environ.get("TTS_JOBS_DIR", "jobs"))
    manager = JobManager({"piper": PiperAdapter()}, jobs_dir)
    print(f"tts-service on :{port}, allowed_hosts={sorted(manager.allowed)}",
          file=sys.stderr)
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(manager)).serve_forever()


if __name__ == "__main__":
    main()
