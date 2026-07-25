# CLI

Nel container sostituire `python -m app.cli` con:

```bash
docker compose --env-file .env -f deploy/compose.yaml exec app python -m app.cli
```

## Base

```bash
python -m app.cli --help
python -m app.cli create-admin --username admin
python -m app.cli create-token admin --name integrazione
python -m app.cli version
python -m app.cli doctor
```

## Utenti e permessi

```bash
python -m app.cli user list
python -m app.cli user add reparto --role territory_department --role operator
python -m app.cli user set-roles reparto --role territory_department --role operator
python -m app.cli user set-active reparto --active false
python -m app.cli user reset-password reparto
```

## Territori e persone

```bash
python -m app.cli territory add --number 1
python -m app.cli territory list
python -m app.cli territory availability --format table
python -m app.cli person add --name "Mario Rossi"
python -m app.cli person list
```

## Tag zona dei territori

```bash
python -m app.cli zone list
python -m app.cli zone list --all
python -m app.cli zone add "Zona Barona"
python -m app.cli zone rename UUID "Zona Barona Sud"
python -m app.cli zone set-active UUID --inactive
python -m app.cli zone assign 57 UUID
```

## Uscite e rientri

```bash
python -m app.cli assignment checkout --territory 1 --person UUID --copy both
python -m app.cli assignment return UUID
```

## Percorrenza

```bash
python -m app.cli circulation report --format table
python -m app.cli circulation report --format json --output report.json
python -m app.cli circulation report --format csv --output report.csv
```

## Campagne e tag

```bash
python -m app.cli campaign add "Campagna speciale" --description "Descrizione"
python -m app.cli campaign list
python -m app.cli campaign set-active UUID --active false
python -m app.cli tag add "Lingua straniera"
python -m app.cli tag list
```

## Notifiche

```bash
python -m app.cli notifications check-overdue
python -m app.cli notifications list --username reparto
```

## Generatore

```bash
python -m app.cli generator status --fingerprint
python -m app.cli generator sync --if-changed
python -m app.cli generator sync --always --force
python -m app.cli generator import-output ./Territori_generati.xlsx
python -m app.cli generator runs --limit 20
```

`sync --if-changed` è idempotente rispetto al fingerprint. `bootstrap_reset` viene bloccato non appena esiste uno storico di assegnazioni.
