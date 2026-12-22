$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Ambiente mancante. Esegui INSTALLA_E_CONFIGURA.cmd.' }
$log = Join-Path $root 'LMT_TEST_WINDOWS_RC5.txt'
$capture = Join-Path $root ('stato_ssh\test-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $capture -Force | Out-Null
$stdout = Join-Path $capture 'stdout.txt'
$stderr = Join-Path $capture 'stderr.txt'
$env:PYTHONIOENCODING = 'utf-8'

function Invoke-LoggedPython([string]$Arguments) {
    Add-Content -LiteralPath $log -Value ([Environment]::NewLine + '>>> ' + $Arguments) -Encoding UTF8
    $process = Start-Process -FilePath $python -ArgumentList $Arguments -WorkingDirectory $root `
        -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -Wait -PassThru
    foreach ($stream in @($stdout, $stderr)) {
        Add-Content -LiteralPath $log -Value (Split-Path -Leaf $stream) -Encoding UTF8
        $lines = @()
        Get-Content -LiteralPath $stream -Encoding UTF8 | Tee-Object -Variable lines | Out-Host
        if ($lines) { Add-Content -LiteralPath $log -Value $lines -Encoding UTF8 }
    }
    Add-Content -LiteralPath $log -Value ("Exit code: " + $process.ExitCode) -Encoding UTF8
    return $process.ExitCode
}

Set-Content -LiteralPath $log -Value 'Esecuzione suite LMT RC5 - Windows' -Encoding UTF8
try {
    foreach ($arguments in @('scripts/run_isolated_tests.py', '-m alembic heads', '-m app.cli version')) {
        $code = Invoke-LoggedPython $arguments
        if ($code -ne 0) {
            Write-Host "Verifica fallita (codice $code). Vedi $log"
            exit $code
        }
    }
} finally {
    foreach ($stream in @($stdout, $stderr)) {
        if (Test-Path -LiteralPath $stream) { Remove-Item -LiteralPath $stream }
    }
    Remove-Item -LiteralPath $capture
}
