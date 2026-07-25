# LMT - Libro Mastro Territori

Web app locale per amministrare uscite, rientri, documenti e percorrenza dei territori, con integrazione controllata del **Generatore di Territori**.

## Stato

Versione: **0.4.0 development baseline**.

È un progetto eseguibile e testato localmente, ma non è ancora dichiarato production-ready. Prima dell'uso reale restano necessarie la prova sul server Windows/WSL2, PostgreSQL reale, HTTPS/VPN, backup/ripristino e riconciliazione incrementale dei futuri cambiamenti territoriali.

## Funzioni implementate

- web app responsive e PWA per Windows, Linux, macOS, Android e iOS;
- login locale, ruoli e token API;
- anagrafica fratelli;
- copie fisiche e digitali;
- uscite e rientri atomici;
- prevenzione delle doppie assegnazioni anche nel database;
- percorrenza a 6 e 12 mesi;
- fisico + digitale nella stessa assegnazione conteggiati come **un solo territorio predicato**;
- segnalazioni oltre tre mesi;
- API REST e CLI;
- esportazioni CSV/JSON;
- audit di base;
- integrazione locale del Generatore di Territori V13;
- fingerprint degli input e rigenerazione solo quando cambiano;
- import del workbook generato;
- mappa HTML autonoma con pallini, colori e mesh;
- tabelle XLSX per territorio;
- sezione Generatore riservata ad admin e Reparto Territori;
- storico dei run, report e hash;
- migrazioni Alembic;
- deployment Windows + WSL2 + Docker Compose + PostgreSQL;
- documentazione operativa e manutentiva.

## Mappa privata

La mappa non usa servizi cartografici esterni. Contiene:

- un pallino per ogni indirizzo;
- un colore per ogni territorio;
- una mesh grafica che collega gli indirizzi appartenenti allo stesso territorio;
- ricerca, filtro, pan e zoom;
- una vista generale e una vista per territorio.

La mesh indica l'appartenenza territoriale, non un percorso stradale. Mappe e tabelle sono accessibili soltanto ai ruoli `admin` e `territory_department`.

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

Nella prima fase LMT può ricreare il catalogo con `bootstrap_reset`, ma soltanto prima della prima uscita registrata. Dopo l'avvio operativo il reset viene bloccato: servirà il riconciliatore incrementale descritto in `docs/generator/INCREMENTAL_RECONCILIATION.md`.

## Vincolo local-only

Il normale funzionamento non dipende da:

- Google, AWS, Azure o altri cloud;
- Firebase o Supabase cloud;
- CDN, font o mappe remote;
- autenticazione esterna;
- telemetria;
- storage o backup esterni.

Applicazione, database, documenti, mappe, log e backup rimangono sul server locale. L'accesso esterno previsto è tramite VPN privata.

## Avvio di sviluppo

Richiede Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate          # Linux/macOS/WSL2
# .venv\Scripts\activate         # Windows PowerShell
python -m pip install -r requirements.txt
cp .env.example .env
python -m alembic upgrade head
python -m app.cli create-admin --username admin
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Aprire `http://localhost:8000`.

## Configurazione del Generatore

I dati reali non devono essere inseriti nel repository. Configurare in `.env` percorsi locali equivalenti a:

```dotenv
GENERATOR_ENABLED=true
GENERATOR_INPUT=/srv/lmt/private/generator/Censimento.xlsx
GENERATOR_CONFIG=/srv/lmt/private/generator/config_locale.json
GENERATOR_GRAPH=/srv/lmt/private/generator/rete_pedonale.graphml
GENERATOR_SEED_CACHE=/srv/lmt/private/generator/geocodifica_cache.sqlite
GENERATOR_WALKING_CACHE=/srv/lmt/private/generator/distanze_pedonali.npz
```

Comandi:

```bash
python -m app.cli generator status --fingerprint
python -m app.cli generator sync --if-changed
python -m app.cli generator runs
```

## Test e migrazioni

```bash
python -m pytest -q
python -m alembic upgrade head
python -m alembic check
```

## Documentazione

Iniziare da [`docs/00_START_HERE.md`](docs/00_START_HERE.md).

Documenti specifici del collegamento:

- [`docs/generator/INTEGRATION.md`](docs/generator/INTEGRATION.md)
- [`docs/generator/MAP_PRIVACY.md`](docs/generator/MAP_PRIVACY.md)
- [`docs/generator/AUTOMATIC_SYNC.md`](docs/generator/AUTOMATIC_SYNC.md)
- [`docs/generator/INCREMENTAL_RECONCILIATION.md`](docs/generator/INCREMENTAL_RECONCILIATION.md)
- [`docs/generator/PRIVATE_DATA_LAYOUT.md`](docs/generator/PRIVATE_DATA_LAYOUT.md)

## Repository

Nome tecnico previsto: `lmt-libro-mastro-territori`  
Titolo: **LMT - Libro Mastro Territori**  
Visibilità consigliata: **privata**.

Non committare censimento, coordinate, cache, grafi, output reali, `.env`, password o backup.
