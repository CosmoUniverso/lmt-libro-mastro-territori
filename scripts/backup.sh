#!/usr/bin/env bash
set -euo pipefail
umask 077
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

[[ -f .env ]] || { echo "File .env mancante" >&2; exit 1; }
set -a
source .env
set +a

backup_root="${LMT_BACKUP_PATH:-/srv/lmt/backups}"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$backup_root/$timestamp"
mkdir -p "$target"
chmod 700 "$target"

compose=(docker compose --env-file .env -f deploy/compose.yaml)
"${compose[@]}" exec -T db pg_dump -U mastro -d mastro -Fc > "$target/database.dump"
tar -C "${LMT_DATA_PATH}" -czf "$target/data.tar.gz" .
"${compose[@]}" exec -T caddy tar -C /data -czf - . > "$target/caddy-data.tar.gz"

git rev-parse HEAD > "$target/git-commit.txt"
"${compose[@]}" exec -T app python -m app.cli version > "$target/app-version.txt"
(
  cd "$target"
  sha256sum database.dump data.tar.gz caddy-data.tar.gz git-commit.txt app-version.txt > SHA256SUMS
)

echo "$target"
