# Contribuire e mantenere LMT

## Flusso obbligatorio

1. creare un branch;
2. descrivere il problema e il comportamento atteso;
3. aggiungere o aggiornare test;
4. aggiornare migrazioni, API e documentazione quando necessario;
5. eseguire `python -m pytest -q`;
6. eseguire `python -m alembic check` su un database migrato;
7. verificare che nessun dato reale sia incluso;
8. aprire una pull request;
9. far revisionare da un secondo gestore per modifiche a schema, permessi o generatore.

## Commit

Usare messaggi espliciti, ad esempio:

- `feat(generator): add staged reconciliation preview`
- `fix(assignments): reject duplicate digital checkout`
- `docs(operations): document restore drill`

## Regole non negoziabili

- nessuna modifica diretta del database di produzione;
- nessuna regola di dominio soltanto nella UI;
- nessun dato reale nel repository;
- nessuna dipendenza cloud implicita;
- nessuna migrazione distruttiva senza backup, test e procedura rollback;
- nessun cambio di significato della percorrenza senza ADR e nuova versione API.
