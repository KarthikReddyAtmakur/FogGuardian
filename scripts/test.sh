#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export DEMO_ONLY=1
.venv/bin/ruff check backend tests scripts
.venv/bin/ruff format --check backend tests scripts
.venv/bin/python -m pytest -q
.venv/bin/cfn-lint -r us-east-1 -t infrastructure/template.yaml infrastructure/foundation.yaml
npm run lint
npm test
