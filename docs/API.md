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

Il token viene mostrato una sola volta e nel database resta soltanto l'hash.

## Endpoint principali

### Servizio

- `GET /health`
- `GET /version`

### Territori

- `GET /territories`
- `GET /territories/{id}` — dettaglio completo con indirizzi, admin/Reparto Territori
- `GET /territories/{id}/history` — storico completo, ogni utente autenticato
- `POST /territories`
- `PATCH /territories/{id}/zone` — admin
- `GET /territories/{id}/map` — admin/Reparto Territori
- `GET /availability`

### Tag zona

- `GET /territory-zones`
- `POST /territory-zones` — admin
- `PATCH /territory-zones/{id}` — admin

### Persone

- `GET /people`
- `POST /people` — admin
- `PATCH /people/{id}` — admin

### Campagne e tag

- `GET /campaigns`
- `POST /campaigns` — admin
- `PATCH /campaigns/{id}` — admin
- `GET /tags`
- `POST /tags` — admin

### Libro mastro

- `POST /assignments`
- `POST /assignments/{id}/return`

### Percorrenza

- `GET /circulation`
- `GET /circulation/export.csv`

### Notifiche

- `GET /notifications`
- `POST /notifications/{id}/read`

### Utenti

- `GET /users` — admin
- `POST /users` — admin
- `PATCH /users/{id}/roles` — admin
- `PATCH /users/{id}/status` — admin

### Generatore di Territori

- `GET /generator/status` — admin/Reparto Territori
- `GET /generator/runs` — admin/Reparto Territori
- `POST /generator/sync` — admin/Reparto Territori
- `GET /generator/map` — admin/Reparto Territori

## Errori

Gli errori di dominio usano codici HTTP coerenti. Il Generatore restituisce anche un codice applicativo, per esempio:

```json
{
  "detail": {
    "code": "GENERATOR_RESET_BLOCKED_BY_HISTORY",
    "message": "Il reset iniziale è consentito solo prima della prima uscita."
  }
}
```

Una modifica incompatibile userà `/api/v2`; il significato degli endpoint v1 non viene cambiato silenziosamente.
