param(
    [string]$Distribution = "Debian",
    [string]$ProjectPath = "/srv/lmt/app",
    [string]$TaskName = "LMT - Controllo Generatore Territori",
    [ValidateRange(1, 23)][int]$Hour = 3,
    [ValidateRange(0, 59)][int]$Minute = 15
)

$ErrorActionPreference = "Stop"
$command = "cd '$ProjectPath' && docker compose -f deploy/compose.yaml exec -T app python -m app.cli generator sync --if-changed"
$action = New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-d $Distribution -- bash -lc `"$command`""
$trigger = New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours($Hour).AddMinutes($Minute))
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description "Controlla localmente gli input del Generatore e sincronizza LMT soltanto se sono cambiati." -Force
Write-Host "Attività creata: $TaskName"
Write-Host "Disabilitarla dopo l'avvio operativo finché la riconciliazione incrementale non è disponibile."
