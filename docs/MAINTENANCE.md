# Manutenzione pluriennale

## Obblighi per ogni release

- changelog;
- migrazione dati;
- test;
- backup pre-aggiornamento;
- procedura rollback;
- OpenAPI aggiornata;
- dipendenze bloccate;
- checksum del pacchetto;
- aggiornamento documentazione.

## Regole

- nessuna regola di dominio soltanto nella UI;
- nessuna modifica manuale diretta al database in produzione;
- ogni correzione passa da servizio, API o CLI audidata;
- nessuna dipendenza cloud introdotta implicitamente;
- test di migrazione tra versioni;
- conservare il pacchetto installabile di ogni release usata.

## Passaggio di consegne

Conservare offline:

- mappa dell'architettura;
- credenziali in cassaforte separata;
- inventario hardware;
- procedura backup/restore;
- versione installata;
- ultimi report test;
- problemi noti;
- contatti responsabili.
