#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "Starting ToneScript Studio..."

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
  .venv/bin/pip install -r backend/requirements.txt
fi

if [ ! -d "frontend/dist" ]; then
  (cd frontend && npm install && npm run build)
fi

export PYTHONPATH="$ROOT/backend"
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --app-dir "$ROOT/backend"
