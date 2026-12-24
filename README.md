# tts-service

Servicio Python para convertir un guion de podcast de dos hablantes en MP3 y guardarlo en RustFS. Parte del podcast de noticias de feed-app (ver `docs/PLAN.md`).

Estado: **planificación e investigación**. Todavía no hay código del servicio.

## Documentos

- `docs/PLAN.md` — plan completo: servicios, voces, licencias, firma de URLs y decisiones abiertas.
- `docs/api.md` — contrato HTTP propuesto y configuración de voces.
- `docs/research.md` — runtime, origen de los modelos, licencias y pruebas realizadas.

## Recursos

- `samples/` — audios de prueba con los modelos oficiales de Hugging Face:
  - `davefx_hf_sid0.wav` (voz A)
  - `sharvard_hf_sid0.wav` y `sharvard_hf_sid1.wav` (voz B: `sid=1` es la femenina)
- `scripts/check_speakers.py` — comprueba que `speaker_id` cambia de hablante en sharvard.

Ejecutar el check (con el `.onnx` y su `.json` oficiales de Hugging Face en `modelos/`):

```sh
pip install piper-tts==1.9.2 numpy
mkdir -p modelos
curl -L -o modelos/es_ES-sharvard-medium.onnx https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx
curl -L -o modelos/es_ES-sharvard-medium.onnx.json https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx.json
python scripts/check_speakers.py modelos/es_ES-sharvard-medium.onnx
```

Sale con `OK` si los dos hablantes son distintos y `speaker_id=1` suena más agudo.

Advertencia: no uses los modelos del release de sherpa-onnx de `tts-bench` para el producto. Declaran base lessac (licencia de investigación). Ver `docs/research.md`.
