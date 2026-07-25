#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then
  echo "Uso: $0 /percorso/backup/YYYYMMDDTHHMMSSZ" >&2
  exit 2
fi
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
backup_dir="$(realpath "$1")"
for required in database.dump data.tar.gz caddy-data.tar.gz SHA256SUMS; do
  [[ -f "$backup_dir/$required" ]] || { echo "Backup incompleto: manca $required" >&2; exit 1; }
done
(
  cd "$backup_dir"
  sha256sum -c SHA256SUMS
)
[[ "${CONFIRM_RESTORE:-}" == "RESTORE" ]] || {
  echo "Operazione distruttiva. Rieseguire con CONFIRM_RESTORE=RESTORE" >&2; exit 1;
}
[[ -f .env ]] || { echo "File .env mancante" >&2; exit 1; }
set -a
source .env
set +a
compose=(docker compose --env-file .env -f deploy/compose.yaml)

"${compose[@]}" stop app scheduler caddy
"${compose[@]}" exec -T db dropdb -U mastro --if-exists mastro
"${compose[@]}" exec -T db createdb -U mastro mastro
"${compose[@]}" exec -T db pg_restore -U mastro -d mastro --no-owner --no-privileges < "$backup_dir/database.dump"
find "${LMT_DATA_PATH:?}" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
tar -C "$LMT_DATA_PATH" -xzf "$backup_dir/data.tar.gz"
"${compose[@]}" run --rm --no-deps -T caddy sh -c 'find /data -mindepth 1 -maxdepth 1 -exec rm -rf -- {} + && tar -C /data -xzf -' < "$backup_dir/caddy-data.tar.gz"
"${compose[@]}" up -d app scheduler caddy
"${compose[@]}" exec -T app python -m app.cli doctor
