# Launch a normal Chrome with remote debugging for P'sCUBE Cloudflare unlock.
# Usage:
#   .\scripts\start_chrome_cf_debug.ps1
#   then: python scripts/unlock_pscube_cf.py --shop super_dome_shinhorikawa --cdp http://127.0.0.1:9222
param(
    [int]$Port = 9222,
    [string]$UserDataDir = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($UserDataDir)) {
    $UserDataDir = Join-Path $ProjectRoot "data\chrome_cf_profile"
}
New-Item -ItemType Directory -Force -Path $UserDataDir | Out-Null

$chromeCandidates = @(
    "${env:ProgramFiles}\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
)
$chrome = $chromeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) {
    Write-Error "chrome.exe not found"
    exit 1
}

Write-Host "Starting Chrome remote debugging on port $Port"
Write-Host "Profile: $UserDataDir"
Write-Host "1) In Chrome, open p-town shop jackpot and complete Cloudflare if shown."
Write-Host "2) Run: python scripts/unlock_pscube_cf.py --cdp http://127.0.0.1:$Port --shop super_dome_shinhorikawa"

Start-Process -FilePath $chrome -ArgumentList @(
    "--remote-debugging-port=$Port",
    "--user-data-dir=$UserDataDir",
    "--no-first-run",
    "--no-default-browser-check",
    "https://p-town.dmm.com/"
)
