# Sincronizzazione automatica

## Comportamento

La sincronizzazione automatica non rigenera continuamente. Esegue un controllo locale del fingerprint e avvia il generatore soltanto quando una sorgente è cambiata.

Comando:

```bash
python -m app.cli generator sync --if-changed
```

## Pianificazione su Windows + WSL2

Lo script `deploy/windows/register-generator-sync-task.ps1` crea un'attività pianificata Windows che entra in WSL2 e avvia il comando con la cadenza configurata. La cadenza predefinita è giornaliera; può essere cambiata dagli amministratori.

## Sicurezza

- il task usa l'account Windows dedicato;
- i percorsi del censimento sono montati localmente;
- nessun dato viene inviato fuori dal server;
- gli errori restano nei log locali;
- un run fallito non sostituisce il catalogo esistente;
- un run identico viene registrato come `skipped`.

## Limite operativo attuale

Finché la modalità incrementale non è implementata, il task automatico deve essere lasciato disabilitato dopo la prima uscita registrata. LMT blocca comunque il reset e conserva i dati.
