#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -e .env ]]; then
  echo ".env esiste già; nessuna modifica eseguita." >&2
  exit 1
fi

command -v openssl >/dev/null || { echo "openssl non trovato" >&2; exit 1; }
secret_key="$(openssl rand -base64 48 | tr -d '\n')"
postgres_password="$(openssl rand -base64 36 | tr -d '\n')"

cp .env.example .env
python - "$secret_key" "$postgres_password" <<'PY'
from pathlib import Path
import sys
path = Path('.env')
text = path.read_text(encoding='utf-8')
text = text.replace('CHANGE-ME-WITH-A-LONG-RANDOM-SECRET', sys.argv[1])
text = text.replace('CHANGE-ME-WITH-A-RANDOM-DATABASE-PASSWORD', sys.argv[2])
path.write_text(text, encoding='utf-8')
PY
chmod 600 .env

echo "Creato .env con segreti casuali. Verificare i percorsi prima dell'avvio."
