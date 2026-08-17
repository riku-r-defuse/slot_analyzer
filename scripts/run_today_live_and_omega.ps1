# Today 10:00 batch: Shinhorikawa Discord live watch + Omega cadence probe.
param(
    [string]$Start = "10:00",
    [string]$End = "21:00",
    [double]$IntervalMinutes = 5
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $ProjectRoot "data\probes"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
Set-Location $ProjectRoot
$env:SLOT_ANALYZER_BROWSER_ROLE = "hyena"
Remove-Item Env:PSCUBE_CDP_URL -ErrorAction SilentlyContinue

Write-Host "Today batch: live_watch(shinhorikawa) + cadence(omega)" -ForegroundColor Cyan
Write-Host "  start=$Start end=$End interval=${IntervalMinutes}m"

# Daily fetch often still runs past 10:00. Wait so we don't steal the Chrome profile.
$dailyTask = "SlotAnalyzer-DailyFetch"
$waitMinutes = 0
$maxWaitMinutes = 180
while ($waitMinutes -lt $maxWaitMinutes) {
    $task = Get-ScheduledTask -TaskName $dailyTask -ErrorAction SilentlyContinue
    if ($null -eq $task -or $task.State -ne "Running") {
        break
    }
    Write-Host "Daily fetch still running; wait 5m before live/cadence (waited ${waitMinutes}m)..." -ForegroundColor Yellow
    Start-Sleep -Seconds 300
    $waitMinutes += 5
}
if ($waitMinutes -ge $maxWaitMinutes) {
    Write-Host "Daily fetch still running after ${maxWaitMinutes}m; starting live/cadence anyway." -ForegroundColor Yellow
}

try {
    powercfg /change standby-timeout-ac 0 | Out-Null
    powercfg /change monitor-timeout-ac 30 | Out-Null
} catch {
    Write-Host "Could not adjust power settings (continuing anyway)" -ForegroundColor Yellow
}

# Stop only previous live/cadence probes (not daily fetch).
Get-CimInstance Win32_Process -Filter "name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'probe_net_update_cadence|watch_live_ptown' } |
    ForEach-Object {
        Write-Host "  stop old PID $($_.ProcessId)"
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }

# Unlock playwright profile before any browser probe.
$unlock = Join-Path $PSScriptRoot "unlock_playwright_profile.py"
if (Test-Path $unlock) {
    & python $unlock 2>&1 | Out-Null
}

$liveOut = Join-Path $LogDir "live_watch_today_stdout.log"
$liveErr = Join-Path $LogDir "live_watch_today_stderr.log"
$p1 = Start-Process -FilePath "python" -ArgumentList @(
    "scripts/watch_live_ptown.py",
    "--shop", "super_dome_shinhorikawa",
    "--start", $Start,
    "--end", $End,
    "--interval-minutes", "$IntervalMinutes"
) -WorkingDirectory $ProjectRoot -WindowStyle Hidden `
  -RedirectStandardOutput $liveOut -RedirectStandardError $liveErr -PassThru
Write-Host "started live_watch PID=$($p1.Id)" -ForegroundColor Green

Start-Sleep -Seconds 90

$omegaOut = Join-Path $LogDir "cadence_omega_today_stdout.log"
$omegaErr = Join-Path $LogDir "cadence_omega_today_stderr.log"
$p2 = Start-Process -FilePath "python" -ArgumentList @(
    "scripts/probe_net_update_cadence.py",
    "--shop", "entertainment_omega_teramachi",
    "--start", $Start,
    "--end", $End,
    "--interval-minutes", "$IntervalMinutes"
) -WorkingDirectory $ProjectRoot -WindowStyle Hidden `
  -RedirectStandardOutput $omegaOut -RedirectStandardError $omegaErr -PassThru
Write-Host "started omega cadence PID=$($p2.Id)" -ForegroundColor Green

Write-Host "Done. Keep PC awake until $End." -ForegroundColor Cyan
