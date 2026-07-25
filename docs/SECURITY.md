# Sicurezza

## Controlli presenti

- password Argon2;
- token API salvati solo come hash;
- database non esposto ai client;
- sessioni firmate;
- permessi lato server;
- mappe, coordinate e tabelle limitate ad admin/Reparto Territori;
- file serviti tramite endpoint autenticati;
- mappe senza dipendenze Internet;
- nessuna telemetria;
- dati reali esclusi da Git;
- accesso remoto previsto tramite VPN;
- audit delle operazioni critiche di base;
- reset del catalogo bloccato dopo la prima assegnazione.

## Dati da non pubblicare

- censimento;
- indirizzi e coordinate;
- configurazioni locali;
- cache di geocodifica;
- grafo e distanze pedonali;
- workbook e mappe reali;
- `.env`;
- password, token e segreti;
- database e backup.

## Gap prima della produzione

- CSRF esplicito per tutti i form;
- rate limit login;
- HTTPS locale;
- rotazione chiavi;
- gestione token da UI;
- cifratura e verifica backup;
- SBOM;
- scansione dipendenze;
- test sicurezza e autorizzazione più estesi;
- test PostgreSQL concorrenziale.
