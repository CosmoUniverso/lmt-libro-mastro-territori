# Installazione locale isolata di LMT. NON usare su C:\LMT in produzione.
param([string]$PythonPath)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
if (-not (Test-Path (Join-Path $root 'pyproject.toml'))) { throw 'Codice sorgente non trovato.' }
if ($root -ieq 'C:\LMT' -or $root.StartsWith('C:\LMT\', [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'Questo installer e solo per collaudo isolato: non installare in C:\LMT.'
}
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    if ($PythonPath) {
        $basePython = (Resolve-Path -LiteralPath $PythonPath).Path
        & $basePython -m venv '.venv'
    } else {
        if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Python Launcher non trovato: installa Python 3.12 x64.' }
        & py -3.12 -m venv '.venv'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Creazione ambiente virtuale fallita.' }
}
Write-Host '[1/3] Installazione dipendenze LMT e test (richiede Internet)...'
& $python -m pip install -e '.[dev]' tzdata
if ($LASTEXITCODE -ne 0) { throw 'Installazione dipendenze non riuscita.' }
$envFile = Join-Path $root '.env'
if (-not (Test-Path $envFile)) {
    Write-Host '[2/3] Creo .env di SVILUPPO con chiavi casuali (SQLite, solo localhost)...'
    function New-RandomKey {
        $bytes = New-Object byte[] 48
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        return -join ($bytes | ForEach-Object { $_.ToString('x2') })
    }
    $secret = New-RandomKey
    $tenant = New-RandomKey
    $lines = @(
        'ENVIRONMENT=development',
        ('SECRET_KEY=' + $secret),
        ('TENANT_CREDENTIAL_KEY=' + $tenant),
        'MULTI_TENANT_ENABLED=true',
        'DATABASE_URL=sqlite:///./data/legacy-unused.db',
        'CONTROL_DATABASE_URL=sqlite:///./data/control.db',
        'TENANT_DATABASE_BACKEND=sqlite',
        'DATA_ROOT=./data',
        'GENERATOR_ENABLED=false',
        'GENERATOR_PRIVATE_ROOT=./data/private-generator',
        'SESSION_HTTPS_ONLY=false',
        'ALLOWED_HOSTS=127.0.0.1,localhost',
        'AUTO_CREATE_SCHEMA=false',
        'APP_TIMEZONE=Europe/Rome'
    )
    $encoding = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($envFile, ($lines -join "`r`n") + "`r`n", $encoding)
} else {
    if (Select-String -Path $envFile -Pattern '^\s*ENVIRONMENT\s*=\s*(pilot|production)\s*$' -Quiet) {
        throw '.env indica pilot/production. Non usare il setup di sviluppo su questa installazione.'
    }
    Write-Host '[2/3] .env gia presente: non viene modificato.'
}
& $python scripts/check_test_config.py
if ($LASTEXITCODE -ne 0) { throw 'Configurazione test non isolata; inizializzazione annullata.' }
$state = Join-Path $root 'stato_ssh'
New-Item -ItemType Directory -Path $state -Force | Out-Null
$operation = [IO.File]::Open((Join-Path $state 'database-operation.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    New-Item -ItemType Directory -Force -Path (Join-Path $root 'data') | Out-Null
    Write-Host '[3/3] Inizializzazione database centrale di SVILUPPO...'
    & $python -m app.cli init-control-db
    if ($LASTEXITCODE -ne 0) { throw 'Inizializzazione database di sviluppo fallita.' }
    Write-Host 'Inserisci il nome del nuovo amministratore generale (o INVIO per saltare).'
    $username = ([string](Read-Host 'Nome utente amministratore')).Trim()
    if ($username) {
        & $python -m app.cli create-general-admin --username $username --if-exists-ok
        if ($LASTEXITCODE -eq 3) {
            Write-Warning 'Database inizializzato. Creazione amministratore annullata; puoi ripetere il setup.'
            exit 3
        }
        if ($LASTEXITCODE -ne 0) { throw 'Errore nella creazione dell amministratore. Verifica il messaggio precedente.' }
    } else {
        Write-Host 'Creazione amministratore saltata su richiesta.'
    }
} finally { $operation.Dispose() }
Write-Host ''
Write-Host 'INSTALLAZIONE LOCALE COMPLETATA. Avvia con AVVIA_LMT.cmd'
