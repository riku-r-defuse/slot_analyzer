# Tomorrow cadence probes: King, F-1, Amuse (PAPIMO).
# Stagger starts by 3 minutes to reduce simultaneous load.
param(
    [string]$Start = "10:00",
    [string]$End = "21:00",
    [double]$IntervalMinutes = 5,
    [int]$StaggerMinutes = 3
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $ProjectRoot "data\probes"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$shops = @(
    "king_kawaramachi",
    "f1_kyoto_kawaramachi",
    "amuse_kawaramachi_marutamachi"
)

Write-Host "Cadence batch: $($shops -join ', ')" -ForegroundColor Cyan
Write-Host "  start=$Start end=$End interval=${IntervalMinutes}m stagger=${StaggerMinutes}m"

try {
    powercfg /change standby-timeout-ac 0 | Out-Null
    powercfg /change monitor-timeout-ac 30 | Out-Null
} catch {
    Write-Host "Could not adjust power settings (continuing anyway)" -ForegroundColor Yellow
}

$delay = 0
foreach ($shop in $shops) {
    $shopStart = $Start
    if ($delay -gt 0) {
        $base = [datetime]::ParseExact($Start, "HH:mm", $null)
        $shopStart = $base.AddMinutes($delay).ToString("HH:mm")
    }
    $out = Join-Path $LogDir "cadence_${shop}_stdout.log"
    $err = Join-Path $LogDir "cadence_${shop}_stderr.log"
    $args = @(
        "scripts/probe_net_update_cadence.py",
        "--shop", $shop,
        "--start", $shopStart,
        "--end", $End,
        "--interval-minutes", "$IntervalMinutes"
    )
    $p = Start-Process -FilePath "python" -ArgumentList $args `
        -WorkingDirectory $ProjectRoot -WindowStyle Hidden `
        -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
    Write-Host "  $shop start=$shopStart PID=$($p.Id)"
    $delay += $StaggerMinutes
}
