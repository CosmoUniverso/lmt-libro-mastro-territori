# Operazioni Windows + WSL2

La procedura completa è in `PILOT_DEPLOYMENT.md`. Questo documento raccoglie le operazioni ricorrenti.

## Layout WSL2

```text
/srv/lmt/app                 repository
/srv/lmt/data                mappe, tabelle, export e file applicativi
/srv/lmt/private/generator   censimento, config, cache e grafo
/srv/lmt/backups             backup timestampati
```

Non conservare il database PostgreSQL dentro il repository. Il volume Docker nominato è l'impostazione predefinita; un percorso host dedicato può essere configurato solo dopo una prova di permessi e ripristino.

## Comando Compose

```bash
compose='docker compose --env-file .env -f deploy/compose.yaml'
```

Nei comandi seguenti è scritto per esteso per evitare ambiguità.

## Avvio e arresto

```bash
docker compose --env-file .env -f deploy/compose.yaml up -d
docker compose --env-file .env -f deploy/compose.yaml stop
docker compose --env-file .env -f deploy/compose.yaml down
```

Non usare `down -v`: cancellerebbe i volumi PostgreSQL/Caddy.

## Stato e log

```bash
docker compose --env-file .env -f deploy/compose.yaml ps
docker compose --env-file .env -f deploy/compose.yaml logs --tail=200 app
docker compose --env-file .env -f deploy/compose.yaml logs -f scheduler
docker compose --env-file .env -f deploy/compose.yaml exec app python -m app.cli doctor
```

## Aggiornamento applicazione

```bash
cd /srv/lmt/app
./scripts/backup.sh
git fetch --all --prune
git status
git pull --ff-only
docker compose --env-file .env -f deploy/compose.yaml build --pull app scheduler
docker compose --env-file .env -f deploy/compose.yaml up -d
docker compose --env-file .env -f deploy/compose.yaml exec app python -m app.cli doctor
```

Prima di aggiornare, leggere `CHANGELOG.md` e `docs/RELEASE_PROCESS.md`.

## Primo caricamento territoriale

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli generator status --fingerprint

docker compose --env-file .env -f deploy/compose.yaml exec app \
  python -m app.cli generator sync --if-changed
```

Controllare report, mappa e tabelle prima di iniziare lo storico operativo.

## Sincronizzazione pianificata

La modalità corrente è `bootstrap_reset`. Dopo la prima uscita il backend rifiuta il reset. Non abilitare una rigenerazione automatica non presidiata finché non è disponibile la riconciliazione incrementale.

## Rete

- Caddy: porte 80/443 su LAN/VPN;
- app diretta: `127.0.0.1:8000`;
- PostgreSQL: solo rete Docker interna;
- nessun port forwarding WAN;
- firewall Windows limitato al profilo Private.

## Account

- account Windows dedicato;
- credenziali PostgreSQL e segreti applicativi separati;
- directory private con permessi minimi;
- nessun uso quotidiano come amministratore;
- due amministratori LMT attivi prima dell'uso regolare.
