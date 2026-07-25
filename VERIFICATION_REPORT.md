# Rapporto di verifica — LMT v0.4.0 development baseline

Data: 2026-07-25

## Stato

**DEVELOPMENT_BASELINE — non production-ready**

## Regola di percorrenza verificata

Una assegnazione completata vale un solo rientro del territorio:

- fisico: 1;
- digitale: 1;
- fisico e digitale nella stessa assegnazione: 1.

Il conteggio usa la chiusura dell'assegnazione; il numero di copie non moltiplica la percorrenza.

## Verifiche automatiche eseguite

Comando:

```bash
PYTHONPATH=. pytest -q
```

Risultato riprodotto il 2026-07-25:

```text
19 passed in 4.04s
```

Copertura funzionale verificata:

- fisico e digitale nella stessa assegnazione conteggiati come un rientro;
- blocco della doppia assegnazione della stessa copia;
- assegnazione separata di fisico e digitale;
- finestre di percorrenza a 6 e 12 mesi;
- totali percorrenza;
- export CSV e JSON;
- rientro dopo riapertura della sessione database;
- notifiche oltre soglia deduplicate;
- API pubblica health;
- API protetta con token;
- login web e dashboard;
- manifest PWA locale;
- autorizzazione della sezione Generatore;
- import del workbook del Generatore;
- blocco del reset dopo la prima assegnazione;
- generazione mappa HTML autonoma senza richieste esterne.

## Verifica sul dataset reale disponibile

È stata riprodotta l'integrazione con il Generatore di Territori V13 sui file locali forniti.

Run end-to-end verificato:

- versione generatore rilevata: `13.0.1-alpha`;
- modalità: `bootstrap_reset`;
- stato: `completed`;
- territori importati: **191**;
- indirizzi/unità importati: **1.297**;
- famiglie: **28.705**;
- workbook, input e mappa registrati con SHA-256;
- mappa globale HTML autonoma generata;
- tabelle e mappe per territorio generate nello storage locale.

Nota: il workbook V13 disponibile produce 191 territori importabili nel catalogo LMT. Il progetto Generatore menziona anche territori speciali in altri report; il contratto di importazione LMT attuale importa i fogli `Territorio NNN` presenti nel workbook. Qualsiasi differenza deve essere riconciliata esplicitamente prima della produzione.

## Protezioni implementate nell'integrazione

- fingerprint SHA-256 degli input;
- esecuzione saltata quando gli input non cambiano;
- validazione del workbook prima dell'importazione;
- transazione e audit;
- reset iniziale consentito soltanto senza storico di assegnazioni;
- dopo l'avvio operativo, modifica catalogo bloccata finché non sarà implementata la riconciliazione incrementale;
- dati reali esclusi dal repository tramite `.gitignore`.

## Ambiente verificato

- Python 3.13.5;
- FastAPI;
- SQLAlchemy 2;
- Pydantic 2;
- Alembic;
- SQLite del runtime Python per i test;
- Generatore di Territori V13 eseguito localmente sui file forniti.

## Non verificato in questo ambiente

Dati insufficienti per verificare:

- PostgreSQL reale;
- Docker Compose;
- WSL2 sul computer Windows destinatario;
- concorrenza reale multi-processo su PostgreSQL;
- funzionamento su dispositivi Android/iOS e browser desktop reali;
- VPN e firewall della rete finale;
- backup e ripristino su hardware reale;
- HTTPS locale;
- sicurezza di produzione;
- bundle offline completo delle dipendenze e delle immagini container.

## Gap bloccanti per la produzione

- protezione CSRF esplicita;
- rate limiting login;
- gestione completa utenti e ruoli da UI;
- campagne e tag completi;
- caricamento/versionamento documenti da UI;
- esportazioni XLSX/PDF complete;
- link condivisibili locali;
- job pianificato installato e collaudato come servizio;
- test PostgreSQL e concorrenza;
- riconciliazione incrementale del catalogo territoriale;
- installazione, backup e restore provati sul server reale.
