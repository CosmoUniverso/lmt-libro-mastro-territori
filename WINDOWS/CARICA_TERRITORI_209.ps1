# Importa il materiale originale nella congregazione selezionata, a server fermo.
param([string]$Congregation, [switch]$CollaudoIsolato)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Ambiente Python mancante.' }

$state = Join-Path $root 'stato_ssh'
New-Item -ItemType Directory -Path $state -Force | Out-Null
try {
    $operation = [IO.File]::Open((Join-Path $state 'database-operation.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
} catch { throw 'La copia e in uso. Arresta LMT e riprova.' }
try {
    $configuration = & $python -m app.cli doctor
    if ($LASTEXITCODE -ne 0) { throw 'Diagnostica non riuscita. Verifica la configurazione prima di importare.' }
    $report = ($configuration | Out-String) | ConvertFrom-Json
    $cliArgs = @('-m', 'app.cli')
    if ($report.multi_tenant_enabled) {
        $slugs = @($report.congregations | Where-Object { $_.status -eq 'active' } | ForEach-Object { $_.slug })
        if (-not $slugs) { throw 'Nessuna congregazione attiva. Creala nel pannello prima di procedere.' }
        Write-Host "Congregazioni disponibili: $($slugs -join ', ')"
        if (-not $Congregation) { $Congregation = ([string](Read-Host 'Slug congregazione')).Trim() }
        if ($Congregation -cnotmatch '^[a-z0-9]+(-[a-z0-9]+)*$' -or $Congregation -cnotin $slugs) {
            throw 'Seleziona uno slug attivo tra quelli elencati.'
        }
        if ($CollaudoIsolato) {
            & $python scripts/check_test_config.py --congregation $Congregation
            if ($LASTEXITCODE -ne 0) { throw 'Database della congregazione non isolato.' }
        }
        $cliArgs += @('--congregation', $Congregation)
        $null = & $python @cliArgs doctor
        if ($LASTEXITCODE -ne 0) { throw 'Database locale della congregazione non disponibile.' }
    } elseif ($Congregation -or $CollaudoIsolato) { throw 'Slug valido solo in un ambiente multi-congregazione.' }

    if (-not (Test-Path -LiteralPath (Join-Path $root 'DATI_TERRITORI\Territori_Stamperia_OK.pdf'))) {
        throw 'PDF originale non presente nel pacchetto locale.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $root 'DATI_TERRITORI\Territori_Stamperia_209_Excel.xlsx'))) {
        throw 'Excel originale non presente nel pacchetto locale.'
    }
    Write-Host 'Importazione di 209 territori. I dati esistenti vengono preservati.'
    $actor = ([string](Read-Host 'Username amministratore locale della congregazione')).Trim()
    if ($actor -notmatch '^[A-Za-z0-9_.-]{1,100}$') { throw 'Username amministratore non valido.' }
    $confirmation = ([string](Read-Host 'Per importare digita IMPORTA-209')).Trim()
    if ($confirmation -cne 'IMPORTA-209') { throw 'Importazione annullata.' }
    & $python @cliArgs catalog seed-bundled --actor $actor --confirm IMPORTA-209
    if ($LASTEXITCODE -ne 0) { throw 'Importazione fallita. Verifica il rapporto del comando.' }
    Write-Host 'Importazione verificata. Le zone restano da assegnare manualmente.'
} finally { $operation.Dispose() }
