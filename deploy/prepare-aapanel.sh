#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bina_python="${1:-python3.12}"
"$bina_python" -c 'import sys; assert sys.version_info >= (3,12), "Use Python 3.12 ou superior"'
"$bina_python" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if [[ ! -f .env ]]; then
  .venv/bin/python configure.py
fi
mkdir -p data
chmod 700 data
printf '%s\n' 'Pronto. No Supervisor do aaPanel, use /bin/bash /CAMINHO/DO/PROJETO/deploy/start.sh'
printf '%s\n' 'Diretório de execução: pasta deste projeto; um processo; proxy HTTPS para 127.0.0.1:18080.'
