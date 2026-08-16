# 設定予測の自動下書き / 自動採点（Discord morning に投稿）
# 朝: morning / 夜: evening
param(
    [ValidateSet("morning", "evening", "both")]
    [string]$Mode = "morning",
    [string]$Date = "",
    [switch]$Force,
    [switch]$NoNotify
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$env:PYTHONPATH = "src"

$pyArgs = @("scripts/run_setting_pred_daily.py", $Mode)
if ($Date) { $pyArgs += @("--date", $Date) }
if ($Force) { $pyArgs += "--force" }
if ($NoNotify) { $pyArgs += "--no-notify" }

python @pyArgs
exit $LASTEXITCODE
