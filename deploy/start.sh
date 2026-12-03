#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [[ ! -f .env ]]; then
  echo 'Execute configure.py antes de iniciar.' >&2
  exit 1
fi
set -a
source .env
set +a
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-18080}" --workers 1 --no-access-log
