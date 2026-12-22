## 0.16.0rc6

### Addendum Reparto Territori

- Ruolo esclusivo `territory_light` con sportello unico, nome utente semplice, PIN facoltativo su HTTPS privato, menu minimo e ACL lato server. Impostazioni di navigazione per ruolo.
- Importazione amministrativa di un elenco di fratelli con anteprima, esclusione dei nomi già presenti e conferma esplicita.

- Una sola uscita aperta per territorio. Le nuove uscite sono cartacee. La migrazione segnala le sovrapposizioni già presenti prima di applicare il vincolo.
- Sportello ad elenco continuo. Personalizzazione amministrativa di sezioni, viste, filtri, ordinamenti e pagina iniziale, con anteprima e audit per congregazione e ruolo.
- Console Windows x64, PostgreSQL isolato, provisioning del catalogo reale dalla confezione privata, backup e ripristino in area separata.
- Impostazione host e cookie HTTPS prima del caricamento dell'app anche per il collaudo con proxy.

## 0.16.0rc5 — 2026-12-04

- Avvio del collaudo con un comando, account per tutti i ruoli, dati iniziali, controllo di stato, backup verificato, ripristino e aggiornamento isolati.
- Autorizzazioni separate per movimenti e fratelli. Correzione del territorio e dei rientri per singola copia con audit, revisione e verifica delle sovrapposizioni.
- Rientri parziali, creazione di un fratello durante l’uscita, filtri per copia e assegnazione massiva delle zone con anteprima.
- Allineamento tra autenticazione bearer e database della richiesta, anche con una sessione web di un’altra congregazione.

## 0.16.0rc4 — 2026-12-03

- Sportello con viste Assegnati, Disponibili e Tutti, filtri a due livelli, ordinamento sull’intero libro e pagine da 20. Assegnazioni e rientri mantengono il contesto.
- Date operative senza orario nelle viste, nei moduli e nel PDF di percorrenza. I timestamp storici e i contratti API restano disponibili. Modifica amministrativa di fratelli, campagne e tag con ID stabile.
- Selettori accessibili con suggerimenti tolleranti agli errori di digitazione. Conferma esplicita per gli omonimi e controllo dell’identità nel registro V2.
- Dettaglio più breve e strumenti amministrativi espandibili. Permessi per indirizzi, immagini originali e mappe coerenti tra consultazione e ricerca.
- Collaudo Windows separato su loopback, con stop tracciato, protezione contro scritture concorrenti, diagnostica in sola lettura e log PowerShell 5.1.
- L’operatore può correggere e annullare le proprie uscite aperte. Ripristini e modifiche allo storico spettano all’amministratore della congregazione. Annullamenti e modifiche mantengono ID e audit.
- Revisione Alembic `f68b4e27c9a1` per annullamenti, vincolo delle copie fuori e archiviazione dei tag. Le dichiarazioni dei vincoli unici di zone e collegamenti rispecchiano le migrazioni RC3.

## 0.16.0rc3 — 2026-12-02

- Collaudo isolato, guardia configurazione effettiva, miglioramenti SSH/staging. Vedi RAPPORTO_RC3.md.

## v0.16.0rc2 — 25/11/2026

- Archivio originale incluso per 209 territori, 418 pagine, workbook modificabile 1158 indirizzi.
- Nuovo comando catalog seed-bundled e avviatore Windows per importare senza sovrascrivere dati.
- Registro V2 nel browser: anteprima, import JSON ordinari/commerciali, selezione righe da escludere,
  archiviazione vecchie numerazioni, creazione esplicita commerciali incompleti.
- Modifica registrazioni importate (persona, territorio, libro, supporto, uscita/rientro),
  verifiche sovrapposizione; eliminazione con motivazione, esclusione reimport e riabilitazione.
- Nuova migrazione Alembic a6d1039c7e21 per marcatura manuale e righe soppresse.
- Corretto posizionamento di avvio CLI (`python -m app.cli`) dopo le registrazioni dei comandi.
- Test reali PDF, Excel e JSON su DB isolato, suite 150 passed Linux.

## 0.16.0a2 — Catalogo operativo

- Nuova uscita rapida da numero territorio nel catalogo (ruoli, conflitti e doppie copie).
- Filtri disponibilità/completezza, ricerca vie, ordinamento ultima riconsegna, vista compatta.
- Paginazione catalogo e export CSV senza dati personali; mitigazione CSV formula injection.
- Test integrativi per workflow, errori, filtri, CSV, paginazione; aggiornamento test multi-congregazione senza dipendenza dal Generatore.
- Nessuna modifica allo schema database.

# Changelog

## 0.15.1 - PRINT_SPRINT

- aggiunta generazione batch delle schede territorio da workbook XLSX;
- retro e fronte verificati a 145 × 95 mm;
- report automatico di errori dati, generazione e casi consigliati per controllo visivo;
- output separato `FRONTI/` e `RETRI/`;
- PDF duplex unico quando tutti i territori sono pronti;
- launcher Windows e Linux per ridurre il tempo fino alla stampa;
- la pipeline blocca per default i dati con errori di validazione.

# 0.15.0 - Undo/Redo persistente e riferimento mappa

- aggiunte frecce ↶ / ↷ con Undo/Redo persistente lato server per modifiche territoriali reversibili;
- supportati da Undo/Redo: metadati, zona, punto iniziale, righe indirizzo, add/delete/move, composizione scheda, inquadratura mappa e rinumerazione a cascata;
- protezione dai conflitti: Undo/Redo non sovrascrive modifiche successive incompatibili;
- un nuovo edit dopo un Undo invalida correttamente il ramo Redo;
- immagine/screenshot della mappa caricabile come riferimento semitrasparente sopra OpenStreetMap;
- rilevamento best-effort della posizione da EXIF GPS oppure da URL/coordinate presenti nei metadati dell'immagine;
- import diretto di centro/zoom da URL OpenStreetMap e possibilità di rimuovere il riferimento immagine;
- limite preventivo delle dimensioni in pixel prima della decompressione delle immagini caricate;
- corretta la modalità automatica della tabella: i gruppi vengono ricalcolati dopo add/delete/move e non restano obsoleti;
- corretto il fallback delle coordinate per le righe manuali quando la prima riga non ha coordinate valide;
- aggiornati Referrer-Policy, User-Agent e cache tile server per un uso più corretto del servizio tile OpenStreetMap;
- aggiornato il service worker alla cache v0.15 e incluso l'editor OSM tra gli asset PWA;
- nessuna nuova migrazione database;
- suite automatica: **91/91 test superati**.

# 0.14.0 - Scheda fronte/retro e editor OpenStreetMap

- formato fisico fronte e retro bloccato a 145 × 95 mm;
- fronte collegato direttamente a OpenStreetMap con pan, zoom, adattamento automatico ai civici e inquadratura manuale persistente;
- esportazione PDF fronte da tile OpenStreetMap live con attribuzione;
- retro ridisegnato come tabella INDIRIZZO / FAMIGLIE / PORTIERE con intestazione congregazione e numero territorio;
- raggruppamento automatico adattivo per mantenere testo leggibile e override manuale prioritario;
- stato portiere aggregato No / Sì / Misto;
- mantenute aggiunta, modifica, eliminazione, spostamento indirizzi e rinumerazione a cascata della v0.13;
- nessuna nuova migrazione database: layout mappa e scheda restano in manual_overrides;
- 82 test automatici superati.

# 0.13.0 - Editor strutturale territori

- Aggiunta manuale di singoli indirizzi nel territorio.
- Eliminazione persistente di righe sorgente senza distruggere il catalogo originale.
- Spostamento di una riga da un territorio a un altro nello stesso libro mastro.
- Rinumerazione diretta oppure con scalatura automatica degli intervalli (es. 6 → 128).
- Identità UUID, storico uscite/rientri, copie e documenti restano associati al territorio durante la rinumerazione.
- Aggiunte, eliminazioni e spostamenti vengono conservati come override e riapplicati ai successivi import/rollback.
- Compatibilità mantenuta con le schede 145 × 95 mm e i raggruppamenti manuali/automatici della v0.12.
- Nessuna nuova migrazione database necessaria.
- Suite automatica: 78/78 test superati.

# 0.12.0 - Editor schede territorio

- Scheda PDF con formato fisico esatto 145 × 95 mm.
- Raggruppamento manuale degli indirizzi per riga stampata, con somma automatica delle famiglie.
- Proposta automatica per civici consecutivi della stessa via.
- Modifica manuale di via, civico, indirizzo completo, famiglie, note e portiere.
- Override manuali persistenti attraverso pubblicazioni e rollback del catalogo quando la riga sorgente resta identificabile.

# Changelog

## 0.11.0 — Multi-congregazione con database isolati

- database centrale per congregazioni, identità globali, membership e audit globale;
- database e ruolo PostgreSQL separati per ogni congregazione;
- ruolo `general_admin` e pannello di provisioning;
- amministratore locale automatico con password temporanea casuale e cambio obbligatorio;
- routing tenant sicuro per sessioni web, API, CLI, scheduler e filesystem;
- token API globali separati dai token tenant namespaced;
- sospensione fail-closed e health per congregazione;
- migrazioni Alembic locali `f24d8a6b1c30` e `d5c8a1e4f290`;
- adozione della precedente installazione con migrazione, copia dati e ricollocazione percorsi;
- backup/ripristino di control DB, database tenant, ruoli PostgreSQL e filesystem;
- chiave `TENANT_CREDENTIAL_KEY` separata dalla chiave delle sessioni;
- configurazioni operative, soglia notifiche, mappe e input privati del Generatore separati per congregazione;
- reset amministratore locale da GUI, API e CLI con password temporanea, revoca token e sessioni forzate al cambio;
- test end-to-end di provisioning, isolamento, cambio password, token, sospensione, scheduler e adozione.

## 0.10.0 — Cataloghi versionati, importazione sicura e condivisione

- documentazione OpenAPI locale, senza CDN o script inline, con autorizzazione Bearer e ruoli dichiarati;
- pagina integrata “API e integrazioni” con stato, versione, endpoint ed esempi `curl.exe`;
- revisioni separate per cataloghi ordinari e commerciali, staging, hash SHA-256, anteprima e pubblicazione controllata;
- importazione diretta di Excel, mappa HTML, immagini fronte/retro, PDF e archivi ZIP;
- validazione bloccante di workbook, coordinate, famiglie, duplicati, associazioni e contenuti pericolosi;
- conversione della mappa sorgente in dati canonici e rigenerazione di HTML locale compatibile con CSP;
- asset territoriali versionati, punti di partenza, provider di navigazione e pagina territorio estesa;
- condivisione nativa, WhatsApp/email/Telegram/SMS senza destinatario memorizzato e link temporanei con token hash, scadenza e limiti;
- gestione manuale auditata di territori speciali, metadati, navigazione e asset con versioni incrementali;
- backup, confronto revisioni, rollback e conservazione degli override manuali negli aggiornamenti;
- migrazione Alembic `b91f4c2d8e10`;
- mappe generate prive di JavaScript e CSS inline.

## 0.9.0 — Due libri mastri e sezione Mappe

- introdotti i libri `ordinary` e `commercial`;
- resa univoca la coppia `(book, number)`, consentendo lo stesso numero nei due libri;
- separate dashboard, disponibilità, ricerca, uscite/rientri e percorrenza;
- aggiunti report PDF/CSV/JSON indipendenti per ordinari e commerciali;
- estesi GUI, API e CLI con il filtro `book`;
- aggiunta la sezione Mappe con Google My Maps generale, Google My Maps commerciali e mappa HTML del Generatore;
- aggiunte variabili `MY_MAPS_GENERAL_URL` e `MY_MAPS_COMMERCIAL_URL`, validate come URL HTTPS Google;
- aggiornato l’importatore per riconoscere i commerciali da nome foglio o campi `Libro`, `Tipo`, `Categoria`, `Tag`, `Tags`, `Speciale`, `Stato`;
- supportati numeri e indirizzi sovrapposti tra libri senza collisioni;
- resa la mappa HTML generale consapevole del libro;
- aggiunti libro nelle notifiche e nella gestione zone;
- aggiunta migrazione Alembic `7e3a6d9c2b10`;
- aggiunti test di non contaminazione tra libri, import duale e mappe.

## 0.8.0 — Report completo, PDF e CLI di ricerca

- report unificato di uscite, rientri e assegnazioni aperte per ogni territorio;
- conteggi a 6 mesi, 12 mesi e storico complessivo, con totali generali;
- fisico e digitale nella stessa assegnazione continuano a valere una sola uscita;
- export PDF multipagina verificato su 192 territori, oltre a CSV e JSON;
- filtri GUI/API/CLI per zona e inclusione dei territori archiviati;
- comando `lmt search` con ricerca per testo, zona, territorio, persona, indirizzo e stato;
- alias CLI installabili `lmt` e `mastro`;
- endpoint API PDF/JSON per la percorrenza;
- smoke test pilot per Docker/PostgreSQL/Alembic/CLI/PDF;
- script Windows per firewall LAN e Tailscale;
- guida di collaudo WSL2, LAN e Tailscale;
- 49 test automatici superati.

## 0.7.0 — Ricerca globale e notifica aggiornamenti

- ricerca web e API su territori, zone, indirizzi, persone, uscite/rientri, campagne, tag e note;
- filtri combinabili per zona e stato;
- controllo periodico versione durante l’uso;
- banner “Aggiorna ora / Più tardi”;
- cache PWA network-first e refresh degli asset;
- roadmap completa verso LMT 1.0;
- 42 test automatici superati.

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

## 0.16.0a3 — Security baseline, 21 novembre 2026

- Startup fail-closed in `pilot/production` senza cookie Secure, allowlist host, migrazioni esplicite e separazione dal Generatore.
- Chiave di sessione ripetitiva/non casuale rifiutata; segreti tenant distinti dalla chiave di sessione.
- Condivisioni anonime disabilitate di default in `pilot/production`; riattivazione solo esplicita.
- Header `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy`, direttive no-cache per risposte non statiche.
- Audit server Windows di sola lettura e runbook GDPR (non dichiarazione di conformita).
- Test sicurezza + regressione; nessuna nuova migrazione schema database.
