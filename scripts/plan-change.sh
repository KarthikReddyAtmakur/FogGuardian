#!/bin/sh
# Prepare reviewed change sets only. Never execute or delete a stack here.
set -eu
cd "$(dirname "$0")/.."
test "${APPROVED_CHANGESET:-}" = yes || { echo "Review the infrastructure templates before preparing a change set."; exit 2; }
exec .venv/bin/python -m scripts.cloud_plan "$@"
