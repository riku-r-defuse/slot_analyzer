# Ensure Chrome remote-debugging for P'sCUBE CDP listing is up.
# Idempotent: reuses an already-open debug Chrome.
#
# Usage:
#   .\scripts\ensure_pscube_cdp.ps1
#   .\scripts\ensure_pscube_cdp.ps1 -Port 9222
param(
    [int]$Port = 9222,
    [string]$UserDataDir = ""
)

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($UserDataDir)) {
    $UserDataDir = Join-Path $ProjectRoot "data\chrome_cf_profile"
}
New-Item -ItemType Directory -Force -Path $UserDataDir | Out-Null

$cdpUrl = "http://127.0.0.1:$Port"
function Test-CdpUp {
    try {
        $resp = Invoke-WebRequest -Uri "$cdpUrl/json/version" -UseBasicParsing -TimeoutSec 2
        return ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 300)
    }
    catch {
        return $false
    }
}

if (Test-CdpUp) {
    Write-Host "pscube CDP already up: $cdpUrl"
    exit 0
}

$chromeCandidates = @(
    "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
)
$chrome = $chromeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) {
    Write-Error "chrome.exe not found; cannot start pscube CDP"
    exit 1
}

Write-Host "Starting Chrome CDP on $Port (profile=$UserDataDir)"
Start-Process -FilePath $chrome -ArgumentList @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$UserDataDir",
    "--no-first-run",
    "--no-default-browser-check",
    "https://p-town.dmm.com/"
)

$deadline = (Get-Date).AddSeconds(30)
while ((Get-Date) -lt $deadline) {
    if (Test-CdpUp) {
        Write-Host "pscube CDP ready: $cdpUrl"
        $env:PSCUBE_CDP_URL = $cdpUrl
        exit 0
    }
    Start-Sleep -Seconds 1
}

Write-Error "pscube CDP did not become ready within 30s: $cdpUrl"
exit 1
