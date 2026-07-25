# Roadmap verso 1.0

## 0.5 — completato

- gestione utenti e ruoli UI/API/CLI;
- campagne e tag assegnazione;
- disattivazione persone;
- notifiche UI e scheduler;
- disponibilità ordinata dall'ultimo rientro;
- CSRF, rate limit login e security headers;
- timezone locale esplicita;
- Caddy HTTPS locale;
- backup/restore scriptati;
- container non-root e healthcheck.

## 0.6 — completato come pilot candidate

- tag zona obbligatorio per ogni territorio;
- gestione amministrativa delle zone;
- import automatico della zona dominante dal Generatore;
- storico completo e illimitato delle assegnazioni;
- vista compatta ultimi tre movimenti con espansione completa;
- API e CLI delle zone e dello storico;
- separazione tra visibilità dello storico e riservatezza di mappe/indirizzi.

## 0.7 — documenti e condivisione

- anteprima fronte/retro definitiva;
- PDF combinato;
- export XLSX/PDF;
- import CSV/XLSX con dry-run;
- link locali revocabili;
- audit amministrativo completo;
- revoca token API da UI/CLI.

## 0.8 — riconciliazione incrementale

- staging del nuovo censimento;
- differenze indirizzi e territori;
- chiavi stabili e alias;
- mapping vecchio/nuovo;
- conservazione tag zona e storico;
- approvazione admin;
- versioni documentali;
- rollback;
- nessuna modifica dello storico.

## 0.9 — verifica e hardening

- prova PostgreSQL reale e concorrenza;
- prova backup/restore sull'hardware reale;
- avvio automatico Windows/WSL2;
- prova HTTPS LAN/VPN;
- test Windows, Linux, macOS, Android e iOS;
- rate limiter persistente/condiviso;
- SBOM, licenze e revisione dipendenze;
- cifratura backup automatizzata;
- osservabilità locale e retention log.

## 1.0

- riconciliazione incrementale validata;
- prova di ripristino superata;
- manuale amministratore;
- manuale manutentore;
- formazione dei due gestori;
- release firmata e riproducibile;
- gate production-ready.
