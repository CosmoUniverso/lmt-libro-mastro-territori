# LMT Server RC6 su Windows

## Prima configurazione

1. Estrai tutta la confezione privata in una cartella locale. Verifica prima lo SHA-256 nel file consegnato a parte.
2. Apri `LMT_Server.exe` e scegli **Prima configurazione**. Inserisci il nome della congregazione. L'URL iniziale è `https://localhost:8768`. Per un proxy autorizzato indica il suo URL HTTPS, compresa l'eventuale porta, e inoltra solo verso la porta 8768 su loopback. Il proxy deve conservare l'host e indicare il protocollo HTTPS.
3. Autorizza l'elevazione per il setup. Il servizio `LMTServerRC6` usa LocalService ed è configurato per l'avvio automatico e due tentativi di riavvio. I binari risiedono in `%ProgramFiles%\LMT Server RC6`. Configurazione, database PostgreSQL dedicato (loopback 55446), media, log e backup risiedono in `%ProgramData%\LMT-Server-RC6`.
4. Attendi **Stato e diagnostica** con `healthcheck: ok` e versione servita `0.16.0rc6`. Il primo avvio può richiedere alcuni minuti. Il catalogo viene popolato automaticamente solo durante il provisioning della nuova installazione.
5. Se usi localhost, il certificato autofirmato viene creato nell'installazione. Verifica la sua impronta con l'amministratore e stabilisci la fiducia nel certificato sul profilo di collaudo. Per SdR usa la terminazione HTTPS già autorizzata. Apri **Credenziali iniziali**, consegnale all'amministratore e accedi. La password dell'amministratore locale è temporanea. Archivia in luogo sicuro o elimina il file delle password iniziali dopo la consegna e la conferma degli accessi.

La confezione include Python x64 e PostgreSQL 17 x64. La console richiede .NET Framework 4.x con WinForms, presente sui sistemi Windows verificati. La firma del launcher è assente. I file privati restano nella confezione e nella cartella dati.

## Operazioni

- **Avvia**, **Arresta** e **Riavvia** usano il servizio identificato dal percorso installato. **Apri sito** usa l'URL configurato. Una console già aperta può aggiornare lo stato con **Stato e diagnostica**.
- **Esporta diagnosi** salva versione, porte, spazio, schema, stato e ultimo backup. I log della console si trovano in `logs\server.log`; PostgreSQL conserva i propri log nel cluster. Custodisci i log e i backup nell'area amministrativa.
- **Backup** richiede il servizio arrestato. L'archivio contiene cluster, dati, media e configurazione e va custodito come una copia del database. **Verifica ripristino** estrae in una cartella separata dopo la verifica di tutte le impronte e del formato PostgreSQL.
- Per rendere operativo un ripristino occorre un amministratore. Prima arresta il servizio, salva lo stato corrente e verifica l'archivio su una copia. Mantieni intatta la cartella dati corrente con eventuali movimenti successivi. Il backup fisico conserva i percorsi logici dei media. Per una prova completa usa un ambiente isolato con lo stesso percorso logico o ripristina i riferimenti e verificane l'accessibilità.

## Reparto Territori

In **Amministrazione → Utenti** crea un account con il solo ruolo **Reparto Territori**. Il nome di accesso può essere semplice, per esempio `RepTerritori`. Deve essere univoco nel controllo centrale. L'amministratore può impostare o cambiare la credenziale dalla scheda utente. Per tornare a un ruolo più ampio, usa prima una password di almeno dieci caratteri.

Il PIN è facoltativo e consente l'accesso solo da un ingresso HTTPS privato. Per una nuova installazione Windows su localhost è già predisposto l'ingresso locale. Per un ingresso remoto autorizzato, imposta esplicitamente `PIN_PRIVATE_HOSTS` e `PIN_PRIVATE_NETWORKS` in `.env` e verifica il vero indirizzo sorgente ricevuto dal server. Usa un host dedicato alla rete privata. Il proxy deve sovrascrivere gli header inoltrati con il proprio schema HTTPS e l'indirizzo effettivo del client, tramite la sola connessione proxy fidata. Su un ingresso pubblico lascia vuote le due opzioni e usa la password. Una sessione iniziata con PIN rimane vincolata alla rete privata e viene invalidata al cambio del PIN.

Il limite è di cinque tentativi per account e trenta per sorgente in quindici minuti nel processo applicativo. L'avvio ordinario usa un processo e il contatore si azzera al suo riavvio. Se si introduce un proxy condiviso o si aumentano le istanze, occorre un limite equivalente sull'ingresso privato. Conserva l'account con PIN nella sola rete prevista.

## Aggiornamento Windows

1. Verifica il checksum della nuova confezione, estraila e verifica il suo manifest. Registra la versione PostgreSQL e verifica la compatibilità dello schema.
2. Arresta il servizio, crea il backup e prova il ripristino su una copia. Lascia il servizio fermo fino alla conclusione del collaudo. Conserva binari e dati correnti in directory separate.
3. Predisponi i nuovi binari in una directory accanto a quella installata. Rinomina la directory dei binari precedente, quindi assegna alla nuova il percorso originale. Conserva la stessa identità del servizio e la stessa directory dati. Una migrazione esplicita RC6 si avvia con il Python incluso e `scripts\windows_server.py --root "C:\ProgramData\LMT-Server-RC6" migrate`. Il comando verifica un ulteriore backup e segnala eventuali conflitti in `conflitti-migrazione.json`.
4. Avvia il servizio e controlla salute, versione, dati, accessi e log. Se la verifica fallisce prima di riaprire lo sportello, valuta il ritorno ai binari precedenti e, se necessario, alla copia dati antecedente. Dopo la riapertura dello sportello preserva e riconcilia ogni nuova operazione prima di qualsiasi ripristino. Evita downgrade dello schema.

Questo percorso di manutenzione presuppone che la console Windows gestisca già il servizio dedicato RC6. Su un server SdR con installazione separata valida prima la procedura PostgreSQL e il proxy esistenti, insieme a chi li gestisce.
