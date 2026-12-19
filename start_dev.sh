#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Starting Andaaz Se Backend (http://localhost:8000)..."
(
  cd "$ROOT_DIR/backend"
  .venv/bin/uvicorn app.main:app --reload --port 8000
) &
BACKEND_PID=$!

echo "Starting Andaaz Se Frontend (http://localhost:3000)..."
(
  cd "$ROOT_DIR/frontend"
  npm run dev
) &
FRONTEND_PID=$!

trap 'kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true' EXIT
wait
