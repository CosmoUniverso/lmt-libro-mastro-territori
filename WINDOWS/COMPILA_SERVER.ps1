param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$csc = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) { throw 'Compilatore Microsoft .NET Framework x64 non disponibile.' }
$source = Join-Path $PSScriptRoot 'LMT_Server.cs'
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
& $csc /nologo /target:winexe /platform:x64 /optimize+ /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.ServiceProcess.dll "/out:$target" $source
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Get-AuthenticodeSignature -FilePath $target | Select-Object Status, StatusMessage
