# Podcast de noticias — plan

Estado: **MVP piper implementado** (`app.py`): ingesta desde RustFS, validación del guion e idempotencia probadas; episodio completo de 4.400 caracteres sintetizado en ~6,5 s (264 s de MP3). Pendiente: destino final del audio (diferido), ai-interpreter y feed-app. Detalles en `research.md`; contrato real en `api.md`.

## Objetivo

Elegir noticias (últimas o seleccionadas) en feed-app → generar un guion de podcast con dos voces → sintetizar audio en MP3 → guardar en RustFS → reproducir desde una URL firmada en la web.

```
feed-app ──texto/noticias──> ai-interpreter (prompt + schema de podcast) ──> guion JSON
feed-app ──guion──────────> tts-service (Python, 2 voces) ──> MP3 → RustFS
web ──> feed-app ──302──> URL firmada de RustFS (firmada por tts-service)
```

## Servicios

### 1. ai-interpreter (existente, cambios)

Ubicación: `ocr-workspace/ai-interpreter`.

- `/interpret` acepta **texto directo** además de `text_url` (`text` en el body; uno de los dos).
- **Prompt parametrizable**: `system_prompt` opcional en el body. Si no viene, se usa el actual (compatibilidad).
  - Regla fija que se añade siempre, no parametrizable: tratar el contenido como datos no confiables.
- `OPENROUTER_MAX_TOKENS` subido para guiones largos; controlar `finish_reason=length` (ya es error).
- Límite de entrada `INTERPRETER_MAX_TEXT_BYTES` revisado para textos de varias noticias.

### 2. tiny-ocr-gateway (existente, cambios)

Ubicación: `ocr-workspace/tiny-ocr-gateway/backend/interpretation.ts`.

- `interpret()` hoy envía solo `{ text_url, schema }` con prompt fijo en ai-interpreter.
- Pasar `system_prompt` (y opcionalmente `user_prompt`) desde la petición del gateway hasta ai-interpreter.
- El gateway está pensado para **PDFs** (`submitInterpretation` exige `file`). El flujo de podcast no es un PDF: **decidido** que feed-app llame a ai-interpreter directamente (default). Sin ruta nueva en el gateway hasta que haya un segundo consumidor de texto.

### 3. tts-service (nuevo, Python)

- Entrada: guion `{ "lines": [{ "speaker": "A" | "B", "text": "..." }] }`.
- Síntesis por hablante con **piper-tts** (ver runtime abajo), concatenación con pausas cortas y salida **MP3** (`ffmpeg`).
- Sube el MP3 a RustFS y **firma** la URL de descarga (ver "Firma de URLs").
- Trabajo asíncrono con `job_id`. Sin base de datos. Contrato en `api.md`.

### 4. feed-app (orquestador y puerta de entrada)

- Ruta `POST /api/podcasts` (crear) y `GET /api/podcasts/:id/audio` que responde **302** a una URL firmada nueva. Ambas detrás de Authelia, como el resto de la API.
- Guarda el episodio (guion, estado, `job_id`, créditos) en PocketBase.
- No necesita credenciales de RustFS: solo pide la URL firmada a tts-service.

## Voces

- **Voces (decidido tras escuchar)**: un solo modelo, `es_ES-sharvard-medium` oficial de HF (CC BY 4.0 / CC BY 3.0). **A** = `speaker_id 0`, **B** = `speaker_id 1` (la favorita). davefx descartado.
- **Qué NO usamos**: los archivos de voz del release de sherpa-onnx que usa `tts-bench`. Declaran base lessac (datos de investigación). El benchmark era para comparar, no para producir.
- **Consecuencia**: las voces oficiales suenan distinto a las del benchmark. Hay que volver a escucharlas.

### Runtime (decidido: piper-tts)

| Opción | Pros | Contras |
|---|---|---|
| **piper-tts 1.9.2** ✅ elegido | Carga los checkpoints oficiales tal cual; `speaker_id` directo; un paquete pip | GPL-3.0-or-later (uso interno sin obligaciones; ver `research.md`) |
| sherpa-onnx | Apache-2.0; API ya conocida del benchmark | **No carga** los checkpoints oficiales (1.13.8 y 2.0.4 fallan) |

Decidido sin reabrir: sherpa está descartado porque no carga los modelos oficiales (probado en `research.md`). Si algún día se distribuye la imagen, la GPL pasa a ser el problema a resolver, no el runtime.

## Licencias y atribución

- Atribución en la app y en la descripción del episodio (texto en `research.md`).
- Las voces van en configuración con su crédito (`credit`) y el episodio guarda la lista de créditos usados.
- No es asesoramiento legal. Revisar si el uso pasa de personal a comercial o público.

## Firma de URLs

- **Quién firma: tts-service.** Es quien ya tiene las credenciales de RustFS para subir el audio, igual que tiny-ocr-gateway firma sus URLs (`rustfs.ts`). feed-app no necesita credenciales de RustFS.
- **Endpoint público**: la firma incluye el host, así que tts-service debe firmar con el endpoint que usa el navegador, no con el interno de Docker.
- **Caducidad**: 3600 s para audio. Con 300 s (valor por defecto del gateway) se rompería el seek a mitad de episodio.
- **Flujo**: el navegador pide `GET /api/podcasts/:id/audio` a feed-app → feed-app pide URL nueva a tts-service → 302.

## Schema del guion (propuesta)

```json
{
  "type": "object",
  "properties": {
    "title": { "type": "string" },
    "lines": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "speaker": { "enum": ["A", "B"] },
          "text": { "type": "string" }
        },
        "required": ["speaker", "text"],
        "additionalProperties": false
      }
    }
  },
  "required": ["title", "lines"],
  "additionalProperties": false
}
```

## Decisiones tomadas

- Formato de audio: **MP3** (lo reproducen todos los navegadores).
- Quién firma las URLs: **tts-service**; feed-app redirige (ver arriba).
- Formato de error: **`{ "error": { "code", "message", "details"? } }`**, el de feed-app. Ojo: ai-interpreter y tiny-ocr-gateway usan `{ "detail" }`. Unificarlos es un cambio aparte en esos servicios; no se toca ahora.
- Síncrono vs asíncrono: **asíncrono** con `job_id`.
- Errores de speaker no configurado: 400, sin fallback silencioso.

## Decisiones cerradas (defaults)

| Decisión | Default | Reabrir si |
|---|---|---|
| Runtime | `piper-tts==1.9.2` | se distribuye la imagen (GPL) |
| Entrada del texto | feed-app → ai-interpreter directo | aparece otro consumidor de texto |
| Noticias por episodio | máx. **10** (últimas/guardadas a elegir en la UI) | 10 titulares no llenan 5 min |
| Longitud objetivo | **5 min** ≈ 750 palabras ≈ 4.500 caracteres de guion | se queda corto/largo al escucharlo |
| Troceo si no cabe | recortar noticias (critu las 10 más recientes), no trocear guion | un feed trae textos enormes |
| Guion en PocketBase | **sí** (texto + créditos + `job_id` + estado) | nunca: es la única forma de reconstruir |
| Bucket RustFS | `ocr-results`, prefijo `podcasts/` (ver `api.md`) | se crea bucket propio de podcasts |
| Jobs | en memoria, 1 síntesis simultánea por proceso | hay concurrencia real |
| Pausa entre líneas | 0,4 s (constante en config) | suena entrecortado |

Límites duros derivados de lo anterior (en `api.md`): 40 líneas, 500 caracteres/línea, 8.000 caracteres/job.

## Arquitectura realizada (adaptador piper)

Capas separadas, servicio agnóstico: API (`/tts/jobs`) → ingesta (descarga
del JSON desde la URL firmada al crear el job, allowlist de hosts, límites)
→ validación del schema del adaptador → síntesis → MP3 local del job.
La interpretación (noticias → guion) vive fuera: feed-app + ai-interpreter.
Adaptadores futuros (NotebookLM, Vast.ai) solo tienen interfaz prevista:
cada uno declara su `input_kind` y valida su entrada; ninguno implementado.

```text
tts-service/
├── app.py             # http.server (stdlib) + piper-tts + ffmpeg; jobs en memoria
├── requirements.txt   # piper-tts==1.9.2
├── modelos/           # .onnx sharvard oficial (fuera del git, SHA-256 en research.md)
├── jobs/              # artefactos por job (fuera del git)
└── tests/test_app.py  # voz falsa: job→MP3, idempotencia, validación, allowlist
```

- Los modelos se descargan en el despliegue (`curl` del README), **nunca en git**.
- MP3: `ffmpeg` del sistema. Sin framework web ni librerías de cola.
- Configuración por variables de entorno (ver `api.md`).

## Orden de implementación (con criterio de aceptación)

1. ✅ **Escuchar samples**: sharvard sid1 favorita; A/B = sid0/sid1 del mismo modelo.
2. ✅ **tts-service piper**: `POST /tts/jobs` (URL firmada → MP3). Probado: 4.400 caracteres/40 líneas → 264 s de audio en ~6,5 s; tests en `tests/`.
3. ⏸ **Destino del audio** (RustFS / cliente / ambos): diferido a propósito. El job sirve un MP3 local temporal.
4. **ai-interpreter**: `text` directo + `system_prompt` opcional. ✅ si un texto de noticias devuelve el schema JSON del guion sin `finish_reason=length`.
5. **feed-app**: `POST /api/podcasts` + colección PocketBase (guion, estado, créditos) + servir el audio. ✅ si un episodio se crea y se reproduce entero.

## Ponytail

- Sin cola ni broker: un job en memoria/PocketBase basta para uso personal. Upgrade si hay concurrencia real.
