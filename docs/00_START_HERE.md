# 00 — Start here

## Obiettivo

LMT registra il ciclo completo di utilizzo dei territori e conserva dati, documenti e statistiche su un server locale Windows/WSL2 accessibile via LAN o VPN.

## Decisioni fondamentali

1. client web responsive/PWA multipiattaforma;
2. PostgreSQL locale in pilot e produzione;
3. Caddy fornisce HTTPS con CA privata;
4. API e CLI chiamano gli stessi servizi applicativi;
5. una assegnazione completata vale un rientro anche quando include entrambe le copie;
6. ogni territorio possiede un tag zona amministrativo obbligatorio;
7. lo storico conserva tutte le assegnazioni e ne mostra tre in modalità compatta;
8. mappe, coordinate e tabelle sono private;
9. nessuna dipendenza cloud nel funzionamento ordinario;
10. Generatore collegato tramite contratto versionato;
11. reset del catalogo consentito solo prima dell'inizio operativo;
12. cambiamenti successivi gestiti tramite riconciliazione incrementale fail-closed.

## Ordine di lettura

1. `DOMAIN.md`
2. `ARCHITECTURE.md`
3. `PILOT_DEPLOYMENT.md`
4. `HTTPS_LOCAL.md`
5. `USER_MANAGEMENT.md`
6. `TERRITORY_ZONES_AND_HISTORY.md`
7. `API.md`
8. `CLI.md`
9. `generator/INTEGRATION.md`
10. `generator/MAP_PRIVACY.md`
11. `generator/AUTOMATIC_SYNC.md`
12. `BACKUP_RESTORE.md`
13. `SECURITY.md`
14. `OFFLINE_OPERATION.md`
15. `MAINTENANCE.md`
16. `ROADMAP.md`
