# ADR-004 — Contratto con il Generatore di Territori

Stato: accettato per la baseline 0.4.0  
Data: 2026-07-25

## Contesto

Il generatore e il libro mastro hanno responsabilità differenti. Collegarli direttamente alle stesse tabelle renderebbe fragile ogni aggiornamento.

## Decisione

Il Generatore produce un workbook versionato. LMT lo valida, importa e conserva un `GenerationRun` con fingerprint, hash, report e output.

## Conseguenze

- il motore può evolvere indipendentemente;
- LMT non dipende dalle funzioni interne del generatore;
- i dati reali restano fuori dal repository;
- il primo import può sostituire il catalogo;
- gli aggiornamenti successivi richiedono riconciliazione incrementale;
- un output non valido non modifica il catalogo operativo.
