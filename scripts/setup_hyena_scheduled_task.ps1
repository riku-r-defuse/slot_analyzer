# Register hyena watch in Windows Task Scheduler (10:00-21:00).
# Usage:
#   .\scripts\setup_hyena_scheduled_task.ps1
#   .\scripts\setup_hyena_scheduled_task.ps1 -AllShops
#   .\scripts\setup_hyena_scheduled_task.ps1 -Remove
#
# 既定: スーパードーム新堀川専（run_hyena_watch.ps1 と同じ）
# 機種: run_hyena_watch.ps1 既定
# Discord: hyena / hyena_idle / hyena_idle_long
param(
    [string]$Shop = "super_dome_shinhorikawa",
    [string]$Shops = "super_dome_shinhorikawa",
    [switch]$AllShops = $false,
    # AllShops時の除外
    [string]$ExcludeShops = "entertainment_omega_teramachi,king_kawaramachi",
    [string]$Start = "10:00",
    [string]$End = "21:00",
    [double]$IntervalMinutes = 0.5,
    [int]$Workers = 4,
    [string]$TaskName = "SlotAnalyzer-HyenaWatch",
    [switch]$Remove
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$RunScript = Join-Path $PSScriptRoot "run_hyena_watch.ps1"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed scheduled task: $TaskName" -ForegroundColor Yellow
    exit 0
}

if (-not (Test-Path $RunScript)) {
    Write-Error "Script not found: $RunScript"
    exit 1
}

$arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$RunScript`" -Start $Start -End $End -Workers $Workers -IntervalMinutes $IntervalMinutes"
if ($AllShops) {
    $arguments += " -AllShops"
    if ($ExcludeShops) {
        $arguments += " -ExcludeShops $ExcludeShops"
    }
} elseif ($Shops) {
    $arguments += " -Shops $Shops"
} else {
    $arguments += " -Shop $Shop"
}

$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument $arguments `
    -WorkingDirectory $ProjectRoot

$trigger = New-ScheduledTaskTrigger -Daily -At $Start
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 14)

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Force | Out-Null

# Ensure enabled (re-register after Disabled state)
Enable-ScheduledTask -TaskName $TaskName | Out-Null

Write-Host "Registered: $TaskName at $Start (runs until $End via script)" -ForegroundColor Green
if ($AllShops) {
    Write-Host "Shops: AllShops except $ExcludeShops" -ForegroundColor Cyan
} else {
    Write-Host "Shops: $Shops" -ForegroundColor Cyan
}
Write-Host "Test: .\scripts\run_hyena_watch.ps1 -Once -CacheOnly" -ForegroundColor Cyan
