<#
.SYNOPSIS
    MonitorCollector - verzamelt systeeminformatie op Windows voor de fit2goon agent.

.DESCRIPTION
  Eigen PowerShell-module (Sprint 6 Automation).
  - Get-Metrics  geeft één complete meting als geordende hashtable

  Documentatie bekijken:  Get-Help Get-Metrics -Full
#>

$DefaultServices = @("W32Time", "WinRM", "Spooler", "Dnscache", "wuauserv", "MpsSvc")

function Get-ServiceStates {
    <#
    .SYNOPSIS
        Status van een lijst Windows-services.
    .PARAMETER Services
        Namen van de services.
    .OUTPUTS
        Lijst met @{ name = ..; status = .. }
    #>
    param([string[]]$Services = $DefaultServices)
    foreach ($s in $Services) {
        $obj = Get-Service -Name $s -ErrorAction SilentlyContinue
        @{ name = $s; status = $(if ($obj) { $obj.Status.ToString() } else { "not-found" }) }
    }
}

function Get-Metrics {
    <#
    .SYNOPSIS
        Verzamelt één meting: cpu, geheugen, disk, uptime, processen, users, netwerk, top-proces, services.
    .PARAMETER Services
        Services om te controleren.
    .OUTPUTS
        Geordende hashtable, klaar om als JSON te versturen.
    .EXAMPLE
        Get-Metrics | ConvertTo-Json
    #>
    param([string[]]$Services = $DefaultServices)

    $os   = Get-CimInstance Win32_OperatingSystem
    $cpu  = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
    $disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='C:'"

    $memTotalMB = [math]::Round($os.TotalVisibleMemorySize / 1024)
    $memFreeMB  = [math]::Round($os.FreePhysicalMemory / 1024)
    $memUsedMB  = $memTotalMB - $memFreeMB

    $ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -ne $null } |
           Select-Object -First 1).IPv4Address.IPAddress

    $net = Get-NetAdapterStatistics -ErrorAction SilentlyContinue |
           Measure-Object -Property SentBytes, ReceivedBytes -Sum
    $sentMB = [math]::Round(($net | Where-Object Property -eq "SentBytes").Sum / 1MB, 1)
    $recvMB = [math]::Round(($net | Where-Object Property -eq "ReceivedBytes").Sum / 1MB, 1)

    $users = @(Get-CimInstance Win32_Process -Filter "Name='explorer.exe'" |
               ForEach-Object { (Invoke-CimMethod -InputObject $_ -MethodName GetOwner).User } |
               Sort-Object -Unique).Count

    $top = Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 1
    $topText = "{0} ({1} MB)" -f $top.ProcessName, [math]::Round($top.WorkingSet64 / 1MB)

    return [ordered]@{
        hostname        = $env:COMPUTERNAME
        os              = "Windows"
        os_version      = "$($os.Caption) $($os.Version)"
        ip_address      = $ip
        cpu_percent     = [math]::Round([double]$cpu, 1)
        mem_percent     = [math]::Round($memUsedMB / $memTotalMB * 100, 1)
        mem_used_mb     = $memUsedMB
        mem_total_mb    = $memTotalMB
        disk_percent    = [math]::Round(($disk.Size - $disk.FreeSpace) / $disk.Size * 100, 1)
        disk_free_gb    = [math]::Round($disk.FreeSpace / 1GB, 1)
        uptime_seconds  = [int]((Get-Date) - $os.LastBootUpTime).TotalSeconds
        load_1min       = $null
        process_count   = (Get-Process).Count
        logged_in_users = $users
        net_sent_mb     = $sentMB
        net_recv_mb     = $recvMB
        top_process     = $topText
        services        = @(Get-ServiceStates -Services $Services)
    }
}

Export-ModuleMember -Function Get-Metrics, Get-ServiceStates
