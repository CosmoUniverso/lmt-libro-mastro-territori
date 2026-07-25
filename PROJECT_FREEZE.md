# Project freeze — LMT 0.4.0

Data: 2026-07-25

## Classificazione

`DEVELOPMENT_BASELINE` — non production-ready.

## Funzioni congelate

- modello utenti/ruoli/persone;
- territori e copie;
- uscite/rientri;
- percorrenza 6/12 mesi con conteggio per assegnazione;
- notifiche oltre soglia;
- API/CLI/PWA;
- Generatore V13 incorporato;
- run, fingerprint e import;
- mappe mesh autonome;
- tabelle XLSX;
- autorizzazione mappe admin/Reparto Territori;
- blocco del reset dopo la prima assegnazione;
- migrazioni fino a `84d2986f6f51`;
- deployment WSL2/Docker Compose.

## Limite intenzionale

La modalità `incremental` non è implementata. Dopo l'inizio operativo, modifiche al censimento vengono rifiutate in modalità bootstrap. Non aggirare il blocco cancellando assegnazioni o modificando il database.

## Dati esclusi

Nessun censimento, indirizzo reale, coordinata, cache, grafo, matrice distanze o output reale è incluso nella release/repository.

## Prossimo gate

Implementare staging e riconciliazione incrementale prima di attivare aggiornamenti automatici su un archivio già operativo.
