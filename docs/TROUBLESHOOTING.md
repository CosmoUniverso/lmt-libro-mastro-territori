# Troubleshooting

## L'app non parte in pilot

```bash
docker compose --env-file .env -f deploy/compose.yaml logs --tail=200 app db
```

Controllare:

- `SECRET_KEY` lungo e casuale;
- `POSTGRES_PASSWORD` valorizzato;
- `ENVIRONMENT=pilot`;
- PostgreSQL healthy;
- percorsi dati scrivibili;
- migrazioni Alembic.

## Login torna sempre alla pagina iniziale

Con `SESSION_HTTPS_ONLY=true` il browser deve usare HTTPS. Non usare `http://server:8000` dai client. Accedere tramite l'indirizzo Caddy configurato in `LMT_SITE_ADDRESSES`.

## Errore certificato

- esportare `root.crt` dal container Caddy;
- installarlo sul dispositivo;
- verificare che hostname/IP visitato sia tra gli indirizzi configurati;
- non cancellare il volume `caddy_data` senza pianificare la rotazione.

## Troppi tentativi di login

Dopo cinque fallimenti la coppia client/username viene bloccata per 15 minuti. Il contatore è in memoria e si azzera al riavvio dell'app.

## `GENERATOR_CONFIGURATION_INVALID`

Controllare:

- `GENERATOR_ENABLED=true`;
- percorsi visibili dal container;
- mount `/private/generator`;
- nomi e permessi dei file;
- `generator status --fingerprint`.

## `GENERATOR_RESET_BLOCKED_BY_HISTORY`

Esiste almeno una assegnazione nello storico. Non cancellare manualmente dati o assegnazioni. La modifica successiva richiede il riconciliatore incrementale.

## Il run è `failed`

Controllare:

- `generation_runs.error_message`;
- log del processo generatore;
- schema del workbook;
- coordinate mancanti o sospette;
- cache e grafo coerenti.

Il catalogo precedente deve restare operativo se il run non completa il commit finale.

## Mappa non disponibile

Verificare:

- ultimo run `completed`;
- `global_map_path` esistente sotto `DATA_ROOT`;
- volume dati montato;
- permessi filesystem;
- ruolo admin/Reparto Territori.

## Alembic segnala differenze

```bash
python -m alembic current
python -m alembic heads
python -m alembic check
```

Non usare `Base.metadata.create_all()` come sostituto delle migrazioni nel pilot.

## Backup fallisce

- stack attivo;
- container `db` e `app` healthy;
- `LMT_BACKUP_PATH` scrivibile;
- `LMT_DATA_PATH` esistente;
- spazio disco sufficiente.
