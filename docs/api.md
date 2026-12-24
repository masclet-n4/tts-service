# tts-service — contrato propuesto (borrador)

Servicio Python que convierte un guion de dos hablantes en un MP3 y lo sube a RustFS. Sin base de datos. Propuesta: nada de esto está implementado.

## Configuración de voces

El mapeo voz/hablante vive en configuración, no en la petición: el cliente no elige modelos.

```yaml
voices:
  A:
    model: es_ES-davefx-medium          # Hugging Face oficial, CC0
    speaker_id: 0
    credit: "davefx (CC0), Piper"
  B:
    model: es_ES-sharvard-medium        # Hugging Face oficial, CC BY 4.0 / CC BY 3.0
    speaker_id: 1                       # femenina
    credit: "sharvard (CC BY 4.0 / CC BY 3.0), Piper"
output:
  format: mp3
  sample_rate: 22050
  bucket: ocr-results                   # por decidir: bucket propio o compartido
  prefix: podcasts/
  signed_url_expires_seconds: 3600
```

Un speaker del guion que no esté en `voices` se rechaza con 400.

## Endpoints

| Método y ruta | Función |
|---|---|
| `GET /alive` | Healthcheck. |
| `POST /jobs` | Crea un job. Body: `{ "lines": [{ "speaker": "A"|"B", "text": "..." }] }`. Responde `202 { "job_id" }`. |
| `GET /jobs/{job_id}` | Estado: `{ "status": "queued"|"processing"|"done"|"error", "phase", "audio_key"?, "credits"?, "error"? }`. |
| `GET /jobs/{job_id}/audio-url` | URL firmada del MP3. Solo si `status = done`; si no, `409`. Responde `{ "url", "expires_in" }`. |

Notas:

- La síntesis es asíncrona. Un podcast de varios minutos no cabe en una petición HTTP normal.
- `audio_key` es la clave del objeto en RustFS (`podcasts/<job_id>.mp3`). El audio no viaja por la API.
- `credits` lista los créditos de las voces usadas. feed-app los guarda con el episodio.
- La URL firmada se pide cada vez que se reproduce (feed-app redirige). No se guarda en la base de datos porque caduca.

## Errores

Formato `{ "error": { "code", "message", "details"? } }`, igual que feed-app.

| Código | HTTP | Cuándo |
|---|---|---|
| `invalid_json` | 400 | Body que no es JSON. |
| `validation_failed` | 400 | Speaker no configurado, texto vacío, límites superados. |
| `not_found` | 404 | `job_id` inexistente. |
| `conflict` | 409 | Pedir URL de audio de un job que no ha terminado. |
| `internal` | 500 | Error interno. Sin detalle al cliente. |

## Límites iniciales (a ajustar)

- Máximo de líneas y de caracteres por línea (evitar guiones gigantes en un solo job).
- Texto vacío o solo signos de puntuación: 400.
- Un solo job de síntesis a la vez por proceso (CPU). Sin cola externa.

## Pendiente

- Confirmar el runtime (piper-tts recomendado; ver `PLAN.md`).
- Bucket definitivo para el audio.
