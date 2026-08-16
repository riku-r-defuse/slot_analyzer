# Discord ボット（/hyena・/now）を Windows タスクスケジューラに登録する。
# ログオン時＋毎朝09:55に起動し、常駐する（時間制限なし・自動再起動付き）。
# Usage:
#   .\scripts\setup_hyena_bot_task.ps1
#   .\scripts\setup_hyena_bot_task.ps1 -Remove
param(
    [string]$TaskName = "SlotAnalyzer-HyenaBot",
    [string]$Start = "09:55",
    [switch]$Remove
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$RunScript = Join-Path $PSScriptRoot "run_hyena_bot.ps1"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed scheduled task: $TaskName" -ForegroundColor Yellow
    exit 0
}

if (-not (Test-Path $RunScript)) {
    Write-Error "Script not found: $RunScript"
    exit 1
}

$arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$RunScript`""

$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument $arguments `
    -WorkingDirectory $ProjectRoot

$triggerLogon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$triggerDaily = New-ScheduledTaskTrigger -Daily -At $Start

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger @($triggerLogon, $triggerDaily) `
    -Settings $settings `
    -Principal $principal `
    -Force | Out-Null

Enable-ScheduledTask -TaskName $TaskName | Out-Null

Write-Host "Registered: $TaskName (at logon + daily $Start, no time limit)" -ForegroundColor Green
Write-Host "Log: data\logs\hyena_bot.log" -ForegroundColor Cyan
