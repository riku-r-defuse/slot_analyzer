# Launch net-update cadence probe for same-day list data.
# Example:
#   .\scripts\run_cadence_probe.ps1
#   .\scripts\run_cadence_probe.ps1 -Start "10:00" -End "16:00" -IntervalMinutes 5
param(
    [string]$Shop = "super_dome_shinhorikawa",
    [string]$Start = "10:00",
    [string]$End = "16:00",
    [double]$IntervalMinutes = 5,
    [int]$MaxModels = 0
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$pythonArgs = @(
    "scripts/probe_net_update_cadence.py",
    "--shop", $Shop,
    "--start", $Start,
    "--end", $End,
    "--interval-minutes", "$IntervalMinutes"
)
if ($MaxModels -gt 0) {
    $pythonArgs += @("--max-models", "$MaxModels")
}

Write-Host "Starting cadence probe..." -ForegroundColor Cyan
Write-Host "  shop=$Shop start=$Start end=$End interval=${IntervalMinutes}m"
# Keep awake while probe runs (requires AC power usually).
try {
    powercfg /change standby-timeout-ac 0 | Out-Null
    powercfg /change monitor-timeout-ac 30 | Out-Null
} catch {
    Write-Host "Could not adjust power settings (continuing anyway)" -ForegroundColor Yellow
}

python @pythonArgs
exit $LASTEXITCODE
