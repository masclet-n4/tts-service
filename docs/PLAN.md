# Podcast de noticias — plan

Estado: **planificación e investigación**. No hay código de la app ni del servicio. Detalles técnicos y pruebas en `research.md`; contrato HTTP en `api.md`; audios de prueba en `../samples/`.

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
- El gateway está pensado para **PDFs** (`submitInterpretation` exige `file`). El flujo de podcast no es un PDF: feed-app llama a ai-interpreter directamente o hace falta una ruta nueva para texto. **Decisión pendiente.**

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

- **A**: `es_ES-davefx-medium`, hablante único, masculina. Oficial de Hugging Face, licencia CC0.
- **B**: `es_ES-sharvard-medium`, `speaker_id = 1` (femenina; `{M: 0, F: 1}`). Oficial de Hugging Face, CC BY 4.0 / CC BY 3.0.
- **Qué NO usamos**: los archivos de voz del release de sherpa-onnx que usa `tts-bench`. Declaran base lessac (datos de investigación). El benchmark era para comparar, no para producir.
- **Consecuencia**: las voces oficiales suenan distinto a las del benchmark. Hay que volver a escucharlas.

### Runtime (decisión pendiente)

| Opción | Pros | Contras |
|---|---|---|
| **piper-tts 1.9.2** (recomendada) | Carga los checkpoints oficiales tal cual; `speaker_id` directo; un paquete pip | GPL-3.0-or-later (uso interno sin obligaciones; ver `research.md`) |
| sherpa-onnx | Apache-2.0; API ya conocida del benchmark | **No carga** los checkpoints oficiales (1.13.8 y 2.0.4 fallan) |

Recomendación: piper-tts. Necesita tu aprobación porque cambia lo que escuchaste en el benchmark y la licencia del runtime.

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

## Decisiones pendientes

- **Runtime**: piper-tts (recomendado) frente a sherpa-onnx. Requiere tu aprobación.
- **Escucha**: volver a escuchar davefx y sharvard oficiales tras cambiar de runtime.
- Ruta de entrada del texto: ¿ai-interpreter directo desde feed-app o nueva ruta en el gateway?
- Longitud objetivo del podcast (minutos) para acotar tokens y tiempo de TTS.
- Cuántas noticias por episodio y cómo se trocea si no caben en el contexto.
- Guardar en PocketBase el guion además del audio (sí, para reconstruir y revisar).

## Orden sugerido

1. Confirmar runtime y volver a escuchar las voces oficiales.
2. Esqueleto de tts-service con piper-tts y un guion de prueba fijo.
3. Parametrizar prompt en ai-interpreter (+ gateway si se usa).
4. Orquestación en feed-app y guardado en RustFS, con firma en tts-service.
5. Reproducción en web con redirección 302.

## Ponytail

- Sin cola ni broker: un job en memoria/PocketBase basta para uso personal. Upgrade si hay concurrencia real.
