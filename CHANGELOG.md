# Changelog

## 0.4.0 — Generator integration baseline

- incorporato il motore generalizzabile del Generatore di Territori V13;
- aggiunti fingerprint e run di generazione;
- aggiunta importazione validata del workbook;
- aggiunti indirizzi territoriali persistenti;
- aggiunte mappe HTML standalone con pallini e mesh;
- aggiunte tabelle XLSX per territorio;
- aggiunte viste e API private per admin/Reparto Territori;
- aggiunti CLI `generator status/sync/import-output/runs`;
- aggiunto blocco fail-closed del reset dopo la prima assegnazione;
- predisposta sincronizzazione pianificata Windows/WSL2;
- aggiunta migrazione Alembic `84d2986f6f51`;
- aggiunti test di importazione, mappe e autorizzazione;
- documentata la futura riconciliazione incrementale;
- esclusi esplicitamente dal Git i dati territoriali reali.

## 0.3.0 — MVP

- corretto il significato della percorrenza: fisico+digitale conta comunque 1;
- creato progetto FastAPI/SQLAlchemy eseguibile;
- aggiunta UI responsive/PWA;
- aggiunti login, ruoli, persone, territori, uscite e rientri;
- aggiunti vincoli anti-doppione;
- aggiunti report 6/12 mesi e totale;
- aggiunti API, CLI, export CSV/JSON;
- aggiunte notifiche locali oltre tre mesi;
- aggiunto deployment WSL2/PostgreSQL;
- aggiunta documentazione manutentiva.
