# ADR-001 — Web app responsive/PWA

Stato: accettato

## Decisione

Usare una web app responsive come client principale.

## Motivi

- un solo client per desktop e mobile;
- nessuna dipendenza dagli store;
- aggiornamenti centralizzati sul server;
- accesso su LAN/VPN;
- possibile installazione PWA.

## Conseguenze

- il server deve essere disponibile;
- offline completo non previsto nell'MVP;
- test necessari su Safari iOS e browser Android/desktop.
