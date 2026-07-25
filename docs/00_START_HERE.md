# 00 — Start here

## Obiettivo

LMT registra il ciclo completo di utilizzo dei territori e conserva dati, documenti e statistiche sul server locale.

## Decisioni fondamentali

1. client web responsive/PWA multipiattaforma;
2. PostgreSQL in produzione;
3. API e CLI basate sugli stessi servizi applicativi;
4. una assegnazione completata vale un rientro anche quando include entrambe le copie;
5. mappe e tabelle territoriali private;
6. nessuna dipendenza cloud nel funzionamento ordinario;
7. Generatore collegato tramite output versionato, non tramite accesso diretto alle tabelle LMT;
8. reset del catalogo consentito solo prima dell'inizio operativo;
9. cambiamenti successivi gestiti in futuro tramite riconciliazione incrementale fail-closed.

## Ordine di lettura

1. `DOMAIN.md`
2. `ARCHITECTURE.md`
3. `generator/INTEGRATION.md`
4. `generator/MAP_PRIVACY.md`
5. `API.md`
6. `CLI.md`
7. `OPERATIONS_WSL2.md`
8. `generator/AUTOMATIC_SYNC.md`
9. `BACKUP_RESTORE.md`
10. `SECURITY.md`
11. `OFFLINE_OPERATION.md`
12. `MAINTENANCE.md`
13. `ROADMAP.md`
