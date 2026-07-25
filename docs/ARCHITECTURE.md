# Architettura

```text
Browser/PWA       CLI       Programmi locali
     \              |              /
      +-------- Web/API adapters --+
                    |
            Servizi applicativi
       /       /       |        \
assegnazioni  percorrenza  generatore  documenti
       \       \       |        /
                Dominio
             /          \
       PostgreSQL    filesystem locale
```

## Moduli

- `app/models.py`: modello persistente;
- `app/services/assignments.py`: uscita, rientro e anti-doppione;
- `app/services/circulation.py`: percorrenza;
- `app/services/notifications.py`: ritardi;
- `app/services/generator_integration.py`: fingerprint, subprocess, import e run;
- `app/services/generator_maps.py`: mappe HTML autonome;
- `app/services/exports.py`: formati interoperabili;
- `app/api/router.py`: API REST v1;
- `app/web/router.py`: UI server-rendered/PWA;
- `app/cli.py`: terminale;
- `integrations/generatore_territori/engine`: motore territoriale incorporato.

## Dipendenze consentite

- UI/API/CLI chiamano servizi applicativi;
- il servizio Generatore può creare nuove versioni del catalogo;
- la percorrenza legge assegnazioni completate ma non le modifica;
- il Generatore non può cancellare lo storico operativo;
- il browser non accede direttamente a database o filesystem.

## Persistenza

PostgreSQL conserva relazioni, ruoli, assegnazioni, indirizzi, run, metadati, hash e audit. Il filesystem locale conserva workbook, mappe, tabelle, log, esportazioni e backup.

I dati reali del censimento sono input privati esterni al repository.
