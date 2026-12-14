# Brew Buddy demo: React UI + FastAPI + the pipeline, one image.

# 1) Build the UI
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# 2) Python app
FROM python:3.14-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/opt/hf
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the embedding model into the image: no 2.3 GB download on every start.
COPY embedder.py ./
COPY config/retrieval.yaml config/
RUN python -c "from huggingface_hub import snapshot_download; from embedder import _MODEL_FILES; snapshot_download('BAAI/bge-m3', allow_patterns=_MODEL_FILES)"
# The model is baked in: never contact Hugging Face at runtime.
ENV HF_HUB_OFFLINE=1

COPY . .
COPY --from=web /web/dist web/dist

RUN useradd --create-home app && mkdir -p data .cache && chown -R app data .cache
USER app

EXPOSE 8000
# One worker: the rate limiter and daily budget live in this process.
CMD ["uvicorn", "server.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--proxy-headers"]
