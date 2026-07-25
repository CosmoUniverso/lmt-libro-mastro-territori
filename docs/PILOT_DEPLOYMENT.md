# Deployment pilot — Windows + WSL2

## Stato

Questa procedura prepara un'installazione pilot locale. Prima di inserire dati operativi reali devono essere superati i controlli finali elencati in fondo.

## Componenti

- Windows 11 con account dedicato;
- WSL2 Debian;
- Docker Desktop con integrazione WSL2;
- Caddy locale per HTTPS;
- FastAPI/LMT;
- PostgreSQL 17;
- scheduler notifiche;
- directory dati e generatori fuori dal repository.

## 1. Preparazione directory in WSL2

```bash
sudo mkdir -p /srv/lmt/{data,private/generator,backups}
LMT_GROUP="$(getent group 10001 | cut -d: -f1)"
if [ -z "$LMT_GROUP" ]; then
  sudo groupadd --gid 10001 lmt-data
  LMT_GROUP=lmt-data
fi
sudo usermod -aG "$LMT_GROUP" "$USER"
sudo chown -R "$USER":"$LMT_GROUP" /srv/lmt/data /srv/lmt/private /srv/lmt/backups
sudo chmod -R 2770 /srv/lmt/data /srv/lmt/private /srv/lmt/backups
# Chiudere e riaprire la sessione WSL, oppure: newgrp "$LMT_GROUP"
```

## 2. Clone

```bash
cd /srv/lmt
git clone https://github.com/CosmoUniverso/lmt-libro-mastro-territori.git app
cd app
```

Se il repository viene reso privato, usare SSH o autenticazione GitHub invece del clone anonimo.

## 3. Configurazione

```bash
./scripts/init_server_env.sh
nano .env
```

Valori da impostare almeno:

```dotenv
ENVIRONMENT=pilot
APP_TIMEZONE=Europe/Rome
SESSION_HTTPS_ONLY=true
LMT_APP_BIND_ADDRESS=127.0.0.1
LMT_BIND_ADDRESS=0.0.0.0
LMT_SITE_ADDRESSES=https://lmt.local
ALLOWED_HOSTS=lmt.local,localhost,127.0.0.1
LMT_DATA_PATH=/srv/lmt/data
LMT_GENERATOR_PRIVATE_PATH=/srv/lmt/private/generator
GENERATOR_ENABLED=true
```

`init_server_env.sh` genera `SECRET_KEY` e `POSTGRES_PASSWORD`; non copiarli in Git, chat, ticket o documentazione.

## 4. File privati del Generatore

Collocare, con questi nomi o aggiornando il codice/configurazione:

```text
/srv/lmt/private/generator/
├── Censimento.xlsx
├── config_locale.json
├── rete_pedonale.graphml
├── geocodifica_cache.sqlite
└── distanze_pedonali.npz
```

Proteggere la directory:

```bash
sudo chgrp -R "$LMT_GROUP" /srv/lmt/private
sudo chmod -R 2770 /srv/lmt/private
```

## 5. Verifica sorgente

```bash
./scripts/verify.sh
docker compose --env-file .env -f deploy/compose.yaml config
```

## 6. Avvio

```bash
docker compose --env-file .env -f deploy/compose.yaml up -d --build
docker compose --env-file .env -f deploy/compose.yaml ps
docker compose --env-file .env -f deploy/compose.yaml logs --tail=100 app db caddy scheduler
```

## 7. Primo amministratore

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli create-admin --username admin

docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli doctor
```

La password viene chiesta interattivamente e non deve essere passata nella shell history.

## 8. Certificato HTTPS locale

```bash
docker compose --env-file .env -f deploy/compose.yaml \
  cp caddy:/data/caddy/pki/authorities/local/root.crt ./lmt-local-ca.crt
```

Distribuire e considerare attendibile il certificato soltanto sui dispositivi autorizzati. Vedere `HTTPS_LOCAL.md`.

## 9. Primo caricamento dei territori

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli generator status --fingerprint

docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli generator sync --if-changed
```

Dalla UI verificare:

- numero dei territori;
- numero di indirizzi e famiglie;
- mappa generale;
- mappe e tabelle individuali;
- report del run;
- assenza di errori o elementi inattesi.

Non registrare uscite prima di avere approvato il primo catalogo. Dopo la prima uscita, il reset completo viene bloccato.

## 10. Utenti iniziali

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli user add reparto --role territory_department --role operator
```

Gli altri account possono essere creati dalla sezione **Utenti** dall'amministratore.

## 11. Backup iniziale

```bash
./scripts/backup.sh
```

Copiare il backup su un secondo supporto e provare il ripristino in un ambiente separato prima dell'uso definitivo.

## 12. Accesso

Aprire l'indirizzo configurato in `LMT_SITE_ADDRESSES`, per esempio:

```text
https://lmt.local
```

Per accesso dall'esterno usare la VPN privata. Non configurare port forwarding WAN.

## Gate prima dei dati reali

- container tutti `healthy`/attivi;
- `mastro doctor` senza errori;
- login HTTPS da almeno un PC e un telefono;
- certificato installato correttamente;
- prova di uscita/rientro su dati di test;
- prova doppia assegnazione concorrente su PostgreSQL;
- backup completato;
- ripristino provato su ambiente separato;
- revisione della mappa e del workbook;
- repository e directory private senza dati sensibili pubblicati.
