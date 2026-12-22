# LMT Server RC8.1 su Windows 10 x64

Il pacchetto privato include l’EXE x64, Python 3.12, PostgreSQL 17, il ridistribuibile Visual C++ e i due originali dei territori ordinari. Usa un volume NTFS con spazio per applicazione, cluster, cartine e almeno due backup completi; indicativamente 20 GB liberi, SSD, due core e almeno 8 GB di RAM quando il computer è condiviso. Predisponi Windows PowerShell 5.1 e .NET Framework 4.8. Verifica che l’edizione di Windows 10 in uso riceva aggiornamenti di sicurezza, per esempio attraverso ESU o il ciclo di supporto LTSC applicabile.

## Prima installazione

1. Da un account amministrativo verifica il SHA-256 dello ZIP privato con PowerShell e confrontalo con il file consegnato tramite il canale autorizzato. Estrai tutto su disco NTFS. Mantieni privati ZIP, area di estrazione, certificati e backup.
2. Avvia LMT_Server.exe. Scegli **Prima configurazione**, inserisci il nome della congregazione e autorizza UAC. Lascia l’URL locale iniziale. Se l’account Windows Territori deve gestire LMT, esegui il launcher dalla sua sessione prima di confermare l’elevazione. L’account è facoltativo per l’uso in browser.
3. Il servizio storico LMTServerRC6 si avvia automaticamente come LocalService. I binari risiedono in Program Files\LMT Server RC6. I dati risiedono in ProgramData\LMT-Server-RC6. Il setup assegna accesso ai dati a SYSTEM, amministratori, LocalService e all’account Windows designato. Non aggiungere accesso all’altro utente del PC.
4. Attendi **Applicazione pronta**, schema f1c890ac2e71 e worker ok. Il primo avvio importa 209 territori ordinari, 418 immagini, 1.158 indirizzi e 31.853 famiglie. Apri **Credenziali iniziali** in privato, completa il cambio obbligatorio per l’amministratore locale e custodisci le credenziali centrali secondo le procedure del sito.
5. Con l’account amministratore locale importa l’anagrafica dalla sezione Fratelli e il catalogo commerciale dal registro corretto, verificando anteprime, duplicati e conteggi. Conserva gli originali locali con le autorizzazioni appropriate.

## Esercizio e ripristino

Configura Windows perché da rete elettrica non sospenda il PC e pianifica riavvii e aggiornamenti. Valuta UPS e riavvio automatico dopo mancanza di corrente. Verifica avvio macchina, applicazione, worker e accesso da un secondo dispositivo con tutti gli utenti Windows disconnessi. Il launcher può restare chiuso. L’altro account può utilizzare normalmente il computer.

Per un backup fisico pianifica una finestra di arresto e usa **Backup**. Per automatizzarlo si può usare l’Utilità di pianificazione con l’account di servizio di manutenzione autorizzato, conservando lo stato iniziale del servizio. Lo script deve attendere l’arresto, eseguire il gestore incluso con comando backup, verificare il codice di uscita e riavviare solo se il servizio era in esecuzione. Archivia una copia cifrata fuori dal PC con accesso ristretto. I backup possono contenere dati e materiale riservato. Verifica periodicamente l’apertura effettiva di un ripristino su una copia isolata.

**Verifica ripristino** prepara una copia verificata e separata. Il ripristino fisico e la sostituzione sul percorso originale si eseguono a servizio fermo, conservando la directory precedente e riassegnando le ACL previste. L’installazione ripristinata ruota la generazione delle code. Fai riconciliare le richieste dei dispositivi con stato **Da verificare** prima di ricrearle. Controlla ricevute, storico, immagini, app, schema e worker. Consulta **Stato e diagnostica**, **Apri log** ed **Esporta diagnosi**. Conserva i log in area riservata.

Per l’aggiornamento dalla RC8 usa WINDOWS\AGGIORNA_RC8_1.cmd. Per il dominio e lo smartphone consulta le guide consegnate. Mantieni PostgreSQL e Uvicorn in loopback dietro il proxy HTTPS autorizzato.
