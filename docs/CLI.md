# CLI

## Base

```bash
python -m app.cli --help
python -m app.cli init-db
python -m app.cli create-admin --username admin
python -m app.cli create-token admin
python -m app.cli doctor
```

## Territori e persone

```bash
python -m app.cli territory add --number 1
python -m app.cli territory list
python -m app.cli person add --name "Mario Rossi"
python -m app.cli person list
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

## Generatore

```bash
python -m app.cli generator status
python -m app.cli generator status --fingerprint
python -m app.cli generator sync --if-changed
python -m app.cli generator sync --always --force
python -m app.cli generator import-output ./Territori_generati.xlsx
python -m app.cli generator runs --limit 20
```

`sync --if-changed` è idempotente rispetto al fingerprint. La modalità attuale è `bootstrap_reset` e viene bloccata non appena esiste uno storico di assegnazioni.
