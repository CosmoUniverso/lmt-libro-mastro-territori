# API REST v1

Base: `/api/v1`.

Documentazione generata localmente:

- `/api/docs`;
- `/api/redoc`;
- `/api/openapi.json`.

## Autenticazione

Bearer token locale:

```http
Authorization: Bearer mt_...
```

Creazione:

```bash
python -m app.cli create-token admin --name integrazione
```

## Endpoint

### Servizio

- `GET /health`
- `GET /version`

### Territori e documenti

- `GET /territories`
- `GET /territories/{id}` — admin/Reparto Territori
- `POST /territories`
- `GET /territories/{id}/map` — admin/Reparto Territori

### Persone

- `GET /people`
- `POST /people`

### Libro mastro

- `POST /assignments`
- `POST /assignments/{id}/return`

### Percorrenza

- `GET /circulation`
- `GET /circulation/export.csv`

### Generatore di Territori

- `GET /generator/status` — admin/Reparto Territori
- `GET /generator/runs` — admin/Reparto Territori
- `POST /generator/sync` — admin/Reparto Territori
- `GET /generator/map` — admin/Reparto Territori

## Errori Generatore

```json
{
  "detail": {
    "code": "GENERATOR_RESET_BLOCKED_BY_HISTORY",
    "message": "Il reset iniziale è consentito solo prima della prima uscita."
  }
}
```

Codici iniziali:

- `GENERATOR_CONFIGURATION_INVALID`;
- `GENERATOR_INTEGRATION_ERROR`;
- `GENERATOR_RESET_BLOCKED_BY_HISTORY`;
- `GENERATOR_INCREMENTAL_RECONCILIATION_REQUIRED`.

## Compatibilità

Una modifica incompatibile userà `/api/v2`. Gli endpoint v1 non devono cambiare significato silenziosamente.
