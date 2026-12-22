param([ValidateRange(1024,65535)][int]$Port = 8768)
$ErrorActionPreference = 'Stop'
if ($Port -in @(8765,8766)) { throw 'Le porte 8765 e 8766 sono riservate alle versioni precedenti.' }
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Ambiente mancante. Esegui prima INSTALLA_E_CONFIGURA.cmd.' }
if (-not (Test-Path -LiteralPath (Join-Path $root '.env'))) { throw '.env assente. Esegui prima INSTALLA_E_CONFIGURA.cmd.' }
& $python scripts/check_test_config.py
if ($LASTEXITCODE -ne 0) { throw 'Configurazione test non isolata.' }
Write-Host 'LMT v0.16.0rc8 - collaudo locale'
Write-Host "Browser: http://127.0.0.1:$Port/login"
Write-Host 'Per interrompere: Ctrl+C'
& $python kit_ssh/serve_local.py --port $Port
exit $LASTEXITCODE
