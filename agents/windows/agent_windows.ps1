<#
.SYNOPSIS
  fit2goon Windows-agent (Sprint 6 Automation: Security en Modules)

.DESCRIPTION
  Gebruikt twee eigen modules:
    MonitorCollector.psm1  verzamelt de meting
    MonitorSecurity.psm1   ondertekent (RSA/SHA-256) en verstuurt via HTTPS

.EXAMPLE
  Eenmalig sleutel maken:
    powershell -ExecutionPolicy Bypass -File .\agent_windows.ps1 -GenKey
  Eén test-meting:
    powershell -ExecutionPolicy Bypass -File .\agent_windows.ps1 -Server https://192.168.88.246:5000 -Once
  Doorlopend:
    powershell -ExecutionPolicy Bypass -File .\agent_windows.ps1 -Server https://192.168.88.246:5000
#>
param(
    [string]$Server,
    [string]$KeyPath = (Join-Path $PSScriptRoot "agent_key.xml"),
    [int]$Interval = 30,
    [switch]$GenKey,
    [switch]$Once
)

Import-Module (Join-Path $PSScriptRoot "MonitorCollector.psm1") -Force
Import-Module (Join-Path $PSScriptRoot "MonitorSecurity.psm1") -Force

$LogFile = Join-Path $PSScriptRoot "agent_windows.log"
function Write-Log([string]$Level, [string]$Msg) {
    $line = "{0} {1} {2}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Level, $Msg
    Add-Content -Path $LogFile -Value $line
    Write-Host $line
}

if ($GenKey) {
    $pub = New-AgentKey -Path $KeyPath
    Write-Host "Private key opgeslagen in $KeyPath (alleen leesbaar voor jou, SYSTEM en Administrators, NOOIT delen)`n"
    Write-Host "Hostname om te registreren: $env:COMPUTERNAME`n"
    Write-Host "Publieke sleutel (kopieer de hele regel):"
    Write-Host $pub
    exit 0
}

if (-not $Server -or -not $Server.StartsWith("https://")) { throw "Geef -Server op met https://" }

$key = Get-AgentKey -Path $KeyPath
$hostname = $env:COMPUTERNAME
Write-Log "INFO" "Agent $hostname gestart, server=$Server interval=${Interval}s"

while ($true) {
    try {
        $data = Get-Metrics
        $resp = Send-SignedMetrics -Server $Server -Hostname $hostname -Data $data -Key $key
        Write-Log "INFO" ("Verstuurd (ondertekend, HTTPS): cpu={0}% mem={1}% disk={2}% -> {3} id={4} signature={5}" -f `
            $data.cpu_percent, $data.mem_percent, $data.disk_percent, $resp.status, $resp.measurement_id, $resp.signature)
    }
    catch {
        $detail = if ($_.ErrorDetails.Message) { $_.ErrorDetails.Message } else { $_.Exception.Message }
        Write-Log "ERROR" "Versturen mislukt: $detail"
    }
    if ($Once) { break }
    Start-Sleep -Seconds $Interval
}
