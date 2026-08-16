# オメガ寺町 pscube_uid 取得の PC 側ワンショット起動
# Usage: .\scripts\run_omega_pscube_capture.ps1
param(
    [switch]$OpenFirewall
)

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$mitmArgs = @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", (Join-Path $PSScriptRoot "start_mitm_capture.ps1"),
    "-Shop", "omega"
)
if ($OpenFirewall) { $mitmArgs += "-OpenFirewall" }

Write-Host "Starting mitmweb (omega)..." -ForegroundColor Cyan
Start-Process powershell.exe -ArgumentList $mitmArgs

Start-Sleep -Seconds 5

Write-Host "Starting UID poll + auto-activate..." -ForegroundColor Cyan
Start-Process powershell.exe -ArgumentList @(
    "-NoProfile",
    "-Command",
    "Set-Location '$ProjectRoot'; `$env:PYTHONPATH='src'; python scripts/poll_omega_pscube_uid.py"
)

Write-Host ""
Write-Host "See: scripts/OMEGA_スマホだけやること.txt" -ForegroundColor Green
Write-Host "Log: data/logs/omega_pscube_poll.log" -ForegroundColor Green
Write-Host "mitm: http://127.0.0.1:8081" -ForegroundColor Green
