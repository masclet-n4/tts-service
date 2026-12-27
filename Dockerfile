# syntax=docker/dockerfile:1
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

# Modelo oficial sharvard (Hugging Face), verificado por SHA-256 (docs/research.md).
# Nunca en git: se descarga en el build.
RUN mkdir -p modelos \
 && curl -fsSL --retry 3 --retry-delay 2 -o modelos/es_ES-sharvard-medium.onnx \
      https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx \
 && curl -fsSL --retry 3 --retry-delay 2 -o modelos/es_ES-sharvard-medium.onnx.json \
      https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/sharvard/medium/es_ES-sharvard-medium.onnx.json \
 && echo "234dc4cf0fdb53ccb76b9b2c4d7ef1330364762674c1b78c1b62d8608c528a54  modelos/es_ES-sharvard-medium.onnx" | sha256sum -c - \
 && echo "c3d92a576c2fb5ac5120c9feeb6dd09e6577a564e20c75b91981ee1ceb441a90  modelos/es_ES-sharvard-medium.onnx.json" | sha256sum -c -

ENV TTS_MODEL_PATH=/app/modelos/es_ES-sharvard-medium.onnx \
    TTS_JOBS_DIR=/app/jobs \
    TTS_PORT=8000
RUN useradd -m appuser && mkdir -p /app/jobs && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
CMD ["python", "app.py"]
