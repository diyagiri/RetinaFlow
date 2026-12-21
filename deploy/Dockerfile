# One container: React build served by FastAPI. Used by docker compose and by Hugging Face Spaces.
# Build from the repo root:  docker build -f deploy/Dockerfile -t retinaflow .
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend/ backend/
COPY simulation/ simulation/
COPY --from=web /web/dist frontend/dist
# real demo photos (DeepDRiD, CC BY-SA 4.0); the app falls back to drawings if this download fails
RUN python simulation/fetch_demo_images.py || echo "demo photos not downloaded; using synthetic drawings"
# Hugging Face Spaces runs as a non-root user and serves port 7860
RUN useradd -m -u 1000 app && mkdir -p /app/backend/storage && chown -R app /app
USER app
ENV RETINAFLOW_STORAGE=/app/backend/storage PORT=7860
EXPOSE 7860
WORKDIR /app/backend
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
