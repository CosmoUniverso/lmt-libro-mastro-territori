# Collegamento con il Generatore di Territori

## Obiettivo

Integrare il Generatore di Territori in LMT senza accoppiare il libro mastro allo schema interno del generatore e senza pubblicare dati territoriali reali.

## Confine tra sistemi

Il Generatore di Territori è responsabile di:

1. leggere il censimento XLSX;
2. validare e geocodificare con cache locali;
3. creare i raggruppamenti territoriali;
4. produrre un workbook con `Riepilogo` e un foglio per ogni territorio.

LMT è responsabile di:

1. rilevare modifiche agli input tramite fingerprint SHA-256;
2. avviare il generatore;
3. validare il workbook prodotto;
4. importare territori e indirizzi nel proprio database;
5. creare una copia fisica e una digitale per ogni territorio;
6. generare tabella XLSX e mappa HTML locale per ogni territorio;
7. conservare run, hash, report e audit;
8. applicare autorizzazioni e distribuire i documenti.

## Contratto di importazione V1

Il workbook deve contenere:

- foglio `Riepilogo`;
- fogli `Territorio NNN`;
- colonne del riepilogo: almeno `Territorio`, `Famiglie`, `Civici`;
- colonne dei fogli: `Ordine`, `Zona`, `Via`, `Civico`, `Indirizzo completo`, `N. famiglie`, `Portiere`, `Note`, `lat`, `lon`, `Geocodifica`.

Un output non conforme viene rifiutato senza sostituire il catalogo operativo.

## Fingerprint

Il fingerprint comprende il contenuto di:

- script;
- censimento;
- configurazione;
- grafo;
- cache iniziale di geocodifica;
- cache delle distanze;
- opzioni geografiche.

Con `--if-changed`, un fingerprint uguale produce un run `skipped` e non ricrea i territori.

## Modalità attuale

`bootstrap_reset` è l'unica modalità abilitata nella baseline v0.4.0. È consentita soltanto quando non esiste alcuna assegnazione nello storico.

Dopo l'avvio operativo, un cambiamento del censimento richiederà il riconciliatore incrementale documentato in `INCREMENTAL_RECONCILIATION.md`. Il sistema fallisce in modo esplicito anziché cancellare storico o cambiare silenziosamente i numeri.

## Comandi

```bash
python -m app.cli generator status --fingerprint
python -m app.cli generator sync --if-changed
python -m app.cli generator sync --always --force
python -m app.cli generator import-output /percorso/Territori_generati.xlsx
python -m app.cli generator runs
```
