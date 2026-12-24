# One image: FastAPI serves the API and the chat page.
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend .
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache
COPY backend backend
# The photo model (370 MB) goes into the image, so a cold start never downloads it.
ENV FASTEMBED_CACHE_PATH=/app/models
RUN .venv/bin/python -c "from backend.photos import image_model; image_model()"
COPY --from=ui /ui/out frontend/out
RUN useradd app
USER app
# Settings and keys come from the environment, never from the image.
CMD ["sh", "-c", "exec .venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port $PORT"]
