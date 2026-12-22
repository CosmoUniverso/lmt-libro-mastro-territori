# LMT — Libro Mastro Territori

Sorgenti della versione 0.16.0rc8.post1, ripuliti per la pubblicazione. Il codice applicativo proviene dalla consegna RC8.1. Il pacchetto non include dati, credenziali, binari o configurazioni di produzione. Non installare questo snapshot sul server operativo. La patch locale UI è separata e non è inclusa.

Prima di avviare i test o il programma, esegui `python scripts/restore_public_assets.py` per ricostruire le due icone PNG incluse in forma testuale.

# Collaudo LMT 0.16.0rc8

Per la confezione Windows privata apri LMT_Server.exe dopo aver estratto tutto. La guida RC8 copre installazione, aggiornamento, PWA e code (WINDOWS/GUIDA_SERVER_RC8.md). Lo sviluppo usa AVVIA_SVILUPPO, una porta locale e dati separati.

La personalizzazione si apre da Amministrazione → Personalizza interfaccia. La configurazione è separata per congregazione e ruolo. Una scelta personale di vista o ordinamento resta valida durante la sessione se il controllo è ancora visibile. Su una sessione nuova si applicano pagina, vista e ordinamento iniziali pubblicati. I filtri nascosti sono ignorati. I territori senza rientro seguono quelli con uno storico in entrambe le direzioni di ordinamento per data.

Il ruolo **Reparto Territori** (`territory_light`) usa un unico sportello per entrambi i registri. L'amministratore può creare un account con un nome semplice e univoco nell'installazione, per esempio `RepTerritori`, e scegliere la sua configurazione separatamente. La vista Tutti comprende le schede operative con stato, assegnatario e date. Il ruolo non ha accesso all'anagrafica amministrativa, allo storico da correggere, agli originali riservati o alle API.

Da **Amministrazione → Fratelli → Importa elenco di fratelli** si può incollare un nome per riga. L'anteprima distingue nuovi nominativi, nomi già presenti e righe ripetute. L'amministratore conferma soltanto i nuovi nomi. L'importazione del registro V2 rimane una procedura distinta.

Per accessi con password, il nuovo ruolo usa la stessa soglia minima degli account locali. Il PIN di sei cifre è un'opzione separata. Il launcher Windows la abilita per il proprio `https://localhost`. Su un ingresso privato remoto, l'amministratore dell'installazione abilita `PIN_PRIVATE_HOSTS` e `PIN_PRIVATE_NETWORKS` soltanto dopo aver verificato HTTPS, il nome esatto in `ALLOWED_HOSTS` e gli indirizzi sorgente reali del proxy. Al di fuori dell'ingresso autorizzato serve un account con password. [Guida Windows](WINDOWS/GUIDA_SERVER_RC6.md)

Estrai la confezione in una cartella separata ed esegui `AVVIA_SVILUPPO.cmd`. Il comando prepara il collaudo, avvia LMT e mostra l’indirizzo e gli account. Vedi la [guida RC5](docs/COLLAUDO_RC5.md) per originali, backup, accesso remoto e ritorno alla versione precedente.

## Catalogo incluso e gestione registro V2

Nella confezione privata completa, il PDF originale e il workbook dei 209 territori vanno verificati e aggiunti sul PC di collaudo. Dopo aver creato la congregazione, eseguire `CARICA_TERRITORI_209.cmd`. Il registro V2 si importa dall’interfaccia amministrativa `/admin/registro-v2`. Vedi [la procedura di collaudo](docs/COLLAUDO_RC5.md).

# LMT — Libro Mastro Territori

## v0.16.0rc1 — Migrazione V2 e preparazione distribuzione controllata (22/11/2026)

Questa è una **release candidata, non una certificazione di sicurezza o GDPR**. Comprende le funzioni della v0.16.0a3 e aggiunge:

- importazione/sincronizzazione transazionale del registro `lmt.simple_register.v1` con tracciamento per `row_id`, anteprima e rilevamento conflitti;
- registrazione dei rientri apparsi negli export V2 successivi, senza duplicare l'assegnazione;
- controllo esplicito cartaceo/digitale, libri ordinario/commerciale, nominativi simili, numeri storici, conflitti di date;
- schede storiche archiviate non assegnabili, in filtro separato;
- strumento di controllo offline del JSON senza nominativi e preflight PostgreSQL di sola lettura;
- script di preparazione di uno staging Windows separato dal server operativo;
- nuova migrazione Alembic `df172e29a101`, **da applicare solo dopo test sul clone e backup verificato**.

Documentazione: `MIGRAZIONE_V2_SENZA_PERDITA_DATI.md` e `PIANO_RELEASE_PRODUZIONE.md`.

# LMT - Libro Mastro Territori

## Novità v0.16.0a3 — Sportello operativo e catalogo rapido (collaudo, non produzione)

- **Sportello rapido** nel catalogo: nuova uscita per numero, persona, supporto (cartaceo/digitale/entrambi) e data; riconsegna per numero già presente. Controlli su ruoli, copie occupate, numeri inesistenti e date non coerenti gestiti dal dominio esistente.
- **Disponibilità reale** distinta per copia cartacea e digitale; un territorio con una copia fuori non viene indicato come interamente disponibile.
- **Catalogo filtrabile** per territori disponibili, con copie fuori, mai usciti, con fronte/retro mancanti, senza indirizzi strutturati e incompleti.
- **Ricerca** per numero, titolo, nome della zona e indirizzi importati; **ordinamento** anche per ultima riconsegna.
- **Elenco compatto e paginazione** (12, 24 o 48 schede per pagina): le immagini non vengono caricate tutte insieme nel browser.
- **Esportazione CSV** dell'elenco filtrato, con separatore `;`, UTF-8 BOM per Excel e neutralizzazione dei valori che potrebbero essere interpretati come formule.
- **Statistiche** immediate sul filtro attivo; link ai dettagli in caso di conflitto nelle operazioni rapide.
- **Selezione multi-congregazione**: test legacy aggiornato per verificare l'isolamento dei dati senza eseguire o richiedere il motore del Generatore (software separato).

**Compatibilità:** nessuna nuova migrazione database rispetto a v0.16.0a1. Non è stato alterato lo schema PostgreSQL o SQLite. I test più rilevanti (catalogo, assegnazioni, cronologia, zone, multi-congregazione) sono stati eseguiti in Linux; i test Windows e PostgreSQL reale sono ancora necessari.

## Novità della v0.16.0a1 (collaudo, non produzione)

- **Catalogo**: `/catalogo`, ricerca per numero, filtro zona, ordinamento 1→max/max→1 e ultima uscita crescente/decrescente.
- **Schede digitali**: importazione PDF con pagine alternate tabella/cartina, anteprime fronte/retro per numero, senza OCR inventato.
- **Excel**: importazione dati `Territorio 001`, ecc. soltanto se numerazione e copertura corrispondono a quelle del libro, senza sovrascrivere indirizzi già presenti.
- **Rientro rapido**: numero + data; se non esiste una sola assegnazione aperta apre il territorio e non modifica nulla.
- **Zone**: assegnazione modificabile anche dopo importazione, soltanto da amministratori.
- **Generatore**: menu, rotte web e API di generazione rimossi; il Generatore resta un software separato. Alcuni moduli legacy restano nel codice per la compatibilità con i cataloghi pregressi.

**Attenzione**: nuova migrazione Alembic `e209b1d6a151` per coordinate facoltative. Non applicarla al server di produzione senza backup verificato e collaudo PostgreSQL. La versione Windows è una RC di test.


Web app locale multi-congregazione per amministrare territori ordinari e commerciali, uscite, rientri, documenti, mappe, percorrenza e cataloghi versionati.

## Stato

Versione del codice recuperato: **0.15.3 (copia di sviluppo; non validata per produzione)**.

Il manifest storico `RELEASE_MANIFEST.json` descrive la v0.15.1 e non corrisponde ai file successivamente modificati.
La v0.15.2 includeva il fix di leggibilità della stampa; le modifiche 0.15.3 richiedono validazione sul server reale.

**Per la stampa**: vedi `CORREZIONI_STAMPA_V0152.md`. Da questa versione i civici non vengono mai nascosti con i puntini di sospensione; PORTIERE non presenta `Misto`; indirizzi separati quando c'è spazio.

La release introduce un unico sito LMT con un database centrale di controllo e un database operativo PostgreSQL separato per ogni congregazione. La suite automatica, inclusi multi-tenant SQLite, editor territorio, Undo/Redo, riferimenti mappa e stampa senza tagli, è verificata; PostgreSQL reale, Docker/Caddy, dispositivi mobili e disaster recovery devono ancora essere collaudati sul server destinatario.

## Architettura multi-congregazione

```text
Browser / PWA
      |
    HTTPS
      |
   Caddy
      |
     LMT
      |
      +-- database centrale lmt_control
      +-- database lmt_congregazione_1
      +-- database lmt_congregazione_2
      +-- database lmt_congregazione_n
```

Il database centrale contiene congregazioni, identità globali, appartenenze, stato tecnico e audit globale. Territori, fratelli, assegnazioni, documenti, note, audit locale e link temporanei restano esclusivamente nel database della congregazione.

Ogni congregazione usa inoltre directory private distinte:

```text
/data/congregations/<slug>/
/private/generator/<slug>/
```

La prima contiene documenti, mappe, importazioni, revisioni e backup locali. La seconda contiene censimento, configurazione, grafo e cache private del Generatore.

## Ruoli

- `general_admin`: crea, sospende e controlla le congregazioni; non opera automaticamente sui dati locali.
- `congregation_admin`: amministra una sola congregazione.
- `territory_department`, `operator`, `viewer`: ruoli locali già previsti.

Quando il `general_admin` crea una congregazione, LMT:

1. crea database e ruolo PostgreSQL dedicati;
2. applica tutte le migrazioni Alembic;
3. crea filesystem privato;
4. crea l’amministratore locale iniziale;
5. genera una password temporanea casuale e diversa per ogni congregazione;
6. obbliga il cambio password prima di consentire qualsiasi operazione.

Non viene usata una password fissa condivisa.

## Funzioni principali

- due libri indipendenti, ordinari e commerciali;
- storico completo delle uscite e dei rientri;
- percorrenza a 6 e 12 mesi;
- cataloghi versionati con staging, validazione, anteprima, pubblicazione atomica e rollback;
- importazione Excel, HTML, immagini, PDF e ZIP;
- immagini fronte/retro e documenti territoriali versionati;
- navigazione con Google Maps, Apple Maps, OpenStreetMap, HERE WeGo e Waze;
- condivisione nativa e link temporanei senza destinatari memorizzati;
- Swagger/OpenAPI locale con CSP restrittiva;
- API REST, CLI `lmt`/`mastro`, audit e backup multi-database;
- scheduler che controlla separatamente tutte le congregazioni attive.
- editor scheda 145 × 95 mm con raggruppamento manuale/automatico degli indirizzi;
- aggiunta, modifica, eliminazione e spostamento di singole righe indirizzo tra territori;
- rinumerazione dei territori con scalatura automatica degli intermedi e identità/storico invariati;
- override strutturali persistenti attraverso successive pubblicazioni/rollback del catalogo;
- Undo/Redo persistente per le modifiche territoriali reversibili, con protezione dai conflitti;
- immagine/screenshot mappa come riferimento sovrapposto alla mappa OSM, con rilevamento automatico della posizione quando sono presenti GPS, coordinate o URL OpenStreetMap nei metadati;
- import diretto della posizione da URL OpenStreetMap e rimozione del riferimento immagine;
- cache server delle tile OSM e policy Referrer compatibile con il provider standard.

## Avvio di sviluppo multi-congregazione

Richiede Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

Per sviluppo SQLite modificare `.env`:

```dotenv
ENVIRONMENT=development
SESSION_HTTPS_ONLY=false
MULTI_TENANT_ENABLED=true
CONTROL_DATABASE_URL=sqlite:///./data/control.db
TENANT_DATABASE_BACKEND=sqlite
DATABASE_URL=sqlite:///./data/legacy-unused.db
```

Quindi:

```bash
lmt init-control-db
lmt create-general-admin --username root
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Accedere come `root`, aprire **Congregazioni** e crearne una. La password temporanea dell’amministratore locale viene mostrata una sola volta.

## Avvio pilot Docker

```bash
cp .env.example .env
# impostare almeno SECRET_KEY, TENANT_CREDENTIAL_KEY, POSTGRES_PASSWORD, hostname/IP e percorsi
./scripts/verify.sh
docker compose --env-file .env -f deploy/compose.yaml config
docker compose --env-file .env -f deploy/compose.yaml up -d --build
docker compose --env-file .env -f deploy/compose.yaml exec app \
  lmt create-general-admin --username root
```

Poi accedere al sito come amministratore generale e creare la prima congregazione.

## Adozione della precedente installazione

Per trasformare il database v0.10 esistente nella prima congregazione:

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app \
  lmt congregation adopt-existing \
  --name "Congregazione 1" \
  --slug congregazione-1 \
  --database-url 'postgresql+psycopg://...' \
  --source-data-root /percorso/dati/precedenti \
  --general-admin root
```

La procedura aggiorna prima lo schema, indicizza gli utenti nel database centrale, copia i file nel namespace della congregazione e riscrive i percorsi interni appartenenti alla vecchia directory. Eseguire prima un backup completo.

## Comandi principali

```bash
lmt congregation list
lmt congregation health congregazione-1
lmt congregation migrate-all --general-admin root
lmt congregation notifications-all
lmt --congregation congregazione-1 doctor
lmt --congregation congregazione-1 user list
```

## Backup

```bash
./scripts/backup.sh
CONFIRM_RESTORE=RESTORE ./scripts/restore.sh /srv/lmt/backups/<timestamp>
```

Il backup comprende database centrale, ogni database congregazione, ruoli PostgreSQL tenant, filesystem privato, dati Caddy e manifest SHA-256.

## Documentazione

Iniziare da [`docs/00_START_HERE.md`](docs/00_START_HERE.md), quindi leggere:

- [`docs/MULTI_CONGREGATION.md`](docs/MULTI_CONGREGATION.md)
- [`docs/PILOT_DEPLOYMENT.md`](docs/PILOT_DEPLOYMENT.md)
- [`docs/BACKUP_RESTORE.md`](docs/BACKUP_RESTORE.md)
- [`docs/CLI.md`](docs/CLI.md)
- [`docs/CATALOG_IMPORTS.md`](docs/CATALOG_IMPORTS.md)
- [`docs/API.md`](docs/API.md)

## Dati privati

Non committare `.env`, password, token, database, backup, censimenti, coordinate, workbook, mappe, immagini, cache o log operativi.

## Licenza e visibilità

Non è stata scelta una licenza di distribuzione. La visibilità consigliata resta privata.


## Sicurezza v0.16.0a3

Leggere `LEGGIMI_SICUREZZA_v0.16.0a3.md` e `SECURITY_GDPR_RUNBOOK.md`. Per installazioni `pilot/production`, le configurazioni insicure bloccano l’avvio; non costituisce certificazione GDPR.
