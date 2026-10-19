#!/usr/bin/env bash
# One-time setup: virtual environment, dependencies, Chromium and the dashboard build.
#   scripts/setup.sh            # everything
#   SKIP_WEB=1 scripts/setup.sh # command line only, no Node needed
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
if ! "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 or newer is required (found: $("$PYTHON" -V 2>&1))." >&2
  echo "Install a newer Python, or run: PYTHON=/path/to/python3.12 scripts/setup.sh" >&2
  exit 1
fi

[ -d .venv ] || "$PYTHON" -m venv .venv
# shellcheck disable=SC1091
. .venv/bin/activate
pip install --upgrade pip >/dev/null
pip install -e ".[dev]"
playwright install chromium

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created agent/.env. Add your ANTHROPIC_API_KEY to it before running an audit."
fi

if [ "${SKIP_WEB:-0}" = "1" ]; then
  echo "Skipping the dashboard build (SKIP_WEB=1)."
elif command -v npm >/dev/null 2>&1; then
  (cd web && npm ci && npm run build)
else
  echo "npm not found: skipping the dashboard. Install Node 22.12+ and run: make web-install web-build"
fi

echo
echo "Setup complete. Activate the environment with:  source .venv/bin/activate"
