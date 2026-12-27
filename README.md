# tts-service

Servicio Python agnóstico por adaptador: recibe un job con una URL firmada de RustFS apuntando al guion JSON, lo descarga, sintetiza con el adaptador elegido (hoy: **piper**, modelo sharvard) y sirve el MP3. Parte del podcast de noticias de feed-app (ver `docs/PLAN.md`).

Estado: **MVP piper implementado y probado** (`app.py`). Pendiente: destino final del audio, ai-interpreter y feed-app. Contrato real en `docs/api.md`.

## Ejecutar

Requisitos: Python 3.12, `ffmpeg` en el sistema, el modelo en `modelos/` (abajo).

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
TTS_ALLOWED_HOSTS="rustfs:9000" .venv/bin/python app.py   # puerto 8000 por defecto
```

Crear un job (el guion debe ser accesible desde un host permitido):

```sh
curl -X POST localhost:8000/tts/jobs -H 'Content-Type: application/json' -d '{
  "adapter": "piper",
  "input": {"kind": "script", "url": "https://rustfs/guion.json?X-Amz-Signature=..."},
  "idempotency_key": "feed-app:episodio-123"}'
# -> 202 {"job_id": "..."}
curl localhost:8000/tts/jobs/<id>          # estado hasta "done"
curl -o episodio.mp3 localhost:8000/tts/jobs/<id>/audio
```

Tests (sin modelo real, voz falsa): `.venv/bin/python -m unittest discover -s tests -v`

## Documentos

- `docs/PLAN.md` — arquitectura por capas, adaptadores futuros y orden de trabajo.
- `docs/api.md` — contrato HTTP implementado, schema del guion y configuración.
- `docs/research.md` — runtime, origen de los modelos, licencias y pruebas realizadas.

## Recursos

- `samples/` — audios de prueba con los modelos oficiales de Hugging Face:
  - `sharvard_hf_sid0.wav` (voz A) y `sharvard_hf_sid1.wav` (voz B: `sid=1` es la femenina, la favorita)
  - `davefx_hf_sid0.wav` (descartado)
- `scripts/check_speakers.py` — comprueba que `speaker_id` cambia de hablante en sharvard.

Modelo (fuera del git) y check de hablantes:

```sh
mkdir -p modelos
curl -L -o modelos/es_ES-sharvard-medium.onnx https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx
curl -L -o modelos/es_ES-sharvard-medium.onnx.json https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx.json
pip install numpy && python scripts/check_speakers.py modelos/es_ES-sharvard-medium.onnx  # sale con OK
```

Advertencia: no uses los modelos del release de sherpa-onnx de `tts-bench` para el producto. Declaran base lessac (licencia de investigación). Ver `docs/research.md`.
