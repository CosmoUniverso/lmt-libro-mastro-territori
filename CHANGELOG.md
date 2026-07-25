# Changelog

## 0.6.0 — Zone territoriali e storico completo

- aggiunto un tag zona obbligatorio per ogni territorio;
- aggiunte zone iniziali `Zona Centro`, `Zona Barona`, `Zona Gratosoglio` e `Zona da definire`;
- aggiunta gestione amministrativa completa di creazione, rinomina, archiviazione e assegnazione delle zone;
- aggiunte API e CLI per i tag zona;
- il bootstrap del Generatore assegna automaticamente la zona dominante degli indirizzi importati;
- aggiunto storico completo e non limitato di tutte le assegnazioni del territorio;
- la pagina territorio mostra gli ultimi tre movimenti e consente di espandere tutti i precedenti;
- lo storico è consultabile da tutti gli utenti autenticati, mentre mappe, coordinate e tabelle restano private;
- aggiunto endpoint API dedicato allo storico completo;
- aggiunta migrazione Alembic `c3f5b1a7d942`;
- aggiunti test per zone, import automatico della zona, storico collassabile e autorizzazioni;
- portata la suite automatica a 39 test.

## 0.5.0 — Pilot hardening e dominio amministrativo

- aggiunte gestione utenti, ruoli, stato e reset password da UI/API/CLI;
- aggiunte campagne speciali e tag;
- aggiunta attivazione/disattivazione dei fratelli con protezione dello storico aperto;
- aggiunta pagina disponibilità ordinata per ultimo rientro;
- completata pagina notifiche e scheduler locale;
- aggiunti CSRF, session rotation, cookie HTTPS e security headers;
- aggiunto rate limit locale del login;
- aggiunta gestione esplicita timezone `Europe/Rome`;
- aggiunti Caddy con CA locale, healthcheck e separazione porta app/porta pubblica;
- aggiunti container non-root e scheduler separato;
- aggiunti script di inizializzazione, verifica, backup e ripristino;
- aggiunti test utenti, campagne, disponibilità, timezone e login guard;
- aggiornati contratti API, CLI e documentazione pilot.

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
