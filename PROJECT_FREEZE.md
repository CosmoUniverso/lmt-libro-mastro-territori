# Congelamento baseline v0.5.0 pilot candidate

Data baseline: 2026-07-25

## Decisioni congelate

1. Client principale: web app responsive/PWA.
2. Server: Windows + WSL2 + container locali.
3. Pilot e produzione: PostgreSQL locale.
4. Sviluppo e test: SQLite ammesso.
5. HTTPS: Caddy con CA interna distribuita ai dispositivi autorizzati.
6. Nessun servizio cloud necessario al runtime.
7. Accesso remoto esclusivamente tramite VPN privata.
8. Ogni territorio possiede una copia fisica e una digitale.
9. Una copia non può essere assegnata due volte contemporaneamente.
10. Una assegnazione che comprende entrambe le copie conta una sola volta nella percorrenza.
11. La percorrenza misura quante volte il territorio è stato predicato e completamente rientrato.
12. Finestre standard: ultimi 6 mesi e ultimi 12 mesi di calendario.
13. UI, API e CLI usano gli stessi servizi applicativi.
14. Database, file persistenti e dati privati sono separati dal codice.
15. Il Generatore è integrato tramite contratto di importazione versionato.
16. La mappa privata è HTML autonoma, senza tile o richieste Internet.
17. Mappe, tabelle e sezione Generatore sono limitate ad admin e Reparto Territori.
18. `bootstrap_reset` è ammesso solo prima della prima assegnazione.
19. Dopo l'avvio operativo, modifiche territoriali richiedono riconciliazione incrementale.
20. Il repository contiene soltanto codice, documentazione e dati sintetici.

## Stato verificato

- 32 test automatici superati;
- compilazione Python superata;
- packaging editable superato;
- migrazione Alembic applicata e allineata ai modelli;
- login, CSRF, ruoli, utenti, campagne, tag e notifiche presenti;
- anti-doppione e regola percorrenza coperti dai test;
- integrazione Generatore e mappe autonome coperte da test;
- configurazione Docker/Caddy presente;
- script backup/ripristino presenti;
- dati sensibili esclusi dal repository.

## Verifiche ancora obbligatorie sul server reale

- build e avvio Docker Compose;
- PostgreSQL 17 e test concorrenza;
- HTTPS e fiducia CA su dispositivi reali;
- accesso LAN e VPN;
- Generatore con file privati definitivi;
- backup e ripristino su hardware separato;
- riavvio Windows/WSL2 e ripartenza servizi;
- test browser Windows, Linux, macOS, Android e iOS.

## Confine della baseline

La baseline permette un pilot controllato solo dopo i gate infrastrutturali. Non è ancora una release production-ready e non implementa la riconciliazione incrementale post-avvio.
