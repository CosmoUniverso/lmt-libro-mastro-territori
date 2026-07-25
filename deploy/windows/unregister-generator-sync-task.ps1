param([string]$TaskName = "LMT - Controllo Generatore Territori")
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "Attività rimossa: $TaskName"
