# Utenti, ruoli e permessi

## Account e fratelli

`User` è un account che accede all'app. `Person` è un fratello a cui può essere assegnato un territorio. Le due entità restano separate.

## Ruoli iniziali

- `admin`: gestione completa;
- `territory_department`: territorio, mappe, Generatore e notifiche;
- `operator`: uscite e rientri;
- `viewer`: sola consultazione autorizzata.

Un utente può possedere più ruoli.

## Gestione da UI

La sezione **Utenti** è visibile agli amministratori e permette:

- creazione account;
- assegnazione ruoli;
- attivazione/disattivazione;
- consultazione stato.

Il sistema impedisce di disattivare o rimuovere il ruolo all'ultimo amministratore attivo.

## Gestione da CLI

```bash
python -m app.cli user list
python -m app.cli user add reparto --role territory_department --role operator
python -m app.cli user set-roles reparto --role territory_department --role operator
python -m app.cli user set-active reparto --active false
python -m app.cli user reset-password reparto
```

## Password

- hash Argon2;
- almeno 10 caratteri nell'implementazione corrente;
- non passare password come argomento CLI se non indispensabile;
- preferire l'inserimento interattivo;
- non riutilizzare password di altri sistemi.

## Token API

```bash
python -m app.cli create-token reparto --name integrazione-locale
```

Il valore completo appare una sola volta. Il database conserva soltanto l'hash. Trattare il token come una password.
