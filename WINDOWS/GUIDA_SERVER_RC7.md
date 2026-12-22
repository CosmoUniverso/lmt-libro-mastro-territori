# LMT RC7 su Windows

## Nuova installazione

Verifica lo SHA-256 confrontandolo con il file ricevuto per il pacchetto privato. Estrai tutta la confezione in una directory locale. Apri **LMT_Server.exe → Prima configurazione**. Inserisci il nome della congregazione e l’URL HTTPS autorizzato. Il servizio mantiene l’identità LocalService, l’avvio automatico e il nome storico LMTServerRC6 per compatibilità con l’aggiornamento. I binari risiedono sotto Program Files\LMT Server RC6. Database, media, configurazione, certificati e backup risiedono sotto ProgramData\LMT-Server-RC6. Su localhost verifica il certificato e predisponi la fiducia nel profilo autorizzato.

Il primo avvio importa i 209 territori ordinari. Attendi **Applicazione pronta**. Il servizio espone le fasi osservate e la console aggiorna periodicamente lo stato. Conserva le credenziali iniziali nell’area amministrativa e completa il cambio di password.

## Aggiornamento dalla RC6 Addendum

Mantieni una finestra di manutenzione senza scritture e chiudi l’eventuale console aperta dai binari installati. Dall’estrazione **nuova** scegli **Aggiornamento** oppure apri WINDOWS\AGGIORNA_RC7.cmd. Seleziona lo ZIP privato RC7 e tieni SHA256_RC7_PRIVATO.txt accanto allo ZIP. Il programma richiede elevazione e verifica prima il nome, il percorso e l’identità del servizio. Controlla l’impronta dell’archivio, quella di ciascun file e la compatibilità dello schema prima della fermata.

Il programma ferma il servizio prima del backup fisico PostgreSQL per garantire la coerenza dei file. Il backup viene riletto e verificato. Il programma prepara i binari in una nuova directory, conserva la directory precedente e riassegna ai binari nuovi il percorso storico. La revisione Alembic supportata resta ab43e260f189. Il programma attende healthcheck, versione 0.16.0rc7 e schema effettivo. I percorsi dati e la configurazione sono conservati. Il servizio riapre il catalogo esistente usando il proprio stato di provisioning.

## Recupero e rollback

In caso di errore durante lo scambio, il programma prova a ripristinare i binari RC6. Dalla console controlla servizio, versione, diagnosi e logs\server.log. Conserva la directory LMT-RC6-precedente e il backup verificato. Se il ripristino automatico della directory non riesce, arresta il servizio, conserva entrambe le versioni e riporta i binari RC6 nel percorso storico. Lo schema è invariato tra queste due release. Le personalizzazioni che usano nuove opzioni RC7 possono richiedere il ritorno alla configurazione precedente quando si riapre con RC6.

Ripristina i dati solo dopo aver salvato anche lo stato corrente e aver verificato il backup su una copia. La console estrae il backup in una directory separata. Il backup fisico conserva i riferimenti ai percorsi logici dei media. Se il ripristino deve tornare in esercizio, ripristina il percorso logico o rimappa e verifica i riferimenti. In presenza di nuove operazioni, riconciliale prima di sostituire i dati. Un futuro cambio schema richiederà una procedura distinta.

## Reparto Territori, credenziali e PIN

In **Amministrazione → Utenti** crea un account con il solo ruolo **Reparto Territori**. Esempio: RepTerritori. Scegli **Password** o **PIN di 6 cifre**. Il selettore del PIN si abilita quando l’installazione autorizza un ingresso HTTPS privato. Dalla scheda utente puoi sostituire il PIN o passare a una password. L’occhio mostra soltanto il testo digitato nel campo. La prima configurazione Windows non richiede digitazione di credenziali nella console.

La configurazione diretta su https://localhost autorizza il PIN da loopback, salvo disattivazione esplicita nella configurazione. Per un ingresso remoto autorizzato imposta host esatti in ALLOWED_HOSTS e PIN_PRIVATE_HOSTS e reti sorgente esplicite in PIN_PRIVATE_NETWORKS. Usa un ingresso privato dedicato. Il reverse proxy fidato deve sostituire gli header inoltrati con l’indirizzo sorgente effettivo e lo schema HTTPS. Usa una password per l’accesso pubblico. Limiti PIN per processo: cinque tentativi per account e trenta per sorgente ogni quindici minuti. Gli eventi di accesso non contengono credenziali. Il contatore riparte al riavvio. Con più processi configura anche un limite condiviso nell’ingresso privato.

## Importazioni amministrative

- **Fratelli → Importa elenco di fratelli**. Scegli il file locale XLSX oppure CSV, seleziona il foglio e indica la colonna (A=1, B=2) e l’eventuale intestazione. Correggi i nomi dall’anteprima, escludi le righe e conferma gli omonimi solo se sono persone distinte. Aggiorna l’anteprima e conferma. Puoi anche incollare un nome per riga. L’importazione non crea account e non modifica i nominativi esistenti.
- **Catalogo → Importa PDF / Excel → Importazione guidata**. Seleziona **Commerciali** o **Ordinari**, poi PDF, PNG, JPG, XLSX o uno ZIP con i file. Per PDF di stampa che presentano coppie consecutive puoi chiedere la proposta fronte/retro. Correggi numero e posizione di ogni elemento, aggiungi titolo e scegli una zona già definita quando appropriato. Il modello Excel usa fogli denominati Territorio 001 con almeno Indirizzo completo e N. famiglie. Le colonne Via, Civico, Portiere, Zona e Note sono facoltative. Usa valori statici, senza formule. Conferma la pubblicazione. Gli aggiornamenti di numeri esistenti richiedono un’ulteriore conferma e conservano gli indirizzi presenti. I libri restano separati anche a numero identico.

## Verifiche sul server di destinazione

Prima dell’uso operativo verifica il servizio dopo disconnessione SSH, dopo la chiusura del launcher e dopo il riavvio senza accesso interattivo. Prova anche HTTPS privato da Android attraverso la rotta Tailscale reale autorizzata. Mantieni i proxy esistenti. Usa la checklist della consegna. Per un’installazione RC6 con servizio, esegui le operazioni Windows solo nel contesto autorizzato.
