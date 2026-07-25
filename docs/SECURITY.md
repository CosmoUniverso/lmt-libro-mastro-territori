# Sicurezza

## Controlli presenti

- password Argon2;
- token API salvati soltanto come hash;
- PostgreSQL non pubblicato ai client;
- sessioni firmate, scadenza e cookie HTTPS;
- rotazione della sessione al login;
- token CSRF su tutti i form mutativi;
- limitazione locale dei tentativi di login;
- security headers e Content Security Policy local-only;
- permessi verificati lato server;
- protezione dell'ultimo amministratore attivo;
- file serviti tramite endpoint autenticati e confinati in `DATA_ROOT`;
- mappe senza dipendenze Internet;
- dati reali esclusi da Git;
- accesso remoto previsto tramite VPN;
- audit delle operazioni principali;
- reset del catalogo bloccato dopo la prima assegnazione;
- container applicativo non-root;
- fail-closed per configurazioni pilot con segreto debole o SQLite.

## Dati da non pubblicare

- censimento, indirizzi e coordinate;
- configurazioni locali;
- cache di geocodifica;
- grafo e distanze pedonali;
- workbook e mappe reali;
- `.env`, password, token e segreti;
- database, backup e log operativi;
- chiavi private della CA Caddy.

## Limiti noti del pilot

- rate limit login in memoria e non condiviso tra più processi;
- nessuna UI di revoca token API;
- nessuna cifratura applicativa dei singoli campi;
- cifratura backup affidata ancora alla procedura operativa/supporto;
- nessuna scansione automatica malware dei documenti;
- nessun test di penetrazione;
- nessun test concorrenziale PostgreSQL eseguito nell'ambiente corrente;
- nessuna SBOM generata nella release corrente;
- installazione CA da verificare su tutti i dispositivi reali.

## Vincolo di rete

- usare HTTPS;
- pubblicare soltanto porte 80/443 sulle interfacce LAN/VPN necessarie;
- lasciare la porta 8000 su `127.0.0.1`;
- non esporre PostgreSQL;
- nessun port forwarding WAN;
- applicare firewall Windows su profilo Private.
