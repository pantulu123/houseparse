#!/usr/bin/env bash
# One-time setup when the codespace is created: Python deps, UI build, starter config.
set -euo pipefail
cd "$(dirname "$0")/.."
python -m pip install --quiet --user uv
export PATH="$HOME/.local/bin:$PATH"
uv sync --frozen
(cd web && npm ci --no-audit --no-fund && npm run build)
[ -f config.yaml ] || cp config.example.yaml config.yaml
echo "Setup complete."
