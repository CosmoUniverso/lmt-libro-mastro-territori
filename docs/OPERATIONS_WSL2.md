# Operazioni Windows + WSL2

## Layout consigliato

Host Windows:

```text
D:\MastroTerritori\
├── postgres\
├── data\
├── private\generator\
├── backups\
├── logs\
└── secrets\
```

WSL2:

```text
/srv/lmt/app       # repository
/srv/lmt/private   # mount o collegamento ai dati privati
/srv/lmt/data      # output applicativi
```

## Avvio

```bash
cp .env.example .env
# generare SECRET_KEY e POSTGRES_PASSWORD
# impostare LMT_DATA_PATH e LMT_GENERATOR_PRIVATE_PATH
docker compose -f deploy/compose.yaml up -d --build
```

Il container applicativo esegue `alembic upgrade head` prima dell'avvio web.

## Primo caricamento territoriale

1. collocare i file reali nella directory privata;
2. configurare `.env`;
3. eseguire `python -m app.cli generator status --fingerprint` nel container;
4. creare e verificare un backup;
5. eseguire `python -m app.cli generator sync --if-changed`;
6. controllare report, mappa e tabelle;
7. soltanto dopo la revisione iniziare a registrare uscite.

## Sincronizzazione pianificata

Lo script `deploy/windows/register-generator-sync-task.ps1` crea il controllo giornaliero. Dopo la prima uscita, lasciarlo disabilitato finché non è disponibile la riconciliazione incrementale. Il backend blocca comunque ogni reset distruttivo.

## Rete

- pubblicare il sito soltanto sulle interfacce LAN/VPN necessarie;
- non pubblicare PostgreSQL;
- nessun port forwarding WAN;
- usare HTTPS prima della produzione;
- limitare la porta 8000 durante lo sviluppo.

## Account

- account Windows dedicato;
- utente WSL2 dedicato;
- credenziali PostgreSQL dedicate;
- directory private leggibili solo dai servizi necessari;
- nessun uso quotidiano come amministratore.
