# Troubleshooting

## `GENERATOR_CONFIGURATION_INVALID`

Controllare:

- `GENERATOR_ENABLED=true`;
- percorsi assoluti visibili dal container;
- mount `/private/generator`;
- nomi dei file;
- permessi di lettura.

## `GENERATOR_RESET_BLOCKED_BY_HISTORY`

Esiste almeno una assegnazione nello storico. Non cancellare manualmente i dati. Attendere o implementare la riconciliazione incrementale.

## Il run è `failed`

Controllare:

- `generation_runs.error_message`;
- `processo_generatore.log.txt`;
- `generatore.log.txt`;
- schema del workbook;
- coordinate mancanti o sospette;
- cache e grafo coerenti.

Il catalogo precedente deve rimanere operativo se l'errore avviene prima del commit finale.

## Mappa non disponibile

Verificare:

- ultimo run `completed`;
- `global_map_path` esistente;
- volume dati montato;
- permessi filesystem;
- ruolo utente admin/Reparto Territori.

## Il task Windows non parte

- verificare nome distribuzione WSL2;
- verificare `/srv/lmt/app`;
- eseguire manualmente il comando indicato nel task;
- verificare che Docker Desktop/engine e la distribuzione siano avviabili dall'account dedicato;
- controllare Cronologia attività in Utilità di pianificazione.

## Alembic segnala differenze

```bash
python -m alembic current
python -m alembic heads
python -m alembic check
```

Non usare `Base.metadata.create_all()` come sostituto delle migrazioni in produzione.
