# Roadmap verso 1.0

## 0.4 — completato come baseline

- integrazione Generatore V13;
- fingerprint e run;
- import workbook;
- indirizzi persistenti;
- mappe mesh private;
- tabelle per territorio;
- API, UI e CLI;
- reset fail-closed dopo l'inizio operativo;
- task pianificabile Windows/WSL2;
- migrazione e test.

## 0.5 — dominio amministrativo

- campagne e tag completi;
- disattivazione persone;
- gestione utenti e ruoli dalla UI;
- notifiche UI complete;
- filtri e ordinamenti;
- territori disponibili ordinati dall'ultimo rientro.

## 0.6 — documenti e condivisione

- anteprima fronte/retro;
- PDF combinato;
- export XLSX/PDF;
- import CSV/XLSX con dry-run;
- link locali revocabili;
- audit amministrativo completo.

## 0.7 — riconciliazione incrementale

- staging del nuovo censimento;
- differenze indirizzi e territori;
- chiavi stabili e alias;
- mapping vecchio/nuovo;
- approvazione admin;
- versioni documentali;
- rollback;
- nessuna modifica dello storico.

## 0.8 — deployment

- PostgreSQL reale;
- backup/restore automatici;
- installer WSL2;
- servizio all'avvio;
- HTTPS LAN/VPN;
- gestione sicura dei segreti;
- bundle dipendenze offline.

## 0.9 — hardening

- CSRF;
- rate limit login;
- test concorrenza PostgreSQL;
- test end-to-end su Windows, Linux, macOS, Android e iOS;
- accessibilità;
- performance;
- SBOM e revisione dipendenze.

## 1.0

- prova di ripristino sull'hardware reale;
- manuale amministratore;
- manuale manutentore;
- formazione dei due gestori;
- release firmata e riproducibile;
- gate production-ready.
