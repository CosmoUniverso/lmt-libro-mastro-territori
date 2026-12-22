# LMT RC8 su Windows e come PWA

## Installazione offline

Confronta l’impronta SHA-256 dello ZIP privato con quella ricevuta. Estrai la confezione completa e apri **LMT_Server.exe → Prima configurazione**. Inserisci il nome della congregazione e l’URL. Il servizio mantiene l’avvio automatico e l’identità LocalService. Alla prima installazione importa i 209 territori Ordinari. La diagnostica distingue servizio, PostgreSQL, API e worker. Completa il cambio della credenziale iniziale nel browser.

## Aggiornamento dalla RC7

Usa una finestra di manutenzione senza scritture. Verifica prima di disporre di un backup leggibile e dei binari RC7. Dall’estrazione **nuova** scegli **Aggiornamento**, seleziona lo ZIP privato RC8 e tieni il file SHA256_RC8_PRIVATO.txt nella stessa cartella. La procedura verifica servizio e impronte, ferma il servizio, salva e verifica il backup, conserva i vecchi binari e migra i tenant da ab43e260f189 a f1c890ac2e71. Poi avvia il servizio e controlla versione, schema e worker. Configurazione, cataloghi, credenziali, indirizzi e certificati restano nella directory dati storica.

## Ritorno alla RC7 e recupero

Dopo l’avvio della migrazione il programma conserva la copia RC7 e lascia il recupero a un amministratore. Il solo scambio di binari non basta. Su una copia isolata, con il servizio fermo e i binari RC8 ancora disponibili, esegui il programma di gestione Windows con il comando `rollback-empty-queue` e la directory dati esplicita. Il programma crea un backup e rifiuta il downgrade se trova anche una sola ricevuta RC8. Dopo il downgrade verificato, ripristina i binari RC7 e prova il catalogo e i movimenti sulla copia. Per la produzione, mantieni una finestra senza scritture.

In presenza di ricevute, conserva il cluster completo e le operazioni dei dispositivi. Confronta gli esiti e lo storico con il backup prima di qualsiasi sostituzione. Usa RC8 per mantenere esiti e chiavi di idempotenza durante la riconciliazione. Riattiva RC7 solo dopo una decisione esplicita sullo stato riconciliato. Non riutilizzare automaticamente UUID di una generazione precedente.

## Backup e ripristino

Il backup fisico Windows si esegue a servizio arrestato. Include i database delle congregazioni, le code, gli esiti, i cataloghi e i media. Verifica la copia con il ripristino in una directory separata. Il ripristino RC8 crea un marcatore da mantenere con i file estratti. Al primo avvio, LMT cambia la generazione dei tenant prima di accettare richieste. Se un browser conserva richieste della generazione precedente, queste restano da riconciliare. Verifica manualmente orario, stato del territorio e storico con il responsabile prima di registrare una nuova richiesta. Il ripristino manuale effettuato fuori dagli strumenti LMT richiede la creazione del marcatore nella copia ripristinata con un identificatore casuale univoco. I percorsi logici dei media richiedono verifica su copia.

## Installazione PWA

Accedi a LMT con Chrome o Edge su un ingresso HTTPS autorizzato. Su Windows usa **Installa LMT** nella barra degli indirizzi o nel menu del browser. Su Chrome Android usa **Installa app**. Su Safari iOS usa **Condividi → Aggiungi alla schermata Home**, se disponibile per la versione in uso. Apri LMT dall’icona e accedi come sul sito. Il PIN resta limitato all’ingresso privato autorizzato.

Quando è disponibile un aggiornamento, completa il modulo corrente e scegli **Aggiorna ora**. Gli asset sono aggiornati separatamente dall’archivio IndexedDB. I browser compatibili devono offrire IndexedDB e Web Locks. Un profilo privato, una cancellazione dei dati del sito o una politica del browser può eliminare la coda locale.

## Richieste in attesa

Con lo sportello già aperto puoi salvare una nuova assegnazione o un rientro durante una disconnessione. Le richieste restano in attesa finché il server non conferma. La schermata riaperta offline mostra lo stato della connessione e permette di riprovare, senza caricare anagrafica o catalogo da una cache. Quando torna la connessione, accedi con lo stesso account e apri **Operazioni e sincronizzazione**. Puoi usare **Sincronizza ora**, controllare il motivo di un conflitto e annullare una richiesta ancora applicabile. I dettagli del server sono limitati all’account.

I moduli online di correzione dello storico, anagrafica, importazione fratelli, metadati e zona del singolo territorio aprono una ricevuta. Attendi **Operazione confermata** prima di considerare applicata la modifica. Se la connessione cade dopo l’invio, cerca la ricevuta in **Operazioni e sincronizzazione** prima di ripetere la richiesta. L’annullamento è disponibile finché il worker non ha iniziato. In caso di conflitto, torna alla pagina, controlla i dati aggiornati e ripeti il modulo soltanto se l’operazione è ancora corretta. La ricevuta dell’importazione mostra i conteggi finali.

Gli importatori dei cataloghi e i client REST v1 esistenti conservano la risposta sincrona e sono coordinati per congregazione. Le assegnazioni con note libere richiedono la connessione.

## Diagnostica

Lo stato **Applicazione pronta** richiede API, schema e worker raggiungibili. L’amministratore può aprire **Diagnostica delle code** dallo sportello per i conteggi, la revisione e l’ora della richiesta più vecchia. Nei log cerca gli eventi del worker e gli errori del supervisore. Un nuovo tentativo dopo un errore definitivo è una nuova richiesta e richiede di verificare lo storico prima di inviarla.
