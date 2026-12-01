#!/usr/bin/env bash
# Runs every time the codespace starts: serve the app on port 8000 (Codespaces forwards it privately).
cd "$(dirname "$0")/.."
pkill -f "flats serve" 2>/dev/null || true
setsid nohup .venv/bin/flats serve --port 8000 > /tmp/flats-serve.log 2>&1 < /dev/null &
echo "Flat finder starting on port 8000 (log: /tmp/flats-serve.log)"
