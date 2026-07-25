# Congelamento baseline v0.4.0

Data baseline: 2026-07-25

## Decisioni congelate

1. Client principale: web app responsive/PWA.
2. Server: Windows + WSL2, con container locali ammessi.
3. Produzione: PostgreSQL locale.
4. Sviluppo e test: SQLite ammesso.
5. Nessun servizio cloud necessario al funzionamento runtime.
6. Accesso remoto esclusivamente tramite VPN privata.
7. Ogni territorio possiede due copie assegnabili: fisica e digitale.
8. Una copia non può essere assegnata due volte contemporaneamente.
9. Una assegnazione che comprende entrambe le copie conta una sola volta nella percorrenza.
10. La percorrenza misura quante volte il territorio è stato predicato e completamente rientrato.
11. Finestre standard: ultimi 6 mesi e ultimi 12 mesi di calendario.
12. UI, API e CLI usano gli stessi servizi applicativi.
13. Database e file persistenti sono separati dal codice e dall'interfaccia.
14. Il Generatore di Territori è un sistema esterno integrato tramite contratto di importazione versionato.
15. La mappa privata è HTML autonoma, senza tile o richieste Internet, con pallini per indirizzo e mesh per territorio.
16. Mappe, tabelle e sezione Generatore sono visibili solo ad admin e Reparto Territori.
17. `bootstrap_reset` è ammesso solo prima della prima assegnazione.
18. Dopo l'avvio operativo, ogni modifica territoriale richiede riconciliazione incrementale e non può cancellare lo storico.
19. Il repository Git contiene solo codice, documentazione e dati sintetici; censimenti, coordinate, cache, grafi, output e backup reali restano locali.

## Stato verificato

- 19 test automatici superati;
- progetto avviabile in ambiente di sviluppo;
- schema e migrazioni presenti;
- API e CLI iniziali presenti;
- import del workbook del Generatore verificato;
- run V13 reale completato con 28.705 famiglie e 1.297 indirizzi/unità;
- mappa HTML autonoma e tabelle per territorio generate;
- documentazione operativa e manutentiva presente;
- codice non ancora dichiarato production-ready.

## Confine della baseline

La baseline v0.4.0 termina con il reset iniziale controllato. La modifica automatica dei territori dopo l'inizio dello storico è intenzionalmente bloccata fino alla realizzazione del riconciliatore incrementale.

## Gaps prima della 1.0

Vedere `docs/ROADMAP.md` e `VERIFICATION_REPORT.md`.
