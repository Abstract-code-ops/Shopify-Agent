#!/usr/bin/env bash
# Local development with live reload: API on :8000, chat page on :3000. Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose up -d qdrant   # used when QDRANT_URL is empty in .env
trap 'kill 0' EXIT
uv run uvicorn backend.main:app --reload --port 8000 &
npm --prefix frontend run dev &
wait
