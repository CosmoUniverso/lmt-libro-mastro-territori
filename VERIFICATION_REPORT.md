# Rapporto di verifica — LMT v0.6.0 pilot candidate

Data: 2026-07-25

## Classificazione

**PILOT_CANDIDATE — non ancora production-ready**

## Regola di percorrenza

Una assegnazione completata vale un solo rientro del territorio:

- fisico: 1;
- digitale: 1;
- fisico e digitale nella stessa assegnazione: 1.

Il numero di copie controlla la disponibilità ma non moltiplica la percorrenza.

## Nuovi vincoli verificati

- ogni territorio possiede un tag zona non nullo;
- le zone sono create, rinominate, archiviate e assegnate solo dagli amministratori;
- una zona in uso non può essere archiviata;
- il bootstrap del Generatore assegna deterministicamente la zona dominante;
- lo storico conserva tutte le assegnazioni;
- la UI mostra tre movimenti in modalità compatta e permette di espandere tutti i precedenti;
- lo storico è visibile agli utenti autenticati, mentre mappa e indirizzi restano riservati.

## Comandi eseguiti

```bash
python -m compileall -q app integrations tests
python -m pytest -q
DATABASE_URL=sqlite:////tmp/lmt_migration_test.db alembic upgrade head
DATABASE_URL=sqlite:////tmp/lmt_migration_test.db alembic check
DATABASE_URL=sqlite:////tmp/lmt_migration_test.db alembic downgrade 84d2986f6f51
DATABASE_URL=sqlite:////tmp/lmt_migration_test.db alembic upgrade head
```

## Risultati riprodotti

```text
39 passed
No new upgrade operations detected.
Upgrade migrazione c3f5b1a7d942: superato.
Downgrade verso 84d2986f6f51: superato.
Upgrade successivo: superato.
Versione CLI: 0.6.0
```

## Copertura funzionale verificata

- fisico e digitale nella stessa assegnazione conteggiati come un rientro;
- blocco della doppia assegnazione;
- rientro e finestre di 6/12 mesi;
- disponibilità ordinata e territori mai rientrati separati;
- gestione persone attive/disattive;
- utenti, ruoli e protezione dell'ultimo amministratore;
- campagne e tag delle assegnazioni;
- tag zona obbligatori e amministrabili;
- import automatico della zona dominante dal workbook;
- storico completo e ordinato dal movimento più recente;
- vista web compatta ultimi tre e sezione espandibile;
- accesso viewer allo storico e divieto di accesso alla mappa;
- API completa dello storico e delle zone;
- notifiche oltre soglia deduplicate;
- CSRF sui form e session rotation;
- rate limit del login a livello unitario;
- timezone locale Europe/Rome;
- API protette e controllo ruoli;
- autorizzazione della sezione Generatore;
- import workbook, reset fail-closed e mappa HTML autonoma;
- CLI e migrazioni.

## Verifica dati territoriali precedente mantenuta

La baseline v0.4 aveva riprodotto l'integrazione con i file locali disponibili, dichiarando 28.705 famiglie, 1.297 indirizzi/unità e output territoriali importabili. Le modifiche v0.6 non cambiano il motore V13. Cambiano il modello LMT assegnando a ogni territorio il tag zona dominante in fase di importazione. Il run completo sui file privati reali non è stato rieseguito durante questa modifica.

## Non verificato in questo ambiente

Dati insufficienti per verificare:

- Docker/Compose e immagini reali;
- PostgreSQL 17;
- vincolo anti-doppione sotto concorrenza multiutente PostgreSQL;
- Caddy e installazione della CA sui dispositivi;
- firewall Windows, LAN e VPN;
- backup e ripristino reali;
- avvio automatico dopo riavvio;
- browser Android, iOS, Windows, Linux e macOS;
- Generatore con la prossima versione del censimento.

## Decisione

Il codice può essere installato sul server per un collaudo pilot. Prima di registrare dati operativi reali devono essere superati i gate di `docs/PILOT_DEPLOYMENT.md`.
