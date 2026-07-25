# Mappa HTML privata

## Aspetto

La mappa generata da LMT contiene:

- un pallino per ogni indirizzo;
- un colore deterministico per territorio;
- il numero del territorio;
- una mesh grafica interna composta da albero ricoprente minimo e collegamenti ai vicini più prossimi;
- ricerca, filtro, zoom e trascinamento;
- una mappa generale e una mappa per ogni territorio.

La mesh è una rappresentazione visiva dell'appartenenza al territorio. Non dichiara un percorso stradale né sostituisce il grafo pedonale usato dal generatore.

## Local-only

Il file è autosufficiente:

- nessuna tile cartografica;
- nessuna chiamata OpenStreetMap;
- nessuna CDN;
- nessun font remoto;
- nessuna libreria JavaScript remota;
- nessuna telemetria.

## Autorizzazione

Le mappe e le tabelle sono servite dal backend dopo autenticazione. Possono accedervi soltanto:

- `admin`;
- `territory_department`.

I percorsi reali sul filesystem non sono restituiti ai client. Il service worker PWA non mette in cache mappe, workbook o endpoint autenticati.
