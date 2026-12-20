#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
PYTHON="$BACKEND/.venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
  echo "Creating backend virtual environment..."
  python3 -m venv "$BACKEND/.venv"
  "$PYTHON" -m pip install --upgrade pip
  "$PYTHON" -m pip install -r "$BACKEND/requirements-dev.txt"
fi

if [[ ! -f "$BACKEND/.env" ]]; then
  cp "$ROOT/.env.example" "$BACKEND/.env"
  echo "Created backend/.env from .env.example. Set SECRET_KEY before exposing this instance."
fi

echo "Applying database migrations..."
(cd "$BACKEND" && "$PYTHON" -m alembic upgrade head)

pids=()
cleanup() {
  for pid in "${pids[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

(cd "$BACKEND" && "$PYTHON" -m uvicorn app.main:app --reload --port 8000) &
pids+=($!)
(cd "$BACKEND" && "$PYTHON" -m app.worker.runner) &
pids+=($!)
(cd "$BACKEND" && "$PYTHON" -m app.scheduler.runner) &
pids+=($!)

if [[ ! -d "$FRONTEND/node_modules" ]]; then
  (cd "$FRONTEND" && npm install)
fi
(cd "$FRONTEND" && npm run dev) &
pids+=($!)

echo ""
echo "API:      http://localhost:8000"
echo "Docs:     http://localhost:8000/docs"
echo "Frontend: http://localhost:5173"
echo "Press Ctrl+C to stop everything."

wait
