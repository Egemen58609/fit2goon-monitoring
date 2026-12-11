<#
.SYNOPSIS
    MonitorSecurity - sleutelbeheer, digitale handtekening en veilig versturen voor de fit2goon Windows-agent.

.DESCRIPTION
  Eigen PowerShell-module (Sprint 6 Automation).
  - New-AgentKey               maakt een RSA-2048 sleutelpaar, private key alleen leesbaar voor jou, SYSTEM en Administrators
  - Get-AgentKey               laadt de private key
  - Get-AgentPublicKey         geeft de publieke sleutel (XML) om op de website te registreren
  - New-AgentSignature         ondertekent timestamp + nonce + body met RSA/SHA-256 (PKCS#1 v1.5)
  - Send-SignedMetrics         stuurt een meting ondertekend via HTTPS (TLS 1.2)
  - Install-ServerCertificate  zet het CA-certificaat (ca.crt) in de vertrouwde opslag van Windows

  Documentatie bekijken:  Get-Help Send-SignedMetrics -Full
#>

function New-AgentKey {
    <#
    .SYNOPSIS
        Maakt een nieuw RSA-2048 sleutelpaar voor deze agent.
    .PARAMETER Path
        Waar de private key (XML) wordt opgeslagen.
    .OUTPUTS
        De publieke sleutel als XML-tekst.
    .EXAMPLE
        New-AgentKey -Path C:\agent\agent_key.xml
    #>
    param([Parameter(Mandatory)][string]$Path)

    if (Test-Path $Path) { throw "$Path bestaat al. Verwijder hem eerst als je echt een nieuwe sleutel wilt." }
    $rsa = [System.Security.Cryptography.RSA]::Create(2048)
    Set-Content -Path $Path -Value $rsa.ToXmlString($true) -Encoding ASCII
    # rechten beperken: overerving uit, alleen huidige gebruiker, SYSTEM en Administrators
    icacls $Path /inheritance:r /grant:r "$($env:USERNAME):F" "SYSTEM:F" "*S-1-5-32-544:F" | Out-Null
    return $rsa.ToXmlString($false)
}

function Get-AgentKey {
    <#
    .SYNOPSIS
        Laadt de private key van de agent.
    .PARAMETER Path
        Pad naar agent_key.xml.
    .OUTPUTS
        System.Security.Cryptography.RSA
    #>
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path $Path)) { throw "Geen sleutel gevonden op $Path. Maak er eerst een met -GenKey." }
    $rsa = [System.Security.Cryptography.RSA]::Create()
    $rsa.FromXmlString((Get-Content -Path $Path -Raw))
    return $rsa
}

function Get-AgentPublicKey {
    <#
    .SYNOPSIS
        Geeft de publieke sleutel (RSAKeyValue-XML) die je op de website registreert.
    .PARAMETER Key
        De RSA-sleutel uit Get-AgentKey.
    #>
    param([Parameter(Mandatory)][System.Security.Cryptography.RSA]$Key)
    return $Key.ToXmlString($false)
}

function New-AgentSignature {
    <#
    .SYNOPSIS
        Ondertekent een bericht.
    .DESCRIPTION
      Ondertekend wordt: timestamp + "`n" + nonce + "`n" + body (bytes).
      Precies hetzelfde als de server controleert in agent_security.py.
    .PARAMETER Key
        RSA private key.
    .PARAMETER Timestamp
        Unix-tijd in seconden (als tekst).
    .PARAMETER Nonce
        Eenmalige willekeurige waarde.
    .PARAMETER Body
        De JSON-body als byte-array.
    .OUTPUTS
        Handtekening in base64.
    #>
    param(
        [Parameter(Mandatory)][System.Security.Cryptography.RSA]$Key,
        [Parameter(Mandatory)][string]$Timestamp,
        [Parameter(Mandatory)][string]$Nonce,
        [Parameter(Mandatory)][byte[]]$Body
    )
    $prefix = [System.Text.Encoding]::UTF8.GetBytes("$Timestamp`n$Nonce`n")
    $msg = New-Object byte[] ($prefix.Length + $Body.Length)
    [Array]::Copy($prefix, 0, $msg, 0, $prefix.Length)
    [Array]::Copy($Body, 0, $msg, $prefix.Length, $Body.Length)
    $sig = $Key.SignData($msg, [System.Security.Cryptography.HashAlgorithmName]::SHA256,
                         [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
    return [Convert]::ToBase64String($sig)
}

function New-Nonce {
    <#
    .SYNOPSIS
        Maakt een willekeurige nonce (24 tekens, URL-veilig base64) met een cryptografische random generator.
    #>
    $bytes = New-Object byte[] 18
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_')
}

function Send-SignedMetrics {
    <#
    .SYNOPSIS
        Stuurt een meting ondertekend en versleuteld (HTTPS) naar de server.
    .PARAMETER Server
        Basis-URL, bijv. https://192.168.88.246:5000
    .PARAMETER Hostname
        Naam van deze agent zoals geregistreerd op de server.
    .PARAMETER Data
        Hashtable met de meting (uit Get-Metrics).
    .PARAMETER Key
        RSA private key (uit Get-AgentKey).
    .OUTPUTS
        Het antwoord van de server (status, measurement_id, signature).
    .EXAMPLE
        Send-SignedMetrics -Server https://192.168.88.246:5000 -Hostname LAPTOP-SEBAS -Data $d -Key $k
    #>
    param(
        [Parameter(Mandatory)][string]$Server,
        [Parameter(Mandatory)][string]$Hostname,
        [Parameter(Mandatory)]$Data,
        [Parameter(Mandatory)][System.Security.Cryptography.RSA]$Key
    )
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

    $json  = $Data | ConvertTo-Json -Depth 4 -Compress
    $body  = [System.Text.Encoding]::UTF8.GetBytes($json)
    $ts    = [string][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $nonce = New-Nonce
    $headers = @{
        "X-Agent"     = $Hostname
        "X-Timestamp" = $ts
        "X-Nonce"     = $nonce
        "X-Signature" = (New-AgentSignature -Key $Key -Timestamp $ts -Nonce $nonce -Body $body)
    }
    return Invoke-RestMethod -Uri ($Server.TrimEnd("/") + "/api/metrics") -Method Post `
        -Body $body -ContentType "application/json" -Headers $headers -TimeoutSec 10
}

function Install-ServerCertificate {
    <#
    .SYNOPSIS
        Voegt ca.crt (de eigen CA van de monitoring server) toe aan de vertrouwde basiscertificaten van deze computer (als Administrator draaien).
    .DESCRIPTION
      Daarna vertrouwt Windows de HTTPS-verbinding met de monitoring server,
      want het servercertificaat is door deze CA ondertekend. De agent schakelt de certificaatcontrole dus nooit uit.
    .PARAMETER Path
        Pad naar ca.crt.
    #>
    param([Parameter(Mandatory)][string]$Path)
    Import-Certificate -FilePath $Path -CertStoreLocation Cert:\LocalMachine\Root
}

Export-ModuleMember -Function New-AgentKey, Get-AgentKey, Get-AgentPublicKey, New-AgentSignature, `
    New-Nonce, Send-SignedMetrics, Install-ServerCertificate
