param([Parameter(Mandatory=$true)][string]$Installer)
$ErrorActionPreference = 'Stop'
$file = (Resolve-Path -LiteralPath $Installer).Path
$signature = Get-AuthenticodeSignature -FilePath $file
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {
    throw 'La firma del ridistribuibile Visual C++ non risulta valida.'
}
$result = Start-Process -FilePath $file -ArgumentList '/install','/quiet','/norestart' -WindowStyle Hidden -Wait -PassThru
if ($result.ExitCode -eq 3010) { throw 'Il runtime richiede un riavvio a cura di un amministratore. Ripetere il setup dopo il riavvio.' }
if ($result.ExitCode -ne 0) { exit $result.ExitCode }
