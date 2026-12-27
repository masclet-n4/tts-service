# tts-service — contrato HTTP (implementado: adaptador piper)

Servicio Python agnóstico por adaptador. Recibe un job con referencias a
ficheros en RustFS (URLs firmadas), las descarga al crear el job, sintetiza
con el adaptador elegido y expone el MP3 resultante. Sin base de datos:
jobs en memoria (un reinicio los pierde; el productor guarda el guion y
puede reenviar una URL nueva).

## Endpoints

| Método y ruta | Función |
|---|---|
| `GET /alive` | `{status:"ok", model_loaded}` |
| `POST /tts/jobs` | Crea un job. `202 {job_id}` |
| `GET /tts/jobs/{id}` | `{job_id, adapter, status, phase, credits, error?, audio_url?}` |
| `GET /tts/jobs/{id}/audio` | MP3. `409` si no está `done`; `404` si el job no existe |

Creación de job:

```json
{
  "adapter": "piper",
  "input": {"kind": "script", "url": "https://rustfs/.../guion.json?X-Amz-Signature=..."},
  "idempotency_key": "feed-app:episodio-123"
}
```

- La URL se descarga **en el POST** (la caducidad no afecta a jobs en cola),
  solo desde hosts permitidos (`TTS_ALLOWED_HOSTS`, `RUSTFS_ENDPOINT` o
  `RUSTFS_PUBLIC_ENDPOINT`), con límite de tamaño y timeout. Nunca se
  loguea la URL ni el texto.
- `idempotency_key` repetida devuelve el `job_id` existente en el proceso.
- Cola acotada: máx. 3 jobs pendientes + 1 en síntesis; después, `503`.

## Schema del guion (input.kind = "script", adaptador piper)

```json
{
  "schema_version": 1,
  "lines": [
    {"speaker": "A", "text": "Buenas tardes.", "pause_ms": 400}
  ]
}
```

`pause_ms` es opcional (default 400, rango 0–2000). Lo produce la capa de
interpretación (feed-app + ai-interpreter), no este servicio.

## Voces (adaptador piper)

Un solo modelo oficial de Hugging Face, `es_ES-sharvard-medium` (en
`modelos/`, fuera del git, SHA-256 en `research.md`):

| Speaker | speaker_id | Crédito |
|---|---|---|
| A | 0 | sharvard (CC BY 4.0 / CC BY 3.0), Piper |
| B | 1 | sharvard (CC BY 4.0 / CC BY 3.0), Piper |

Un speaker no mapeado se rechaza con 400 al validar la entrada.

## Errores

Formato `{ "error": { "code", "message" } }` (sin detalle interno).

| Código | HTTP | Cuándo |
|---|---|---|
| `invalid_json` | 400 | Body o guion descargado no es JSON válido |
| `validation_failed` | 400 | Schema, speaker, textos o límites |
| `unknown_adapter` | 400 | `adapter` no registrado |
| `host_not_allowed` | 403 | URL fuera de la allowlist (también en redirects) |
| `download_failed` | 400 | No se pudo descargar la entrada |
| `input_too_large` | 413 | Entrada > `TTS_DOWNLOAD_MAX_BYTES` (default 1 MB) |
| `not_found` | 404 | Ruta o `job_id` desconocidos |
| `conflict` | 409 | Audio pedido antes de `done` |
| `queue_full` | 503 | Cola llena |
| `internal` | 500 | Error de síntesis (en el job, campo `error`) |

## Límites

- 40 líneas/job, 500 caracteres/línea, 8.000 caracteres/job.
- Texto vacío: 400. Una síntesis simultánea por proceso (CPU).
- Salida: MP3 local temporal del job. El destino final (RustFS, respuesta
  al cliente o ambos) está **diferido**; ver `PLAN.md`.

## Configuración (variables de entorno)

| Variable | Default | Uso |
|---|---|---|
| `TTS_PORT` / `PORT` | 8000 | Puerto HTTP |
| `TTS_ALLOWED_HOSTS` | — | Hosts permitidos para URLs de entrada (separados por comas) |
| `RUSTFS_ENDPOINT`, `RUSTFS_PUBLIC_ENDPOINT` | — | Si están, sus hosts se añaden a la allowlist |
| `TTS_DOWNLOAD_MAX_BYTES` | 1000000 | Tamaño máximo del JSON |
| `TTS_MODEL_PATH` | `modelos/es_ES-sharvard-medium.onnx` | Modelo Piper |
| `TTS_JOBS_DIR` | `jobs/` | Directorio de artefactos por job |

## Adaptadores futuros (solo interfaz prevista)

El núcleo conoce únicamente el ciclo de vida del job. Cada adaptador
declara su `input_kind` y valida su propia entrada: NotebookLM recibirá
ficheros-fuente (no líneas), Vast.ai un paquete para ejecutar en GPU a
demanda. Ninguno está implementado todavía.
