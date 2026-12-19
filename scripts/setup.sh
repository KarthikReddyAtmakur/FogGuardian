#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
PYTHON=${PYTHON:-python3.12}
"$PYTHON" -c 'import sys; assert sys.version_info[:2]==(3,12), "Use Python 3.12"'
"$PYTHON" -m venv .venv
deps=backend/requirements.txt
if [ "${1:-}" = --dev ]; then
  deps=backend/requirements-dev.txt
  npm ci --ignore-scripts
  npm run assets
  npx playwright install chromium
fi
.venv/bin/python -m pip install -q -r "$deps"
DEMO_ONLY=1 .venv/bin/python -c 'from backend.app.repository import connect; from backend.app.contracts import SCENARIOS; connect(); print("Ready with",len(SCENARIOS),"scenarios")'
