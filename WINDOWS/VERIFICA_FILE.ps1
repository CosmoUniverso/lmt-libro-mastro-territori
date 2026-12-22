$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$manifest = Join-Path $root 'RELEASE_MANIFEST.json'
if (-not (Test-Path $manifest)) { throw 'Manifest SHA-256 mancante' }
$payload = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
if ($payload.version -ne '0.16.0rc8.post1' -or -not $payload.files -or
    @($payload.files).Count -ne $payload.file_count_excluding_manifest) { throw 'Manifest RC8.1 non valido.' }
$count = 0
foreach ($entry in $payload.files) {
    $relative = $entry.path
    if (-not $relative -or $relative -match '[:\\]|^/|(^|/)\.\.?(/|$)') { throw 'Nome file manifest non valido.' }
    $file = Join-Path $root ($relative.Replace('/','\'))
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "File mancante: $relative" }
    $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -cne $entry.sha256 -or (Get-Item -LiteralPath $file).Length -ne $entry.bytes) { throw "SHA-256 o dimensione non validi: $relative" }
    $count++
}
Write-Host "OK: $count file verificati con SHA-256"
