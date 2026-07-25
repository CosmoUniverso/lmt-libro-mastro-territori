# Congelamento baseline v0.6.0 pilot candidate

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
9. Ogni territorio possiede esattamente un tag zona operativo.
10. Solo gli amministratori possono creare, rinominare, archiviare o assegnare tag zona.
11. Una copia non può essere assegnata due volte contemporaneamente.
12. Una assegnazione che comprende entrambe le copie conta una sola volta nella percorrenza.
13. La percorrenza misura quante volte il territorio è stato predicato e completamente rientrato.
14. Lo storico conserva tutte le assegnazioni senza limite applicativo.
15. La vista compatta mostra gli ultimi tre movimenti e permette di espandere tutti i precedenti.
16. Finestre standard: ultimi 6 mesi e ultimi 12 mesi di calendario.
17. UI, API e CLI usano gli stessi servizi applicativi.
18. Database, file persistenti e dati privati sono separati dal codice.
19. Il Generatore è integrato tramite contratto di importazione versionato.
20. La mappa privata è HTML autonoma, senza tile o richieste Internet.
21. Mappe, coordinate, tabelle e sezione Generatore sono limitate ad admin e Reparto Territori.
22. Lo storico del territorio è consultabile da tutti gli utenti autenticati.
23. `bootstrap_reset` è ammesso solo prima della prima assegnazione.
24. Dopo l'avvio operativo, modifiche territoriali richiedono riconciliazione incrementale.
25. Il repository contiene soltanto codice, documentazione e dati sintetici.

## Stato verificato

- 39 test automatici superati;
- compilazione Python superata;
- migrazione Alembic applicata, reversibile e allineata ai modelli;
- tag zona obbligatorio e gestione amministrativa coperti dai test;
- storico completo, vista ultimi tre ed espansione coperti dai test;
- visibilità dello storico e riservatezza della mappa coperte dai test;
- login, CSRF, ruoli, utenti, campagne, tag assegnazione e notifiche presenti;
- anti-doppione e regola percorrenza coperti dai test;
- integrazione Generatore, derivazione zona e mappe autonome coperte da test;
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
