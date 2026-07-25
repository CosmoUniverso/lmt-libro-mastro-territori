# Contribuire a LMT

## Principi

- non committare dati territoriali reali;
- non introdurre dipendenze cloud nel runtime;
- mantenere compatibilità API o incrementare la versione;
- aggiungere migrazioni per ogni modifica persistente;
- aggiungere test per ogni regola di dominio;
- aggiornare documentazione, changelog e ADR quando necessario.

## Verifica locale

```bash
python -m pip install -r requirements.txt
PYTHONPATH=. pytest -q
python -m alembic upgrade head
python -m alembic check
```

## Dati riservati

Non inserire nel repository:

- censimenti;
- indirizzi o coordinate reali;
- cache di geocodifica;
- grafi pedonali;
- workbook generati reali;
- mappe reali;
- database;
- backup;
- `.env`;
- password, token o chiavi.
