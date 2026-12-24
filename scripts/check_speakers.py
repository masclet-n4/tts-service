"""Comprueba que el modelo de dos voces (sharvard) cambia de hablante con speaker_id.

Uso (con el .onnx oficial de Hugging Face y su .json en el mismo directorio):
    pip install piper-tts==1.9.2 numpy
    python scripts/check_speakers.py modelos/es_ES-sharvard-medium.onnx

Falla si ambos hablantes producen el mismo audio o si el hablante 1 no suena más agudo.
"""

import sys
from pathlib import Path

import numpy as np
from piper_tts import PiperVoice, SynthesisConfig

TEXT = "Hola, esta es una prueba de la voz para el podcast de noticias."


def synthesize(voice: PiperVoice, sid: int) -> tuple[bytes, np.ndarray, int]:
    chunks = list(voice.synthesize(TEXT, syn_config=SynthesisConfig(speaker_id=sid)))
    pcm = b"".join(c.audio_int16_bytes for c in chunks)
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    return pcm, audio, chunks[0].sample_rate


def median_f0(x: np.ndarray, sr: int) -> float:
    x = x - x.mean()
    estimates = []
    lo, hi = int(sr / 400), int(sr / 70)
    for i in range(0, len(x) - 2048, 512):
        seg = x[i:i + 2048]
        if np.sqrt((seg ** 2).mean()) < 0.01:
            continue
        ac = np.correlate(seg, seg, "full")[len(seg) - 1:]
        lag = lo + np.argmax(ac[lo:hi])
        if ac[lag] > 0.3 * ac[0]:
            estimates.append(sr / lag)
    return float(np.median(estimates))


def main(onnx: str) -> None:
    model = Path(onnx)
    voice = PiperVoice.load(str(model), config_path=f"{model}.json")
    assert voice.config.num_speakers == 2, f"num_speakers={voice.config.num_speakers}"

    results = {sid: synthesize(voice, sid) for sid in (0, 1)}
    f0 = {}
    for sid, (pcm, audio, sr) in results.items():
        f0[sid] = median_f0(audio, sr)
        print(f"sid={sid} dur={len(audio) / sr:.2f}s f0={f0[sid]:.0f}Hz")

    assert results[0][0] != results[1][0], "speaker_id no cambia el audio"
    assert f0[1] > f0[0] * 1.3, f"sid=1 no suena más agudo: {f0}"
    print("OK: sid=0 y sid=1 son hablantes distintos")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
