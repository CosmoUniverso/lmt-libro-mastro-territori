# Avvio rapido sul server Windows + WSL2

Questa procedura è il percorso minimo per installare la release pilot. La procedura completa e i gate sono in `PILOT_DEPLOYMENT.md`.

## Prerequisiti Windows

Eseguire PowerShell come amministratore:

```powershell
wsl --install -d Debian
```

Riavviare Windows. Installare Docker Desktop e abilitare:

- backend WSL2;
- integrazione con Debian;
- avvio automatico di Docker Desktop con Windows.

## Preparazione in Debian/WSL2

```bash
sudo apt update
sudo apt install -y git openssl ca-certificates
cd /srv
sudo mkdir -p lmt
sudo chown "$USER":"$USER" /srv/lmt
cd /srv/lmt
git clone https://github.com/CosmoUniverso/lmt-libro-mastro-territori.git app
cd app
./scripts/server_first_install.sh
```

Modificare `.env`:

```bash
nano .env
```

Impostare almeno l'hostname o l'IP realmente raggiungibile, per esempio:

```dotenv
LMT_SITE_ADDRESSES=https://lmt.local,https://192.168.1.50
ALLOWED_HOSTS=lmt.local,192.168.1.50,localhost,127.0.0.1
```

Copiare i file privati del Generatore in:

```text
/srv/lmt/private/generator/
```

Avviare:

```bash
docker compose --env-file .env -f deploy/compose.yaml up -d --build
docker compose --env-file .env -f deploy/compose.yaml ps
docker compose --env-file .env -f deploy/compose.yaml logs --tail=100 app db caddy scheduler
```

Creare il primo amministratore:

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli create-admin --username admin
```

Verificare:

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app python -m app.cli doctor
curl -k https://127.0.0.1/api/v1/health
```

Eseguire il primo import territoriale soltanto dopo avere copiato e controllato i file privati:

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli generator status --fingerprint

docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli generator sync --if-changed
```

Estrarre la CA locale di Caddy:

```bash
docker compose --env-file .env -f deploy/compose.yaml \
  cp caddy:/data/caddy/pki/authorities/local/root.crt ./lmt-local-ca.crt
```

Installare `lmt-local-ca.crt` come autorità attendibile soltanto sui dispositivi autorizzati. Configurare DNS locale o file hosts affinché `lmt.local` punti all'IP LAN/VPN del server.

## Primo backup

```bash
./scripts/backup.sh
```

Non iniziare l'uso reale finché non è stato provato un ripristino in un ambiente separato.
