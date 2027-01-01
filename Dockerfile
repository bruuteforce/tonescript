# Multi-stage Dockerfile for ToneScript (Linux amd64, Windows Docker Desktop, and Raspberry Pi 5 arm64)

FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TONESCRIPT_DATA_DIR=/app/data \
    TONESCRIPT_MODELS_DIR=/app/models \
    TONESCRIPT_FRONTEND_DIST_DIR=/app/frontend/dist

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    espeak-ng \
    libsndfile1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements-kokoro.txt backend/requirements-tinyasr.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt \
    && pip install --no-cache-dir -r backend/requirements-kokoro.txt \
    && pip install --no-cache-dir -r backend/requirements-tinyasr.txt

COPY backend/ ./backend/
COPY presets/ ./presets/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN mkdir -p /app/data /app/models
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

WORKDIR /app/backend
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
