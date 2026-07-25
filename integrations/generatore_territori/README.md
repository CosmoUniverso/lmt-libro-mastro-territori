# Integrazione Generatore di Territori

Questa directory contiene esclusivamente il motore Python generalizzabile necessario a LMT.

## Incluso nel repository

- `engine/territori_migliorato_v13.py` — baseline V13 verificata;
- `config/config_generico_v12.esempio.json` — esempio privo di dati reali;
- questa documentazione.

## Escluso dal repository

I seguenti elementi devono vivere nella directory privata configurata sul server e non devono essere pubblicati su GitHub:

- censimento reale XLSX;
- configurazione locale con regole e indirizzi reali;
- cache di geocodifica;
- grafo pedonale;
- matrice delle distanze pedonali;
- output XLSX/HTML/log;
- backup.

LMT legge i percorsi da `.env`. Il backend avvia il motore in subprocess, importa l'XLSX prodotto e genera mappe HTML autonome prive di tile o richieste Internet.
