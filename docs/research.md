# Investigación: runtime, modelos y licencias de las voces

Pruebas hechas el 16/12/2026 en este PC (CPU). Entornos temporales en `/tmp/tts-study`, no en el proyecto.

## Resumen

1. Las voces de `tts-bench` (davefx y sharvard del release de sherpa-onnx) **declaran como base la voz lessac**, cuyos datos son de **investigación**: la licencia prohíbe usarlos para productos de síntesis de voz comerciales. No las usamos en el producto.
2. Los checkpoints **oficiales actuales** de Hugging Face sí tienen licencias abiertas (ver abajo). Están en formato Piper 1.5.
3. **sherpa-onnx (1.13.8 y 2.0.4) no carga esos checkpoints**: rechaza sus símbolos fonéticos de varios caracteres.
4. **`piper-tts` 1.9.2** sí los carga y permite elegir hablante con `speaker_id`. Su licencia es GPL-3.0-or-later.
5. Runtime decidido: `piper-tts` (ver `PLAN.md`).

## Piper y sherpa-onnx

- **Piper** aporta los modelos de voz (`.onnx` + `.json`) y su motor.
- **sherpa-onnx** es un runtime (k2-fsa, ONNX Runtime) que carga modelos VITS, incluidos los de Piper convertidos, con su propio fonetizador.
- El problema no es la voz sino el formato: los checkpoints actuales de Piper 1.5 no son compatibles con sherpa.

## Origen de los modelos

| Voz | Fuente | Base declarada en la ficha | Licencia de la base y datos |
|---|---|---|---|
| davefx | **Hugging Face** (oficial) | rdh (nl_BE, CC0) | CC0 |
| sharvard | **Hugging Face** (oficial) | hifi_tts_92 (Hi-Fi TTS, OpenSLR 109) | HiFi-TTS: CC BY 4.0; corpus Sharvard (DataShare 10283/574): CC BY 3.0 |
| davefx | **Release sherpa** `vits-piper-es_ES-davefx-medium` | **lessac** | Lessac/Blizzard 2013: investigación, no comercial |
| sharvard | **Release sherpa** `vits-piper-es_ES-sharvard-medium` | **lessac** | Lessac/Blizzard 2013: investigación, no comercial |

Hashes (SHA-256):

| Archivo | Hash |
|---|---|
| Release sherpa `vits-piper-es_ES-sharvard-medium.tar.bz2` | `b30a7a83df0518f0ee1c7039506648cade99f1f9b498fc49ed2ced2e2536bb5a` |
| Release sherpa `vits-piper-es_ES-davefx-medium.tar.bz2` | `a3f6beb54a9cb893279f72978a22f807a4d9fc9c7848157b524d5cc7b7f58b22` (coincide con el Dockerfile de `tts-bench`) |
| HF `es_ES-sharvard-medium.onnx` | `234dc4cf0fdb53ccb76b9b2c4d7ef1330364762674c1b78c1b62d8608c528a54` |
| HF `es_ES-sharvard-medium.onnx.json` | `c3d92a576c2fb5ac5120c9feeb6dd09e6577a564e20c75b91981ee1ceb441a90` |
| HF `es_ES-davefx-medium.onnx` | `d2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07` |
| HF `es_ES-davefx-medium.onnx.json` | `7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256` |

Las fichas (`MODEL_CARD`) del release de sherpa y de Hugging Face **no coinciden** para las mismas voces. Por eso usamos solo los archivos y fichas oficiales de Hugging Face.

Ojo: la lista de voces en `tts-bench` no distingue entre las dos fuentes. Lo que se escuchó en el benchmark es la versión lessac.

## Compatibilidad de runtime

| Runtime | Versión | Carga checkpoints oficiales | Error / nota |
|---|---|---|---|
| sherpa-onnx | 1.13.8 | No | `Error when reading tokens at Line aɪ 161. size: 2` |
| sherpa-onnx | 2.0.4 (última en PyPI) | No | Mismo error |
| piper-tts | 1.9.2 | Sí | Importar como `piper_tts` (el paquete `piper` está deprecado) |

Ejemplo con `piper-tts`:

```python
from piper_tts import PiperVoice, SynthesisConfig

voice = PiperVoice.load("es_ES-sharvard-medium.onnx", config_path="es_ES-sharvard-medium.onnx.json")
chunks = voice.synthesize("Hola", syn_config=SynthesisConfig(speaker_id=1))  # 1 = F
pcm = b"".join(c.audio_int16_bytes for c in chunks)
sr = voice.config.sample_rate  # 22050
```

## Pruebas de hablante (`sid` / `speaker_id`)

Medida: frecuencia fundamental mediana (F0) en un texto corto.

| Modelo | Runtime | Hablante | F0 | Duración |
|---|---|---|---|---|
| sharvard (release sherpa, lessac) | sherpa 1.13.8 | 0 | 122 Hz | 3.34 s |
| sharvard (release sherpa, lessac) | sherpa 1.13.8 | 1 | 206 Hz | 3.55 s |
| sharvard (HF oficial) | piper-tts 1.9.2 | 0 | 122 Hz | 3.19 s |
| sharvard (HF oficial) | piper-tts 1.9.2 | 1 | 208 Hz | 3.53 s |
| davefx (HF oficial) | piper-tts 1.9.2 | 0 | 120 Hz | 3.41 s |

Conclusión: en ambas fuentes `speaker_id=1` es la voz femenina de sharvard. Ojo: la voz **suena distinta** entre las dos fuentes, porque la base es otra. Lo que se escuchó en el benchmark no es la voz que vamos a usar.

Los WAV oficiales están en `../samples/`: `sharvard_hf_sid0.wav`, `sharvard_hf_sid1.wav`, `davefx_hf_sid0.wav`.

## Pruebas de API de sherpa (para referencia)

- `GenerationConfig()` no acepta argumentos por constructor (`TypeError`); el `sid` se asigna como atributo.
- El adaptador de `tts-bench` llama `GenerationConfig()` sin `sid`, así que siempre usa el hablante 0. El benchmark no mide la voz femenina.

## Licencias y atribución

| Componente | Licencia | Requisito |
|---|---|---|
| davefx (HF) | CC0 | Ninguno |
| sharvard (HF) | CC BY 4.0 (HiFi-TTS, base) y CC BY 3.0 (corpus Sharvard) | **Atribución** y enlace a la licencia; indicar que el modelo está modificado (afinado) |
| Piper (`piper-tts`) | GPL-3.0-or-later | Uso interno sin distribuir: sin obligaciones. Si se distribuye la imagen, hay que ofrecer el código fuente |
| espeak-ng (fonetizador de Piper y sherpa) | GPL-3.0 | Igual que Piper |
| sherpa-onnx | Apache-2.0 | Atribución (aviso de copyright) |

Texto de atribución propuesto para la app (a revisar):

> Voces: davefx (CC0) y sharvard (CC BY 4.0 / CC BY 3.0), modelos Piper afinados. Datos: HiFi-TTS (OpenSLR 109) y corpus Sharvard (University of Edinburgh DataShare, 10283/574).

Esto no es asesoramiento legal. Si el uso pasa de personal a comercial o público, revisar de nuevo, sobre todo la parte GPL.
