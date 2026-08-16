# Open firewall for mitmproxy - MUST run as Administrator
# Right-click PowerShell -> Run as administrator

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host "ERROR: Run PowerShell as Administrator" -ForegroundColor Red
    Write-Host "Right-click PowerShell -> Run as administrator" -ForegroundColor Yellow
    Write-Host "Then run: .\scripts\open_mitm_firewall.ps1"
    exit 1
}

$ruleName = "mitmproxy-8080"
netsh advfirewall firewall delete rule name="$ruleName" 2>$null | Out-Null
netsh advfirewall firewall add rule name="$ruleName" dir=in action=allow protocol=TCP localport=8080
Write-Host "Firewall rule added for TCP 8080" -ForegroundColor Green
Write-Host "Retry on iPhone Safari: http://mitm.it"
