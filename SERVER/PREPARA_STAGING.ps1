# Prepara SOLTANTO una release separata: non modifica C:\LMT, servizi o database.
[CmdletBinding()]
param([string]$Destination = 'C:\LMT_STAGING\v0.16.0rc4')
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path.TrimEnd('\')
$dest = [System.IO.Path]::GetFullPath($Destination).TrimEnd('\')
if ($dest -ieq 'C:\LMT' -or $dest.StartsWith('C:\LMT\', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Staging proibito dentro C:\LMT (dati operativi).'
}
if ($dest -ieq $source -or $dest.StartsWith(($source + '\'), [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Staging non consentito dentro i sorgenti originali.'
}
if (Test-Path -LiteralPath $dest) {
    throw 'Destinazione gia presente: non verra sovrascritta.'
}
if (-not (Test-Path (Join-Path $source 'pyproject.toml'))) { throw 'Sorgenti LMT mancanti.' }
if (Test-Path (Join-Path $source '.env')) {
    throw 'Non avviare lo staging da una cartella che contiene .env operativo.'
}
$exe = $null
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) {
    & py -3.12 --version
    if ($LASTEXITCODE -eq 0) { $exe = 'py' }
}
if (-not $exe) {
    $candidate = 'C:\Program Files\Python312\python.exe'
    if (Test-Path $candidate) { $exe = $candidate }
}
if (-not $exe) { throw 'Python 3.12 non trovato.' }
New-Item -ItemType Directory -Path $dest -Force | Out-Null
foreach ($entry in (Get-ChildItem -LiteralPath $source -Force)) {
    if ($entry.Name -in @('.git', '.venv', '.env', 'data', 'stato_ssh', '.pytest_cache', '__pycache__')) { continue }
    Copy-Item -LiteralPath $entry.FullName -Destination $dest -Recurse -Force
}
Set-Location $dest
if ($exe -eq 'py') {
    & py -3.12 -m venv .venv
} else {
    & $exe -m venv .venv
}
if ($LASTEXITCODE -ne 0) { throw 'Creazione ambiente isolato fallita.' }
$python = Join-Path $dest '.venv\Scripts\python.exe'
& $python -m pip install -e '.[dev]' tzdata
if ($LASTEXITCODE -ne 0) { throw 'Installazione dipendenze fallita; C:\LMT non e stato toccato.' }
& (Join-Path $dest 'WINDOWS\ESEGUI_TEST.ps1')
if ($LASTEXITCODE -ne 0) { throw 'Test falliti: non distribuire sul server.' }
Copy-Item -LiteralPath (Join-Path $dest 'LMT_TEST_WINDOWS_RC4.txt') -Destination (Join-Path $dest 'TEST_STAGING.txt')
Write-Host ('STAGING PRONTO: ' + $dest)
Write-Host 'ATTENZIONE: nessuna migrazione o servizio operativo e stato modificato.'
