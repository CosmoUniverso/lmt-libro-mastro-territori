# Dominio

## Territorio

Identità stabile numerata usata dal libro mastro. Ogni territorio possiede un tag zona obbligatorio e uno storico illimitato di assegnazioni.

## Tag zona del territorio

Classificazione amministrativa corrente, per esempio `Zona Centro`, `Zona Barona` o `Zona Gratosoglio`. È distinta dai tag applicati alle singole assegnazioni. Solo gli amministratori possono crearla, rinominarla, archiviarla e assegnarla.

## Copia

Ogni territorio possiede:

- copia fisica;
- copia digitale.

Le copie determinano la disponibilità, non la metrica principale di percorrenza.

## Assegnazione

Rappresenta un singolo episodio di predicazione del territorio. Può comprendere una o entrambe le copie.

## Rientro

Un'assegnazione è completata quando tutte le copie comprese sono rientrate. Solo in quel momento genera un rientro nella percorrenza.

## Percorrenza

Conteggio delle assegnazioni completate per territorio nelle finestre di calendario di 6 e 12 mesi.

## Indirizzo territoriale

Unità importata dal Generatore con:

- chiave sorgente;
- ordine;
- zona, via e civico;
- indirizzo completo;
- famiglie;
- coordinate;
- stato geocodifica;
- run di provenienza.

## Run di generazione

Esecuzione tracciata del collegamento territoriale. Conserva:

- stato;
- modalità;
- versione del motore;
- fingerprint degli input;
- output;
- hash;
- report;
- errore;
- autore e date.

## Versione documentale

Associa a un territorio la mappa HTML e la tabella XLSX prodotte da uno specifico run. Le future riconciliazioni creeranno nuove versioni senza riscrivere lo storico.

## Vincoli

- una copia non può appartenere a due assegnazioni aperte;
- entrambe le copie vengono prenotate atomicamente;
- rientro >= uscita;
- fisico+digitale nella stessa assegnazione conta 1;
- ogni territorio possiede sempre un tag zona;
- tutte le assegnazioni restano nello storico senza limite applicativo;
- mappe e coordinate sono private;
- il reset del catalogo è vietato dopo la prima assegnazione;
- correzioni auditate;
- storico non cancellato silenziosamente.
