param([string]$Archivio, [string]$Checksum)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
if (-not $Archivio) {
    $dialog = New-Object System.Windows.Forms.OpenFileDialog
    $dialog.Title = 'Seleziona la confezione privata RC8'
    $dialog.Filter = 'Archivio ZIP (*.zip)|*.zip'
    if ($dialog.ShowDialog() -ne 'OK') { exit 0 }
    $Archivio = $dialog.FileName
}
$Archivio = (Resolve-Path -LiteralPath $Archivio).Path
if (-not $Checksum) { $Checksum = Join-Path (Split-Path -Parent $Archivio) 'SHA256_RC8_PRIVATO.txt' }
$Checksum = (Resolve-Path -LiteralPath $Checksum).Path
$hashLine = Get-Content -LiteralPath $Checksum | Select-Object -First 1
if ($hashLine -notmatch '^([0-9a-fA-F]{64})\s+') { throw 'Checksum SHA-256 non valido.' }
$hash = $Matches[1]
$identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $parameters = '-NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath +
        '" -Archivio "' + $Archivio + '" -Checksum "' + $Checksum + '"'
    $result = Start-Process -FilePath 'powershell.exe' -ArgumentList $parameters -Verb RunAs -Wait -PassThru
    exit $result.ExitCode
}
$serviceName = 'LMTServerRC6'
$install = Join-Path $env:ProgramFiles 'LMT Server RC6'
$data = Join-Path $env:ProgramData 'LMT-Server-RC6'
$kit = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$app = Join-Path $install 'LMT_Server.exe'
$service = Get-ItemProperty -LiteralPath "HKLM:\SYSTEM\CurrentControlSet\Services\$serviceName"
if ($service.ImagePath -ine ('"' + $app + '" --service') -or $service.ObjectName -ine 'NT AUTHORITY\LocalService') {
    throw 'Il servizio presente non corrisponde alla configurazione LMT attesa.'
}
if ($kit -ieq $install -or -not (Test-Path -LiteralPath (Join-Path $data 'catalog-ready.json'))) {
    throw 'Avvia il programma dalla nuova confezione completa, con una RC7 già configurata.'
}
foreach ($directory in @($install, $data)) {
    if ((Get-Item -LiteralPath $directory).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'I percorsi della configurazione non possono essere collegamenti.'
    }
}
$current = Get-Content -Raw -LiteralPath (Join-Path $install 'RELEASE_MANIFEST.json') | ConvertFrom-Json
if ($current.version -ne '0.16.0rc7' -or 'ab43e260f189' -notin @($current.verification.alembic_heads)) {
    throw 'Questo programma aggiorna soltanto RC7.'
}
$stamp = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8)
$stage = Join-Path $env:ProgramFiles "LMT-RC8-preparata-$stamp"
$prior = Join-Path $env:ProgramFiles "LMT-RC7-precedente-$stamp"
$rejected = Join-Path $env:ProgramFiles "LMT-RC8-da-verificare-$stamp"
$launcherPython = Join-Path $kit 'Python\python.exe'
$stagedScript = Join-Path $kit 'scripts\windows_update.py'
$oldPython = Join-Path $install 'Python\python.exe'
$oldManager = Join-Path $install 'scripts\windows_server.py'
Write-Host 'Verifica della confezione e preparazione dei nuovi binari.'
& $launcherPython -I -X utf8 $stagedScript --archive $Archivio --destination $stage --sha256 $hash
if ($LASTEXITCODE) { throw 'Preparazione non riuscita. La configurazione non è stata interrotta.' }
$wasRunning = (Get-Service -Name $serviceName).Status -ne 'Stopped'
$changed = $false
$migrationStarted = $false
try {
    Write-Host 'Arresto del servizio e backup del cluster PostgreSQL.'
    if ($wasRunning) { Stop-Service -Name $serviceName }
    (Get-Service -Name $serviceName).WaitForStatus('Stopped', [TimeSpan]::FromSeconds(100))
    & $oldPython -I -X utf8 $oldManager --root $data backup
    if ($LASTEXITCODE) { throw 'Backup non riuscito o non verificato.' }
    Move-Item -LiteralPath $install -Destination $prior
    $changed = $true
    Move-Item -LiteralPath $stage -Destination $install
    $migrationStarted = $true
    & $oldPython -I -X utf8 $oldManager --root $data migrate
    if ($LASTEXITCODE) { throw 'Migrazione RC8 incompleta. Conservare cluster e backup per la riconciliazione.' }
    Start-Service -Name $serviceName
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        & $oldPython -I -X utf8 $oldManager --root $data diagnose | Out-Null
        $statusPath = Join-Path $data 'diagnostica.json'
        if (Test-Path -LiteralPath $statusPath) {
            $status = Get-Content -Raw -LiteralPath $statusPath | ConvertFrom-Json
            if ($status.healthcheck -eq 'ok' -and $status.versione_servita -eq '0.16.0rc8' -and $status.schema -eq 'f1c890ac2e71' -and $status.worker -eq 'ok') {
                Write-Host "RC8 pronta. Binari precedenti conservati in $prior"
                exit 0
            }
        }
        Start-Sleep -Seconds 2
    } while ($timer.Elapsed.TotalSeconds -lt 100)
    throw 'RC8 non pronta entro il tempo previsto. Controlla diagnosi e log.'
} catch {
    if ($migrationStarted) {
        Write-Warning "Binari RC7 conservati in $prior. Il database deve essere riconciliato prima di un ritorno alla RC7."
        throw
    }
    if ($changed) {
        if ((Get-Service -Name $serviceName).Status -ne 'Stopped') { Stop-Service -Name $serviceName }
        (Get-Service -Name $serviceName).WaitForStatus('Stopped', [TimeSpan]::FromSeconds(100))
        if (Test-Path -LiteralPath $install) { Move-Item -LiteralPath $install -Destination $rejected }
        Move-Item -LiteralPath $prior -Destination $install
    }
    if ($wasRunning) { Start-Service -Name $serviceName }
    throw
}
