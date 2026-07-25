#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

python -m compileall -q app integrations tests
python -m pytest -q
python -m alembic upgrade head
python -m alembic check

if git grep -nE '(BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY|github_pat_|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})' -- . ':!scripts/verify.sh'; then
  echo "Possibile segreto rilevato nei file tracciati." >&2
  exit 1
fi

echo "Verifica completata."
