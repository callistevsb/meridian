#!/usr/bin/env bash
# Start the Meridian dashboard: API on 127.0.0.1:8000, page on http://localhost:5173
# Ctrl+C stops both. Both listen on this computer only (not on your network).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "Missing .env: copy .env.example to .env and add your Alpaca paper keys." >&2
  exit 1
fi
if [ ! -d frontend/node_modules ]; then
  echo "First run: installing frontend packages..."
  (cd frontend && npm install --no-fund --no-audit)
fi

uv run uvicorn backend.api.app:app --host 127.0.0.1 --port 8000 &
API_PID=$!
trap 'kill "$API_PID" 2>/dev/null || true' EXIT INT TERM

echo "Dashboard: http://localhost:5173  (Ctrl+C to stop)"
cd frontend
npm run dev
