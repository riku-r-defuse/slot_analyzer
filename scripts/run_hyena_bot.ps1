# Discord ボット（/hyena 手入力・/now 現在候補）を起動する。
# 落ちたら自動で再起動。ログは data/logs/hyena_bot.log。
# Usage:
#   .\scripts\run_hyena_bot.ps1
param(
    [int]$RestartDelaySeconds = 30
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$LogDir = Join-Path $ProjectRoot "data\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir "hyena_bot.log"

# 二重起動防止
$existing = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'run_hyena_discord_bot\.py' }
if ($existing) {
    Write-Host "Bot already running (pid=$($existing.ProcessId)). Exit." -ForegroundColor Yellow
    exit 0
}

while ($true) {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $LogFile -Value "[$stamp] bot start"
    & python scripts\run_hyena_discord_bot.py 2>&1 | Tee-Object -FilePath $LogFile -Append
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -Path $LogFile -Value "[$stamp] bot exited (code=$LASTEXITCODE). restart in ${RestartDelaySeconds}s"
    Start-Sleep -Seconds $RestartDelaySeconds
}
