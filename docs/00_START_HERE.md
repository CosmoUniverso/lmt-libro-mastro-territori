# 00 — Start here

## Obiettivo

LMT registra il ciclo completo di utilizzo dei territori e conserva dati, documenti e statistiche su un server locale Windows/WSL2 accessibile via LAN o VPN.

## Decisioni fondamentali

1. client web responsive/PWA multipiattaforma;
2. PostgreSQL locale in pilot e produzione;
3. Caddy fornisce HTTPS con CA privata;
4. API e CLI chiamano gli stessi servizi applicativi;
5. una assegnazione completata vale un rientro anche quando include entrambe le copie;
6. mappe, coordinate e tabelle sono private;
7. nessuna dipendenza cloud nel funzionamento ordinario;
8. Generatore collegato tramite contratto versionato;
9. reset del catalogo consentito solo prima dell'inizio operativo;
10. cambiamenti successivi gestiti tramite riconciliazione incrementale fail-closed.

## Ordine di lettura

1. `DOMAIN.md`
2. `ARCHITECTURE.md`
3. `PILOT_DEPLOYMENT.md`
4. `HTTPS_LOCAL.md`
5. `USER_MANAGEMENT.md`
6. `API.md`
7. `CLI.md`
8. `generator/INTEGRATION.md`
9. `generator/MAP_PRIVACY.md`
10. `generator/AUTOMATIC_SYNC.md`
11. `BACKUP_RESTORE.md`
12. `SECURITY.md`
13. `OFFLINE_OPERATION.md`
14. `MAINTENANCE.md`
15. `ROADMAP.md`
