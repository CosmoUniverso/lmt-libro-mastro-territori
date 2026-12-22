# Verifica su una nuova installazione RC5 sintetica. Esegue avvio, stop e restart isolati.
param(
    [Parameter(Mandatory=$true)][string]$ProjectPath,
    [switch]$SenzaTask
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath $ProjectPath).Path
$kit = Join-Path $project 'kit_ssh\GESTIONE_LMT_SSH.ps1'
$python = Join-Path $project '.venv\Scripts\python.exe'
$taskName = 'LMT_RC5_VERIFY_' + [Guid]::NewGuid().ToString('N').Substring(0,12)
$state = Join-Path $project 'stato_ssh\launch.json'
if (Test-Path -LiteralPath $state) { throw 'Usa una copia RC5 di prova senza avvii registrati.' }

function New-TestListener {
    $tcp = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $tcp.Start()
    return $tcp
}

function Test-Port([int]$Port) {
    return [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $Port
}

function Expect-Error([scriptblock]$Action, [string]$Pattern) {
    try { & $Action } catch {
        if ($_.Exception.Message -like $Pattern) { return }
        throw
    }
    throw "Errore atteso: $Pattern"
}

Push-Location -LiteralPath $project
$foreign = New-TestListener
$foreignPort = $foreign.LocalEndpoint.Port
$probe = New-TestListener
$port = $probe.LocalEndpoint.Port
$probe.Stop()
if ($port -in @(8765,8766) -or $foreignPort -in @(8765,8766)) { throw 'Selezione porta di prova non valida.' }
$started = $false
try {
    Expect-Error { & $kit -Azione Avvia -TaskName $taskName -Port $foreignPort -SenzaTask:$SenzaTask } '*gia in ascolto*'
    Expect-Error { & $kit -Azione Arresta -TaskName $taskName -Port $foreignPort } '*senza avvio RC5 registrato*'
    if (-not (Test-Port $foreignPort)) { throw 'Listener estraneo terminato.' }
    Write-Host 'PASS porta estranea preservata e avvio duplicato rifiutato'

    foreach ($cycle in 1, 2) {
        & $kit -Azione Avvia -TaskName $taskName -Port $port -SenzaTask:$SenzaTask
        $started = $true
        $launch = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/v1/health" -TimeoutSec 5
        $version = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/v1/version" -TimeoutSec 5
        if ($health.status -ne 'ok' -or $version.version -ne '0.16.0rc5') { throw 'Healthcheck RC5 inatteso.' }
        $descendants = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object {
            $_.CommandLine -match ('--token\s+' + [regex]::Escape($launch.Token) + '(?=\s|$)')
        })
        if (-not $descendants -or ($descendants.ExecutablePath -inotcontains $python)) { throw 'Launcher della venv non osservato.' }
        if (-not @($descendants | Where-Object { $_.ExecutablePath -and $_.ExecutablePath -ine $python })) {
            throw 'Interprete base discendente non osservato.'
        }
        & $kit -Azione Stato -TaskName $taskName -Port $port
        Expect-Error { & $kit -Azione Importa209 -TaskName $taskName -Port $port } '*prima di importare*'
        Expect-Error { & (Join-Path $project 'WINDOWS\CARICA_TERRITORI_209.ps1') } '*copia e in uso*'
        & $kit -Azione Arresta -TaskName $taskName -Port $port
        $started = $false
        if ((Test-Port $port) -or (Test-Path -LiteralPath $state) -or -not (Test-Port $foreignPort)) {
            throw 'Stato incoerente dopo lo stop.'
        }
        if (@(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object {
            $_.CommandLine -match ('--token\s+' + [regex]::Escape($launch.Token) + '(?=\s|$)')
        })) { throw 'Discendente Python ancora attivo.' }
        if (-not $SenzaTask -and (Get-ScheduledTask -TaskPath '\' -TaskName $taskName -ErrorAction SilentlyContinue)) {
            throw 'Task di prova ancora registrato.'
        }
        Write-Host "PASS ciclo $cycle con healthcheck, launcher e interprete arrestati, porta libera e blocco import"
    }
} finally {
    if ($started -or (Test-Path -LiteralPath $state)) {
        & $kit -Azione Arresta -TaskName $taskName -Port $port
    }
    $foreign.Stop()
    Pop-Location
}
