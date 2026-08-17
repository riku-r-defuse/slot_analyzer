# Register daily fetch in Windows Task Scheduler.
# Usage:
#   .\scripts\setup_scheduled_task.ps1
#   .\scripts\setup_scheduled_task.ps1 -Time "01:00" -AllShops -Days 3
#   .\scripts\setup_scheduled_task.ps1 -Shop f1_kyoto_kawaramachi -NoHeadless
#   .\scripts\setup_scheduled_task.ps1 -Remove
param(
    [string]$Time = "01:00",
    [string]$Shop = "super_dome_shinhorikawa",
    [string]$TaskName = "SlotAnalyzer-DailyFetch",
    [int]$Days = 3,
    [int]$Workers = 1,
    [int]$PauseSeconds = 20,
    [switch]$AllShops,
    [switch]$NoHeadless,
    [switch]$Remove,
    [switch]$RemoveDuplicates
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$RunScript = if ($AllShops) {
    Join-Path $PSScriptRoot "run_daily_all.ps1"
} else {
    Join-Path $PSScriptRoot "run_daily.ps1"
}

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed scheduled task: $TaskName" -ForegroundColor Yellow
    if ($RemoveDuplicates) {
        Unregister-ScheduledTask -TaskName "SlotAnalyzer-DailyFetch-F1" -Confirm:$false -ErrorAction SilentlyContinue
        Write-Host "Removed scheduled task: SlotAnalyzer-DailyFetch-F1" -ForegroundColor Yellow
    }
    exit 0
}

if ($RemoveDuplicates) {
    Unregister-ScheduledTask -TaskName "SlotAnalyzer-DailyFetch-F1" -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed duplicate: SlotAnalyzer-DailyFetch-F1" -ForegroundColor Yellow
}

if (-not (Test-Path $RunScript)) {
    Write-Error "Script not found: $RunScript"
    exit 1
}

# Detail fetch needs headed Chrome (Cloudflare). Default ON for scheduled runs.
if (-not $PSBoundParameters.ContainsKey("NoHeadless")) {
    $NoHeadless = $true
}

# Light defaults for early-morning auto runs.
$Days = [Math]::Max(1, [Math]::Min($Days, 8))
if ($Workers -le 0) { $Workers = 1 }

$arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$RunScript`""
if ($AllShops) {
    $arguments += " -Days $Days -Workers $Workers -PauseSeconds $PauseSeconds"
    if ($NoHeadless) {
        $arguments += " -NoHeadless"
    }
} else {
    $arguments += " -Shop $Shop -Days $Days -Workers $Workers"
    if ($NoHeadless) {
        $arguments += " -NoHeadless"
    }
}

$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument $arguments `
    -WorkingDirectory $ProjectRoot

$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -WakeToRun `
    -ExecutionTimeLimit (New-TimeSpan -Hours 12)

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

Write-Host "Scheduled task registered." -ForegroundColor Green
Write-Host "  Name : $TaskName"
Write-Host "  Time : daily at $Time"
if ($AllShops) {
    Write-Host "  Mode : all shops (run_daily_all.ps1)"
} else {
    Write-Host "  Shop : $Shop"
}
Write-Host "  Days : $Days | Workers: $Workers | Pause: ${PauseSeconds}s"
Write-Host "  Limit: 12h (4店の詳細が長引いても途中切断しない)"
Write-Host "  Run  : $RunScript"
Write-Host ""
Write-Host "Notes:"
Write-Host "  - PC must be on and you must be logged in (Playwright/Chrome)."
if ($NoHeadless) {
    Write-Host "  - Listing+detail use visible Chrome when Cloudflare blocks curl (403)."
    Write-Host "  - If CF stuck: .\scripts\start_chrome_cf_debug.ps1 then unlock_pscube_cf.py"
} else {
    Write-Host "  - Headless mode: pscube listing/detail may fail; prefer -NoHeadless."
    Write-Host "  - CF unlock: .\scripts\start_chrome_cf_debug.ps1 + unlock_pscube_cf.py"
}
Write-Host "  - Logs: data/logs/daily_*.log"
Write-Host "  - Shops: config/shop_rollout.yaml の daily_fetch"
Write-Host "  - After fetch: dai predict → setting research (新堀川+オメガ)"
Write-Host "  - Research report: data/reports/setting_research_latest.md"
Write-Host "  - スリープ中は WakeToRun / 起きてから StartWhenAvailable"
Write-Host "  - 実行上限は 12 時間（以前は 6 時間で途中終了していた）"
Write-Host ""
Write-Host "Test now: .\scripts\run_daily_all.ps1 -NoHeadless -Days 3 -Workers 1"
Write-Host "Skip research: .\scripts\run_daily_all.ps1 -SkipResearch"
Write-Host "P'sCUBE: run_daily_all が CDP Chrome を自動起動し、curl 403 時に browser/CDP fallback します。"
Write-Host "CF手動解除が必要なとき: .\scripts\start_chrome_cf_debug.ps1 のあと unlock_pscube_cf.py"
Write-Host "Remove:   .\scripts\setup_scheduled_task.ps1 -Remove -RemoveDuplicates"
