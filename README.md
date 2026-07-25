# LMT - Libro Mastro Territori

Web app locale per amministrare uscite, rientri, documenti, campagne e percorrenza dei territori, con integrazione controllata del **Generatore di Territori**.

## Stato

Versione: **0.6.0 pilot candidate**.

Il codice applicativo, i test SQLite e le migrazioni sono verificati. Prima di considerarlo production-ready devono ancora essere verificati sul server reale: Docker Compose, PostgreSQL, HTTPS sui dispositivi, concorrenza multiutente, backup/ripristino e comportamento del Generatore con i file privati definitivi.

## Funzioni implementate

- web app responsive/PWA per Windows, Linux, macOS, Android e iOS;
- login locale con Argon2, sessioni HTTPS, CSRF e limitazione dei tentativi;
- utenti, ruoli e permessi gestibili da UI, API e CLI;
- anagrafica fratelli con attivazione/disattivazione;
- territori con copia fisica e digitale;
- tag zona obbligatorio per ogni territorio, gestibile dagli amministratori;
- storico completo e illimitato delle uscite/rientri, con ultimi 3 movimenti in vista compatta;
- uscite e rientri atomici con blocco dei doppioni;
- disponibilità ordinata dal rientro più vecchio al più recente;
- territori fuori ordinati dall'uscita più vecchia;
- percorrenza a 6 e 12 mesi;
- fisico + digitale nella stessa assegnazione conteggiati come **un solo territorio predicato**;
- campagne speciali e tag;
- notifiche locali oltre tre mesi, deduplicate e visibili agli utenti autorizzati;
- API REST v1 e CLI;
- esportazioni CSV/JSON;
- audit delle operazioni principali;
- integrazione locale del Generatore di Territori V13;
- assegnazione iniziale automatica del tag zona dalla zona dominante degli indirizzi importati;
- fingerprint degli input e rigenerazione solo quando cambiano;
- import del workbook generato;
- mappa HTML autonoma con pallini, colori e mesh;
- tabelle XLSX per territorio;
- sezione Generatore riservata ad admin e Reparto Territori;
- migrazioni Alembic;
- deployment Windows + WSL2 + Docker Compose + PostgreSQL + Caddy HTTPS;
- backup e ripristino scriptati;
- documentazione operativa e manutentiva.

## Architettura operativa

```text
Browser/PWA su LAN o VPN
          |
       HTTPS
          |
        Caddy
          |
     FastAPI/LMT -------- filesystem locale
          |
      PostgreSQL
          |
 scheduler notifiche
```

Tutti i dati restano sul server locale. PostgreSQL non è pubblicato in rete. La porta HTTP diretta dell'applicazione è vincolata a `127.0.0.1`; i client usano Caddy su HTTPS.

## Mappa privata

La mappa non usa tile, font, CDN o servizi cartografici esterni. Contiene pallini per gli indirizzi, colore per territorio e una mesh grafica. La mesh indica appartenenza territoriale, non un percorso stradale. Mappe, coordinate e tabelle sono accessibili soltanto ai ruoli `admin` e `territory_department`.

## Collegamento con il Generatore

```text
Censimento privato + cache/grafo locali
                    |
                    v
       Generatore di Territori V13
                    |
          Workbook territoriale
                    |
                    v
        Validazione/importazione LMT
          /          |           \
   PostgreSQL   mappe HTML   tabelle XLSX
```

Nella prima fase LMT può ricreare il catalogo con `bootstrap_reset`, ma soltanto prima della prima uscita registrata. Dopo l'avvio operativo il reset viene bloccato: i cambiamenti successivi richiedono il riconciliatore incrementale descritto in `docs/generator/INCREMENTAL_RECONCILIATION.md`.

## Avvio di sviluppo

Richiede Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
# Per sviluppo locale: ENVIRONMENT=development, SESSION_HTTPS_ONLY=false,
# DATABASE_URL=sqlite:///./data/mastro.db
python -m alembic upgrade head
python -m app.cli create-admin --username admin
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Avvio pilot sul server

La procedura completa è in [`docs/PILOT_DEPLOYMENT.md`](docs/PILOT_DEPLOYMENT.md).

Comandi principali dopo avere configurato `.env`:

```bash
./scripts/verify.sh
docker compose --env-file .env -f deploy/compose.yaml config
docker compose --env-file .env -f deploy/compose.yaml up -d --build
docker compose --env-file .env -f deploy/compose.yaml exec app python -m app.cli create-admin --username admin
docker compose --env-file .env -f deploy/compose.yaml exec app python -m app.cli doctor
```

## Test verificati

```text
39 test automatici superati
Alembic upgrade: superato
Alembic check: nessuna differenza non migrata
Packaging editable: superato
Compilazione Python: superata
```

Docker, PostgreSQL reale e dispositivi client non sono disponibili nell'ambiente di verifica corrente e devono essere provati sul server destinatario.

## Dati privati

Non committare:

- censimento, indirizzi o coordinate reali;
- cache, grafo o distanze pedonali;
- workbook e mappe prodotti;
- `.env`, password, token e database;
- backup o log contenenti dati operativi.

## Documentazione

Iniziare da [`docs/00_START_HERE.md`](docs/00_START_HERE.md).

- installazione pilot: [`docs/PILOT_DEPLOYMENT.md`](docs/PILOT_DEPLOYMENT.md)
- avvio rapido server: [`docs/SERVER_QUICKSTART.md`](docs/SERVER_QUICKSTART.md)
- HTTPS locale: [`docs/HTTPS_LOCAL.md`](docs/HTTPS_LOCAL.md)
- utenti e permessi: [`docs/USER_MANAGEMENT.md`](docs/USER_MANAGEMENT.md)
- zone e storico: [`docs/TERRITORY_ZONES_AND_HISTORY.md`](docs/TERRITORY_ZONES_AND_HISTORY.md)
- backup/ripristino: [`docs/BACKUP_RESTORE.md`](docs/BACKUP_RESTORE.md)
- integrazione Generatore: [`docs/generator/INTEGRATION.md`](docs/generator/INTEGRATION.md)
- riconciliazione futura: [`docs/generator/INCREMENTAL_RECONCILIATION.md`](docs/generator/INCREMENTAL_RECONCILIATION.md)

## Licenza e visibilità

Non è stata ancora scelta una licenza di distribuzione. Il repository contiene soltanto codice e dati sintetici, ma la visibilità consigliata resta **privata** per ridurre l'esposizione della struttura interna.
