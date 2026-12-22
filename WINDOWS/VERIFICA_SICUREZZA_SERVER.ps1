# LMT v0.16.0a3 - Audit di sola lettura su Windows PowerShell 5.1
# Non legge valori delle chiavi segrete, non apre porte, non modifica servizi.
[CmdletBinding()]
param(
    [string]$LmtRoot = 'C:\LMT',
    [string]$ReportPath = ''
)
$ErrorActionPreference = 'Continue'
$check = New-Object System.Collections.Generic.List[object]
function Add-Check([string]$Area,[string]$Name,[string]$State,[string]$Detail) {
    $check.Add([pscustomobject]@{area=$Area; controllo=$Name; esito=$State; dettaglio=$Detail})
}
function Try-Check([string]$Area,[string]$Name,[scriptblock]$Block) {
    try { & $Block } catch { Add-Check $Area $Name 'DA_VERIFICARE' $_.Exception.GetType().Name }
}

Try-Check 'sistema' 'Versione Windows / supporto' {
    $os = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop
    $caption = [string]$os.Caption
    Add-Check 'sistema' 'Sistema operativo' 'INFO' "$caption (build $($os.BuildNumber))"
    if ($caption -match 'Windows 10' -and $os.BuildNumber -eq '19045') {
        Add-Check 'sistema' 'Supporto Windows 10 / ESU' 'CRITICO_DA_VERIFICARE' 'Windows 10 22H2 e fuori supporto ordinario; verificare iscrizione ESU e patch correnti, o migrare a sistema supportato.'
    } elseif ($caption -match 'Windows 10') {
        Add-Check 'sistema' 'Supporto Windows 10' 'DA_VERIFICARE' 'Verificare specifica edizione, ciclo di supporto e security updates.'
    } else {
        Add-Check 'sistema' 'Supporto OS' 'DA_VERIFICARE' 'Verificare bollettini aggiornamenti della specifica edizione.'
    }
    $hotfix = Get-HotFix -ErrorAction SilentlyContinue | Sort-Object InstalledOn -Descending | Select-Object -First 1
    if ($hotfix) { Add-Check 'sistema' 'Ultimo hotfix visibile' 'INFO' "$($hotfix.HotFixID), installato il $($hotfix.InstalledOn) (non dimostra copertura ESU)" }
}
Try-Check 'protezione' 'Microsoft Defender' {
    $mp = Get-MpComputerStatus -ErrorAction Stop
    if ($mp.RealTimeProtectionEnabled -and $mp.AntivirusEnabled) {
        Add-Check 'protezione' 'Antivirus e tempo reale' 'OK' 'Defender antivirus e realtime dichiarati attivi.'
    } else {
        Add-Check 'protezione' 'Antivirus e tempo reale' 'ATTENZIONE' 'Defender antivirus o realtime non attivi; verificare eventuale altro antivirus gestito.'
    }
    Add-Check 'protezione' 'Firme antivirus' 'INFO' "Ultimo aggiornamento $($mp.AntivirusSignatureLastUpdated)"
}
Try-Check 'protezione' 'BitLocker' {
    $vol = Get-BitLockerVolume -MountPoint $env:SystemDrive -ErrorAction Stop
    if ($vol.ProtectionStatus -eq 'On') {
        Add-Check 'protezione' 'Cifratura disco di sistema' 'OK' 'BitLocker ProtectionStatus On; verificare gestione e custodia recovery key.'
    } else {
        Add-Check 'protezione' 'Cifratura disco di sistema' 'ATTENZIONE' 'Protezione BitLocker non attiva o sospesa; non considerare i backup cifrati automaticamente.'
    }
}
Try-Check 'rete' 'Firewall profili' {
    foreach ($prof in (Get-NetFirewallProfile -ErrorAction Stop)) {
        Add-Check 'rete' "Firewall profilo $($prof.Name)" $(if ($prof.Enabled) { 'OK' } else { 'ATTENZIONE' }) "Enabled=$($prof.Enabled), DefaultInboundAction=$($prof.DefaultInboundAction)"
    }
}
Try-Check 'rete' 'Listener applicativi' {
    $listen = Get-NetTCPConnection -State Listen -ErrorAction Stop |
        Where-Object { $_.LocalPort -in @(22,80,443,5432,8000,8765) }
    foreach ($item in $listen) {
        $addr = [string]$item.LocalAddress
        $unsafe = ($item.LocalPort -in @(5432,8000,8765)) -and
            ($addr -notin @('127.0.0.1','::1'))
        Add-Check 'rete' "TCP $($item.LocalPort)" $(if ($unsafe) { 'ATTENZIONE' } else { 'INFO' }) "Ascolto su $addr; verificare firewall e destinatari autorizzati."
    }
    if (-not ($listen | Where-Object { $_.LocalPort -eq 443 })) {
        Add-Check 'rete' 'HTTPS porta 443' 'ATTENZIONE' 'Nessun listener HTTPS locale individuato.'
    }
    if (-not ($listen | Where-Object { $_.LocalPort -eq 8000 })) {
        Add-Check 'rete' 'Backend porta 8000' 'ATTENZIONE' 'Nessun listener: LMT potrebbe essere arrestato.'
    }
}
Try-Check 'servizi' 'Stato servizi' {
    foreach ($name in @('postgresql-lmt-17','sshd','tailscaled')) {
        $svc = Get-Service -Name $name -ErrorAction SilentlyContinue
        if ($svc) {
            Add-Check 'servizi' $name $(if ($svc.Status -eq 'Running') { 'OK' } else { 'ATTENZIONE' }) "Stato=$($svc.Status), avvio=$($svc.StartType)"
        } else { Add-Check 'servizi' $name 'DA_VERIFICARE' 'Servizio non trovato con questo nome.' }
    }
    foreach ($name in @('LMT Caddy','LMT Application','LMT Server')) {
        $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        if ($task) { Add-Check 'servizi' $name $(if ($task.State -eq 'Running') { 'OK' } else { 'ATTENZIONE' }) "Task Scheduler: $($task.State)" }
    }
}
Try-Check 'configurazione' 'Ambiente e Caddy' {
    $envPath = Join-Path $LmtRoot 'app\.env'
    if (-not (Test-Path $envPath)) { $envPath = Join-Path $LmtRoot '.env' }
    if (Test-Path $envPath) {
        # Legge SOLTANTO i nomi delle impostazioni: non estrae il valore di password/token.
        $keys = @('ENVIRONMENT','SESSION_HTTPS_ONLY','ALLOWED_HOSTS','AUTO_CREATE_SCHEMA','GENERATOR_ENABLED','PUBLIC_SHARE_LINKS_ENABLED')
        $allowed = @{}
        foreach ($line in (Get-Content -LiteralPath $envPath -ErrorAction Stop)) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
                if ($keys -contains $Matches[1]) { $allowed[$Matches[1]] = $Matches[2].Trim('"',"'") }
            }
        }
        foreach ($name in $keys) {
            $value = $allowed[$name]
            if ($name -eq 'ALLOWED_HOSTS') {
                Add-Check 'configurazione' $name $(if ([string]::IsNullOrWhiteSpace($value) -or $value.Contains('*')) {'ATTENZIONE'} else {'OK'}) 'Verificata whitelist host; valori deliberatamente omessi dal report.'
            } else {
                if ($null -eq $value) { Add-Check 'configurazione' $name 'DA_VERIFICARE' 'Variabile non definita nel file; potrebbe usare default applicativo.' }
                elseif (($name -eq 'SESSION_HTTPS_ONLY' -and $value -ne 'true') -or
                        ($name -eq 'AUTO_CREATE_SCHEMA' -and $value -ne 'false') -or
                        ($name -eq 'GENERATOR_ENABLED' -and $value -ne 'false') -or
                        ($name -eq 'PUBLIC_SHARE_LINKS_ENABLED' -and $value -ne 'false')) {
                    Add-Check 'configurazione' $name 'ATTENZIONE' "Valore impostato: $value"
                } else { Add-Check 'configurazione' $name 'INFO' "Valore impostato: $value" }
            }
        }
    } else { Add-Check 'configurazione' 'File .env' 'DA_VERIFICARE' 'Nessun file .env individuato nei percorsi standard C:\LMT.' }
    $caddy = Join-Path $LmtRoot 'caddy\Caddyfile'
    if (Test-Path $caddy) {
        $text = Get-Content -LiteralPath $caddy -Raw -ErrorAction Stop
        $addresses = [regex]::Matches($text,'https://(\d{1,3}(?:\.\d{1,3}){3})') | ForEach-Object { $_.Groups[1].Value }
        if ($addresses.Count -gt 0) {
            $local = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty IPAddress
            foreach ($addr in $addresses) {
                Add-Check 'configurazione' 'IP Caddy HTTPS' $(if ($local -contains $addr) {'OK'} else {'ATTENZIONE'}) "Caddy fa riferimento a $addr; verificare IP LAN riservato."
            }
        } else { Add-Check 'configurazione' 'Caddyfile' 'DA_VERIFICARE' 'Verificare manualmente nome host, TLS e upstream (nessun indirizzo IP HTTPS esplicito).' }
    }
}
Try-Check 'filesystem' 'Permessi cartelle' {
    foreach ($sub in @('secrets','private','postgres-data','data','backups')) {
        $target = Join-Path $LmtRoot $sub
        if (-not (Test-Path $target)) { continue }
        $acl = Get-Acl -LiteralPath $target -ErrorAction Stop
        $broad = @()
        foreach ($ace in $acl.Access) {
            try { $sid = $ace.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value }
            catch { continue }
            if ($sid -in @('S-1-1-0','S-1-5-11','S-1-5-32-545') -and $ace.AccessControlType -eq 'Allow') {
                $broad += $sid
            }
        }
        Add-Check 'filesystem' "Permessi $sub" $(if ($broad.Count -gt 0) {'ATTENZIONE'} else {'DA_VERIFICARE'}) $(if ($broad.Count -gt 0) {'ACL con gruppo ampio, controllare i permessi effettivi ed ereditarietà.'} else {'Nessuna ACE Allow per gruppi comuni rilevata; controllare anche account e ACL ereditate.'})
    }
}
Try-Check 'backup' 'Presenza backup' {
    $path = Join-Path $LmtRoot 'backups'
    if (Test-Path $path) {
        $files = @(Get-ChildItem -LiteralPath $path -File -Recurse -ErrorAction Stop)
        Add-Check 'backup' 'File backup locali' $(if ($files.Count -gt 0) { 'DA_VERIFICARE' } else { 'ATTENZIONE' }) "$($files.Count) file rilevati. Presenza NON dimostra backup cifrato, copia offline o ripristinabilità."
    } else { Add-Check 'backup' 'Cartella backup' 'ATTENZIONE' 'Percorso backup non trovato; verificare repository esterno.' }
}

if ([string]::IsNullOrWhiteSpace($ReportPath)) {
    $ReportPath = Join-Path $env:USERPROFILE ("LMT_SICUREZZA_DIAGNOSTICA_{0}.json" -f (Get-Date -Format 'yyyyMMdd_HHmmss'))
}
$payload = [ordered]@{
    report='LMT server preflight read-only';
    generated_at=(Get-Date).ToString('o');
    warning='Questo report non certifica conformita GDPR e non sostituisce penetration test o verifica ESU.';
    checks=$check.ToArray()
}
$payload | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
Write-Host "Audit completato. Risultati in: $ReportPath"
$check | Group-Object esito | Select-Object Name,Count | Format-Table -AutoSize
Write-Host 'Nessuna impostazione o servizio e stato modificato.'
