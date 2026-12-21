#!/usr/bin/env bash
# Start Qdrant, the FastAPI backend and the Next.js UI together.
# In Codespaces, port 3000 opens in your browser automatically.
# Stop everything with Ctrl+C.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ] && [ -z "${GEMINI_API_KEY:-}" ]; then
  echo "No .env and no Codespaces secrets found — add your keys first (see README, step 1)." >&2
  exit 1
fi

if ! docker ps --format '{{.Names}}' | grep -qx qdrant; then
  if docker ps -a --format '{{.Names}}' | grep -qx qdrant; then
    docker start qdrant >/dev/null
  else
    docker run -d --name qdrant -p 6333:6333 -p 6334:6334 \
      -v "$(pwd)/qdrant_storage:/qdrant/storage" qdrant/qdrant >/dev/null
  fi
fi
echo "Qdrant      http://localhost:6333/dashboard"

if [ -f .env ]; then set -a; . ./.env; set +a; fi

trap 'kill 0' EXIT
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload &
echo "Backend     http://localhost:8000/docs"
( cd frontend && NEXT_PUBLIC_CHAT_API_URL= npm run dev -- --hostname 0.0.0.0 --port 3000 ) &
echo "Chat UI     http://localhost:3000   (inspector on the right, traces at /dashboard)"
wait
