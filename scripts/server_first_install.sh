#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

command -v docker >/dev/null || { echo "Docker non trovato." >&2; exit 1; }
docker compose version >/dev/null || { echo "Docker Compose v2 non disponibile." >&2; exit 1; }

sudo mkdir -p /srv/lmt/{data,private/generator,backups}
LMT_GROUP="$(getent group 10001 | cut -d: -f1 || true)"
if [[ -z "$LMT_GROUP" ]]; then
  sudo groupadd --gid 10001 lmt-data
  LMT_GROUP=lmt-data
fi
sudo usermod -aG "$LMT_GROUP" "$USER"
sudo chown -R "$USER":"$LMT_GROUP" /srv/lmt/data /srv/lmt/private /srv/lmt/backups
sudo chmod -R 2770 /srv/lmt/data /srv/lmt/private /srv/lmt/backups

if [[ ! -f .env ]]; then
  ./scripts/init_server_env.sh
fi

./scripts/verify.sh
docker compose --env-file .env -f deploy/compose.yaml config >/dev/null

echo
echo "Preparazione completata."
echo "1. Modificare .env e configurare hostname/IP reali."
echo "2. Copiare i file privati del Generatore in /srv/lmt/private/generator/."
echo "3. Avviare con: docker compose --env-file .env -f deploy/compose.yaml up -d --build"
echo "4. Creare l'admin con: docker compose --env-file .env -f deploy/compose.yaml exec app python -m app.cli create-admin --username admin"
echo "5. Riaprire la sessione WSL per applicare il nuovo gruppo, se appena creato."
