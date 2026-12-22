# Read-only, nessun .env/credenziale nel report.
[CmdletBinding()]
param([string]$LmtRoot = 'C:\LMT')
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot '..\WINDOWS\VERIFICA_SICUREZZA_SERVER.ps1'
if (-not (Test-Path $script)) { throw 'Audit sicurezza mancante.' }
& $script -LmtRoot $LmtRoot
Write-Host 'Controllare inoltre il backup PostgreSQL verificato e una prova di restore.'
