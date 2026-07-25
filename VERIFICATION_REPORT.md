# Rapporto di verifica — LMT v0.5.0 pilot candidate

Data: 2026-07-25

## Classificazione

**PILOT_CANDIDATE — non ancora production-ready**

## Regola di percorrenza

Una assegnazione completata vale un solo rientro del territorio:

- fisico: 1;
- digitale: 1;
- fisico e digitale nella stessa assegnazione: 1.

Il numero di copie controlla la disponibilità ma non moltiplica la percorrenza.

## Comandi eseguiti

```bash
python -m compileall -q app integrations tests
python -m pytest -q
python -m alembic upgrade head
python -m alembic check
python -m pip install -e . --no-deps --no-build-isolation
mastro version
mastro doctor
```

## Risultati riprodotti

```text
32 passed
No new upgrade operations detected.
Packaging editable completato.
Versione CLI: 0.5.0
Doctor: database SQLite di sviluppo raggiungibile e data root scrivibile.
```

## Copertura funzionale verificata

- fisico e digitale nella stessa assegnazione conteggiati come un rientro;
- blocco della doppia assegnazione;
- rientro e finestre di 6/12 mesi;
- disponibilità ordinata e territori mai rientrati separati;
- gestione persone attive/disattive;
- utenti, ruoli e protezione dell'ultimo amministratore;
- campagne e tag;
- notifiche oltre soglia deduplicate;
- CSRF sui form e session rotation;
- rate limit del login a livello unitario;
- timezone locale Europe/Rome;
- API protette e controllo ruoli;
- autorizzazione della sezione Generatore;
- import workbook, reset fail-closed e mappa HTML autonoma;
- CLI e packaging.

## Verifica dati territoriali precedente mantenuta

La baseline v0.4 aveva riprodotto l'integrazione con i file locali disponibili, dichiarando 28.705 famiglie, 1.297 indirizzi/unità e output territoriali importabili. Le modifiche v0.5 non cambiano il motore V13 né il contratto di importazione; il run completo non è stato rieseguito durante questo hardening.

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

Il codice può essere pubblicato nel repository e installato sul server per un collaudo pilot. Prima di registrare dati operativi reali devono essere superati i gate di `docs/PILOT_DEPLOYMENT.md`.
