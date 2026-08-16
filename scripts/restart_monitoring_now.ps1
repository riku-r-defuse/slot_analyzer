# Restart today's monitoring from now (safe: only stops slot_analyzer probe/watch python).
param(
    [string]$End = "21:00",
    [double]$IntervalMinutes = 5
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $ProjectRoot "data\probes"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
Set-Location $ProjectRoot

Write-Host "Stopping old probe/watch python..." -ForegroundColor Yellow
Get-CimInstance Win32_Process -Filter "name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'probe_net_update_cadence|watch_live_ptown' } |
    ForEach-Object {
        Write-Host "  stop PID $($_.ProcessId)"
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
Start-Sleep -Seconds 2

function Start-WatchJob {
    param(
        [string]$Label,
        [string[]]$PythonArgs,
        [string]$Stdout,
        [string]$Stderr
    )
    $p = Start-Process -FilePath "python" -ArgumentList $PythonArgs `
        -WorkingDirectory $ProjectRoot -WindowStyle Hidden `
        -RedirectStandardOutput $Stdout -RedirectStandardError $Stderr -PassThru
    Write-Host "started $Label PID=$($p.Id)" -ForegroundColor Green
    return $p.Id
}

# 1) Shinhorikawa live watch -> Discord
$liveOut = Join-Path $LogDir "live_watch_restart_stdout.log"
$liveErr = Join-Path $LogDir "live_watch_restart_stderr.log"
Start-WatchJob "live_watch(super_dome)" @(
    "scripts/watch_live_ptown.py",
    "--shop", "super_dome_shinhorikawa",
    "--end", $End,
    "--interval-minutes", "$IntervalMinutes"
) $liveOut $liveErr | Out-Null

# 2) Cadence probes (stagger 90s)
$cadenceShops = @(
    "king_kawaramachi",
    "f1_kyoto_kawaramachi",
    "amuse_kawaramachi_marutamachi"
)
$delay = 0
foreach ($shop in $cadenceShops) {
    if ($delay -gt 0) { Start-Sleep -Seconds $delay }
    $out = Join-Path $LogDir "cadence_${shop}_restart_stdout.log"
    $err = Join-Path $LogDir "cadence_${shop}_restart_stderr.log"
    Start-WatchJob "cadence($shop)" @(
        "scripts/probe_net_update_cadence.py",
        "--shop", $shop,
        "--end", $End,
        "--interval-minutes", "$IntervalMinutes"
    ) $out $err | Out-Null
    $delay = 90
}

Write-Host ""
Write-Host "Restarted until $End (interval ${IntervalMinutes}m)" -ForegroundColor Cyan
Write-Host "  - super_dome: Discord on change"
Write-Host "  - king / f1 / amuse: cadence logs in data/probes/"
Write-Host "Keep PC awake and logged in."
