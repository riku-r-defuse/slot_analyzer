# 設置狙い research を1周だけ回す（取得後バッチ用）。
# トークン消費なし（Pythonのみ）。仮説数は上限付きで終わりがある。
#
# Usage:
#   .\scripts\run_setting_research_daily.ps1
#   .\scripts\run_setting_research_daily.ps1 -Days 14 -MaxHypotheses 2
#   .\scripts\run_setting_research_daily.ps1 -SkipDiscord
#   .\scripts\run_setting_research_daily.ps1 -Shops super_dome_shinhorikawa,entertainment_omega_teramachi
param(
    [int]$Days = 14,
    [int]$MaxHypotheses = 8,
    # 空なら shop_rollout の setting_improve + 自動昇格候補を使う
    [string[]]$Shops = @(),
    [switch]$SkipLabelGate,
    [switch]$SkipDiscord
)

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$env:PYTHONPATH = Join-Path $ProjectRoot "src"

$LogDir = Join-Path $ProjectRoot "data\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("setting_research_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))

function Log([string]$msg) {
    $line = "{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $msg
    $line | Tee-Object -FilePath $LogFile -Append
}

$Days = [Math]::Max(7, [Math]::Min($Days, 28))
$MaxHypotheses = [Math]::Max(1, [Math]::Min($MaxHypotheses, 10))

# Shops 未指定時は自動解決（候補が条件を満たせば本線へ昇格）
if ($null -eq $Shops -or $Shops.Count -eq 0) {
    $resolved = & python -c @"
from slot_analyzer.setting_improve_shops import resolve_setting_improve_shops
r = resolve_setting_improve_shops(persist=True, notify=True)
print('\n'.join(r['shops']))
for s in r.get('newly_promoted') or []:
    print('PROMOTED:' + s)
for p in r.get('pending') or []:
    if not p.get('ready'):
        print('PENDING:' + str(p.get('shop_key')) + '=' + str(p.get('reason')))
"@
    $Shops = @(
        $resolved |
            ForEach-Object { "$_".Trim() } |
            Where-Object { $_ -ne "" -and $_ -notmatch '^(PROMOTED|PENDING):' }
    )
    $resolved |
        Where-Object { $_ -match '^(PROMOTED|PENDING):' } |
        ForEach-Object { Log $_ }
    if ($Shops.Count -eq 0) {
        $Shops = @("super_dome_shinhorikawa", "entertainment_omega_teramachi")
        Log "auto-resolve empty; fallback shin+omega"
    }
}

Log "=== setting research daily ==="
Log "days=$Days max_hypotheses=$MaxHypotheses shops=$($Shops -join ',')"

$pyArgs = @(
    "scripts/run_setting_improve.py",
    "research",
    "--days", "$Days",
    "--max-hypotheses", "$MaxHypotheses"
)
foreach ($shop in $Shops) {
    $pyArgs += @("--shop", $shop)
}
if ($SkipLabelGate) {
    $pyArgs += "--skip-label-gate"
}
if ($SkipDiscord) {
    $pyArgs += "--no-notify"
}
else {
    $pyArgs += "--notify"
}

& python @pyArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
$code = $LASTEXITCODE
if ($null -eq $code) { $code = 0 }

$latest = Join-Path $ProjectRoot "data\reports\setting_research_latest.md"
if (Test-Path $latest) {
    Log "report: $latest"
}
$plain = Join-Path $ProjectRoot "data\reports\setting_research_discord.txt"
if (Test-Path $plain) {
    Log "discord_plain: $plain"
}
Log "exit=$code"

$critique = Join-Path $ProjectRoot "data\reports\setting_critique_latest.md"
$llmPrompt = Join-Path $ProjectRoot "data\reports\setting_critique_llm_prompt.md"
if (Test-Path $critique) { Log "critique: $critique" }
if (Test-Path $llmPrompt) { Log "llm_prompt: $llmPrompt" }

exit $code
