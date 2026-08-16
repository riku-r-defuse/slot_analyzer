# Serve mitmproxy iOS profile for Safari download (proxy OFF on iPhone)
# Usage: .\scripts\start_cert_server.ps1
# iPhone Safari: http://192.168.11.6:8765/mitmproxy-iphone.mobileconfig

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Profile = Join-Path $env:USERPROFILE "OneDrive\デスクトップ\mitmproxy-iphone.mobileconfig"
if (-not (Test-Path $Profile)) {
    python (Join-Path $ProjectRoot "scripts\make_mitm_ios_profile.py")
}

$ip = (Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.PrefixOrigin -ne "WellKnown" } |
    Select-Object -First 1).IPAddress

Write-Host ""
Write-Host "=== iPhone: proxy OFF ===" -ForegroundColor Yellow
Write-Host "Open Safari and go to:" -ForegroundColor Green
Write-Host "  http://${ip}:8765/mitmproxy-iphone.mobileconfig" -ForegroundColor Cyan
Write-Host ""
Write-Host "Then: Install profile -> Certificate Trust ON -> proxy ON" -ForegroundColor Green
Write-Host "Stop server: Ctrl+C" -ForegroundColor DarkGray
Write-Host ""

Set-Location (Split-Path $Profile)
python -m http.server 8765
