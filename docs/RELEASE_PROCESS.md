# Processo di release

## Preparazione

1. aggiornare versione applicazione, manifest PWA e changelog;
2. aggiornare migrazioni;
3. aggiornare documentazione API/CLI;
4. eseguire test unitari e integrazione;
5. eseguire prova su PostgreSQL;
6. verificare backup e rollback;
7. eseguire scansione dati sensibili;
8. generare manifest e checksum.

## Gate

La release è bloccata se:

- un test fallisce;
- Alembic rileva differenze non migrate;
- dati reali sono presenti nel repository;
- un endpoint documentale non applica i permessi;
- una mappa effettua richieste esterne;
- un aggiornamento può cancellare storico;
- backup o ripristino non sono verificati per una release production candidate.

## Artefatti

- ZIP sorgente;
- Git bundle;
- SHA-256;
- manifest file;
- verification report;
- project freeze;
- eventuale bundle offline;
- tag Git firmato quando disponibile.

## Manifest

Dopo test e scansione dati:

```bash
python scripts/generate_release_manifest.py --tests-passed 32
```

Il manifest esclude sé stesso per evitare ricorsione degli hash. Va rigenerato dopo ogni modifica ai file della release.
