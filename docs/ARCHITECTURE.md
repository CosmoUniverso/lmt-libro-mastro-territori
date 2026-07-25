# Architettura

```text
Windows + WSL2

Browser/PWA       CLI       Programmi locali
     \              |              /
      +-------- HTTPS/API adapters +
                    |
                  Caddy
                    |
              FastAPI / LMT
       /       /       |        \
assegnazioni  percorrenza  generatore  documenti
       \       \       |        /
                Dominio
             /          \
       PostgreSQL    filesystem locale
             |
       scheduler notifiche
```

## Moduli

- `app/services/assignments.py`: uscita, rientro e anti-doppione;
- `app/services/availability.py`: territori disponibili e ordinamenti;
- `app/services/circulation.py`: percorrenza;
- `app/services/campaigns.py`: campagne e tag delle assegnazioni;
- `app/services/territory_zones.py`: tag zona obbligatori, assegnazione e vincoli amministrativi;
- `app/services/users.py`: account, ruoli e protezioni amministrative;
- `app/services/notifications.py`: ritardi e deduplicazione;
- `app/services/generator_integration.py`: fingerprint, subprocess, import e run;
- `app/services/generator_maps.py`: mappe HTML autonome;
- `app/api/router.py`: API REST v1;
- `app/web/router.py`: UI server-rendered/PWA;
- `app/cli.py`: terminale;
- `app/csrf.py`, `app/login_guard.py`, `app/middleware.py`: controlli web;
- `integrations/generatore_territori/engine`: motore territoriale incorporato.

## Regole di dipendenza

- UI, API e CLI chiamano servizi applicativi;
- nessuna regola critica vive soltanto nel browser;
- la percorrenza legge assegnazioni completate ma non le modifica;
- il Generatore non può cancellare lo storico operativo;
- il browser non accede direttamente a database o filesystem;
- PostgreSQL non è pubblicato sulla rete;
- la porta diretta dell'app è locale al server; i client passano da HTTPS.

## Persistenza

PostgreSQL conserva relazioni, ruoli, assegnazioni, storico, campagne, tag assegnazione, tag zona, indirizzi, run, metadati, hash, notifiche e audit. Il filesystem locale conserva workbook, mappe, tabelle, esportazioni, log e backup.

Codice, database e dati privati occupano directory separate; l'interfaccia può quindi essere sostituita senza migrare lo storico.
