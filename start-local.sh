#!/bin/sh
# Run both services in the foreground, without a second routing worker.
set -eu
cd "$(dirname "$0")"
test -x .venv/bin/python && test -x frontend/node_modules/.bin/vite || {
  echo "Install backend and frontend dependencies first (README Stage 6)." >&2
  exit 1
}
.venv/bin/python -m uvicorn backend.server:app --host 127.0.0.1 --port 8000 --workers 1 &
backend=$!
trap 'kill "$backend" 2>/dev/null || true; wait "$backend" || true' EXIT
trap 'exit 130' INT TERM
sleep 1
kill -0 "$backend" || exit 1
cd frontend
node_modules/.bin/vite --host 127.0.0.1 --strictPort
