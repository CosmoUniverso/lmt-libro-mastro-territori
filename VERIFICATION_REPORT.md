# Verification report — LMT 0.4.0

Data verifica: 2026-07-25

## Codice e test automatici

Comando:

```bash
python -m pytest -q
```

Risultato verificato:

- 19 test superati;
- 0 test falliti;
- compilazione Python superata per `app`, `alembic` e `tests`.

Copertura funzionale dei test:

- fisico+digitale conteggiati come un'unica assegnazione;
- blocco doppia uscita;
- rientro e percorrenza;
- notifiche;
- API e login;
- PWA locale;
- generazione mappe standalone;
- import workbook;
- creazione copie e documenti;
- blocco reset dopo la prima assegnazione;
- restrizione mappe e indirizzi ad admin/Reparto Territori.

## Migrazioni

Verificato su database SQLite vuoto:

- upgrade `base -> de09008b2848 -> 84d2986f6f51` completato;
- revisione corrente `84d2986f6f51 (head)`;
- `python -m alembic check`: nessuna operazione mancante.

## Esecuzione reale del Generatore incorporato

Motore verificato: `13.0.1-alpha`.

Il servizio LMT ha avviato realmente il motore incorporato usando il dataset, la configurazione, il grafo e le cache private V13 disponibili nell'ambiente di verifica.

Risultato riprodotto:

- 191 territori importati;
- 1.297 indirizzi importati;
- 28.705 famiglie;
- 382 copie create;
- 191 versioni documentali;
- 191 mappe territoriali HTML;
- 191 tabelle territoriali XLSX;
- 1 mappa generale HTML;
- workbook e log prodotti;
- versione motore rilevata correttamente;
- nessun URL HTTP/HTTPS nella mappa generata;
- nessun uso di `innerHTML` nella mappa generata;
- seconda sincronizzazione con fonti invariate registrata come `skipped`;
- durata end-to-end osservata: 23,87 s;
- memoria massima osservata dal processo di comando: 294.436 KiB.

I risultati V15 dichiarati nei materiali precedenti non sono attribuiti a questa verifica: il motore eseguibile incorporato e riprodotto qui è V13 e genera 191 territori.

## Vincoli verificati nel pacchetto

- dati reali non inclusi nel repository;
- `.env` escluso;
- cache, grafi, distanze, database e output reali esclusi;
- mappe servite solo tramite endpoint autenticati;
- UI Generatore nascosta e vietata ai viewer;
- service worker limitato agli asset statici.

## Non verificato in questo ambiente

Dati insufficienti per verificare:

- PostgreSQL 17 reale;
- Docker Compose;
- installazione su Windows/WSL2 destinatario;
- Windows Task Scheduler;
- HTTPS e VPN finali;
- accesso da dispositivi Windows, Linux, macOS, Android e iOS reali;
- concorrenza multiutente su PostgreSQL;
- backup/ripristino su HDD o partizione reale;
- riconciliazione incrementale, non ancora implementata;
- hardening production-ready.

## Classificazione

`DEVELOPMENT_BASELINE` — eseguibile e riprodotta, non production-ready.
