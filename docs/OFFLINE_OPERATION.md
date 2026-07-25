# Funzionamento locale e installazione offline

## Runtime

Il funzionamento ordinario non richiede servizi esterni:

- database locale;
- file locali;
- autenticazione locale;
- asset CSS/JavaScript locali;
- notifiche interne;
- nessuna telemetria;
- nessun CDN;
- nessun backup cloud.

Dopo l’installazione è possibile applicare una regola firewall in uscita al servizio, dopo aver verificato che non siano necessari aggiornamenti o servizi esterni.

## Installazione

Il progetto sorgente non include i binari di Python, PostgreSQL, le immagini container o tutti i pacchetti wheel. Il primo allestimento può quindi scaricare dipendenze da repository pubblici. Questo download è in ingresso; i dati applicativi non vengono inviati.

Per un server senza accesso Internet bisogna preparare su una macchina separata un bundle controllato contenente:

- wheel Python e relativi hash;
- immagini container esportate;
- pacchetto sorgente;
- checksum;
- SBOM;
- istruzioni di installazione.

Lo script `scripts/prepare_offline_bundle.sh` prepara la struttura, ma il bundle binario non è incluso in questa release.
