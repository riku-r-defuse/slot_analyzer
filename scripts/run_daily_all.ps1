# Run daily fetch for active shops (sequential).
# 既定店は config/shop_rollout.yaml の daily_fetch
# （新堀川 / オメガ / 駅前ラッキー / ディッパー駅前）。
# Usage: .\scripts\run_daily_all.ps1
#        .\scripts\run_daily_all.ps1 -Shops amuse_kawaramachi_marutamachi
#        .\scripts\run_daily_all.ps1 -SkipDiscord
#        .\scripts\run_daily_all.ps1 -SkipResearch
param(
    [string[]]$Shops = @(),
    [int]$Days = 3,
    [int]$Workers = 0,
    [int]$PauseSeconds = 20,
    [int]$ResearchDays = 14,
    [int]$ResearchMaxHypotheses = 8,
    [int]$FetchRetries = 1,
    [switch]$IncludeNext,
    [switch]$NoHeadless,
    [switch]$IncludeToday,
    [switch]$SkipDiscord,
    [switch]$SkipResearch
)

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $ProjectRoot "data\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("daily_all_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))
$RunDaily = Join-Path $PSScriptRoot "run_daily.ps1"

$ShopLabels = @{
    "super_dome_shinhorikawa"       = "新堀川"
    "king_kawaramachi"              = "キング"
    "f1_kyoto_kawaramachi"          = "F-1"
    "entertainment_omega_teramachi" = "オメガ"
    "amuse_kawaramachi_marutamachi" = "アミューズ"
    "kyoto_ekimae_lucky"            = "駅前ラッキー"
    "big_dipper_kyoto_ekimae"       = "ディッパー駅前"
}

# Shops 未指定時は shop_rollout.yaml から読む（1行1店。JSON配列の PS 潰しを避ける）
if ($null -eq $Shops -or $Shops.Count -eq 0) {
    $prevPythonPath = $env:PYTHONPATH
    $env:PYTHONPATH = Join-Path $ProjectRoot "src"
    try {
        if ($IncludeNext) {
            $rolloutLines = & python -c @"
from slot_analyzer.config import load_shop_rollout
r = load_shop_rollout()
shops = list(r.get('daily_fetch') or [])
shops.extend(r.get('next_machine_data') or [])
print('\n'.join(str(s) for s in shops))
"@
        }
        else {
            $rolloutLines = & python -c @"
from slot_analyzer.config import load_shop_rollout
r = load_shop_rollout()
shops = list(r.get('daily_fetch') or [])
print('\n'.join(str(s) for s in shops))
"@
        }
        if ($LASTEXITCODE -ne 0) {
            throw "load_shop_rollout failed exit=$LASTEXITCODE"
        }
        $Shops = @(
            $rolloutLines |
                ForEach-Object { "$_".Trim() } |
                Where-Object { $_ -ne "" }
        )
        if ($Shops.Count -eq 0) {
            throw "daily_fetch empty"
        }
    }
    catch {
        Write-Host "shop_rollout load failed, fallback shin+omega: $_" -ForegroundColor Yellow
        $Shops = @("super_dome_shinhorikawa", "entertainment_omega_teramachi")
        if ($IncludeNext) {
            $Shops += @("kyoto_ekimae_lucky", "big_dipper_kyoto_ekimae")
        }
    }
    finally {
        $env:PYTHONPATH = $prevPythonPath
    }
}

# ネスト配列・カンマ連結・空白混入キーを除外して正規化
$normalized = New-Object System.Collections.Generic.List[string]
foreach ($item in @($Shops)) {
    $chunks = @()
    if ($item -is [System.Array]) {
        $chunks = @($item)
    }
    else {
        $chunks = @("$item" -split "[,\s]+")
    }
    foreach ($sub in $chunks) {
        $s = "$sub".Trim().Trim("`"'")
        if ($s -ne "" -and $s -match "^[a-z0-9_]+$") {
            [void]$normalized.Add($s)
        }
    }
}
$Shops = @($normalized | Select-Object -Unique)
if ($Shops.Count -eq 0) {
    Write-Error "No valid shops to run"
    exit 2
}
Write-Host ("Shops resolved ({0}): {1}" -f $Shops.Count, ($Shops -join ', ')) -ForegroundColor Cyan

function Get-ShopLabel([string]$ShopKey) {
    if ($ShopLabels.ContainsKey($ShopKey)) { return $ShopLabels[$ShopKey] }
    return $ShopKey
}

function Send-DiscordSummary([string]$Content) {
    $prevPythonPath = $env:PYTHONPATH
    $env:PYTHONPATH = Join-Path $ProjectRoot "src"
    try {
        & python -c "from slot_analyzer.discord_notify import send_discord_message; import sys; send_discord_message(sys.argv[1], channel='morning')" $Content
        if ($LASTEXITCODE -ne 0) {
            throw "discord notify exited $LASTEXITCODE"
        }
        "Discord notify OK" | Tee-Object -FilePath $LogFile -Append
    }
    catch {
        "Discord notify FAILED: $_" | Tee-Object -FilePath $LogFile -Append
        Write-Host "Discord notify FAILED: $_" -ForegroundColor Yellow
    }
    finally {
        $env:PYTHONPATH = $prevPythonPath
    }
}

Set-Location $ProjectRoot
$env:SLOT_ANALYZER_BROWSER_ROLE = "daily"
$startedAt = Get-Date
Remove-Item Env:PLAYWRIGHT_BROWSERS_PATH -ErrorAction SilentlyContinue

# P'sCUBE 用: CDP Chrome を起こして curl 失敗時の browser/CDP fallback を使えるようにする
$ensureCdp = Join-Path $PSScriptRoot "ensure_pscube_cdp.ps1"
if (Test-Path $ensureCdp) {
    "Ensure pscube CDP Chrome..." | Tee-Object -FilePath $LogFile -Append
    & powershell -NoProfile -ExecutionPolicy Bypass -File $ensureCdp 2>&1 |
        Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -eq 0) {
        $env:PSCUBE_CDP_URL = "http://127.0.0.1:9222"
        "PSCUBE_CDP_URL=$($env:PSCUBE_CDP_URL)" | Tee-Object -FilePath $LogFile -Append
    }
    else {
        "pscube CDP ensure FAILED exit=$LASTEXITCODE (curl/browser fallback only)" |
            Tee-Object -FilePath $LogFile -Append
    }
}

# 実行中に PC がモダンスタンバイへ移行して途中終了しないようにする
# (2026-08-01 の 2時実行が 3:10 のスリープで強制終了された対策)
try {
    Add-Type -Name PowerKeeper -Namespace SlotAnalyzer -MemberDefinition @'
[DllImport("kernel32.dll", SetLastError = true)]
public static extern uint SetThreadExecutionState(uint esFlags);
'@ -ErrorAction Stop
    # ES_CONTINUOUS (0x80000000) | ES_SYSTEM_REQUIRED (0x00000001)
    [SlotAnalyzer.PowerKeeper]::SetThreadExecutionState([uint32]"0x80000001") | Out-Null
    Write-Host "Keep-awake enabled (SetThreadExecutionState)" -ForegroundColor DarkGray
}
catch {
    Write-Host "Keep-awake setup failed: $_" -ForegroundColor Yellow
}

$header = @"
=== Slot Analyzer Daily Run (ALL) ===
Start: $($startedAt.ToString('yyyy-MM-dd HH:mm:ss'))
Shops: $($Shops -join ', ')
Days: $Days | Workers: $(if ($Workers -le 0) { 'auto' } else { $Workers }) | PauseSeconds: $PauseSeconds
"@
$header | Tee-Object -FilePath $LogFile
Write-Host $header -ForegroundColor Cyan

function Invoke-ShopFetch([string]$ShopKey) {
    # Keep-awake を店ごとに更新（長時間ジョブの途中スリープ対策）
    try {
        [SlotAnalyzer.PowerKeeper]::SetThreadExecutionState([uint32]"0x80000001") | Out-Null
    }
    catch { }

    if (Test-Path $unlockScript) {
        "Unlock playwright profile before $ShopKey..." | Tee-Object -FilePath $LogFile -Append
        & python $unlockScript 2>&1 | Tee-Object -FilePath $LogFile -Append
    }

    # CDP を店ごとに再確認（落ちていたら起こす）
    if (Test-Path $ensureCdp) {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $ensureCdp 2>&1 |
            Tee-Object -FilePath $LogFile -Append | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $env:PSCUBE_CDP_URL = "http://127.0.0.1:9222"
        }
    }

    $shopHeader = "--- Shop: $ShopKey $(Get-Date -Format 'HH:mm:ss') ---"
    $shopHeader | Tee-Object -FilePath $LogFile -Append
    Write-Host $shopHeader -ForegroundColor Yellow

    $invokeArgs = @{
        Shop = $ShopKey
        Days = $Days
    }
    if ($Workers -gt 0) {
        $invokeArgs["Workers"] = $Workers
    }
    if ($NoHeadless) {
        $invokeArgs["NoHeadless"] = $true
    }
    if ($IncludeToday) {
        $invokeArgs["IncludeToday"] = $true
    }

    try {
        & $RunDaily @invokeArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
        $shopExit = $LASTEXITCODE
        if ($null -eq $shopExit) { $shopExit = 0 }
        return [int]$shopExit
    }
    catch {
        "Shop fetch exception ${ShopKey}: $_" | Tee-Object -FilePath $LogFile -Append
        Write-Host "Shop fetch exception ${ShopKey}: $_" -ForegroundColor Yellow
        return 1
    }
}

$unlockScript = Join-Path $PSScriptRoot "unlock_playwright_profile.py"
$overallExit = 0
$results = [System.Collections.Generic.List[object]]::new()
$index = 0
foreach ($shop in $Shops) {
    if ($index -gt 0 -and $PauseSeconds -gt 0) {
        "Pause ${PauseSeconds}s before next shop..." | Tee-Object -FilePath $LogFile -Append
        Start-Sleep -Seconds $PauseSeconds
    }
    $index += 1

    $shopExit = Invoke-ShopFetch $shop
    $ok = ($shopExit -eq 0)
    $results.Add([pscustomobject]@{
            Shop   = $shop
            Label  = (Get-ShopLabel $shop)
            Ok     = $ok
            Exit   = $shopExit
        }) | Out-Null

    if (-not $ok) {
        $overallExit = [Math]::Max($overallExit, [Math]::Abs([int]$shopExit))
        "FAILED: $shop exit=$shopExit" | Tee-Object -FilePath $LogFile -Append
        if (Test-Path $unlockScript) {
            & python $unlockScript 2>&1 | Tee-Object -FilePath $LogFile -Append
        }
    }
    else {
        "OK: $shop" | Tee-Object -FilePath $LogFile -Append
    }
}

# 1周目で不足・失敗した店を自動再試行（途中停止・CF一時失敗の救済）
$FetchRetries = [Math]::Max(0, [Math]::Min($FetchRetries, 2))
for ($retryRound = 1; $retryRound -le $FetchRetries; $retryRound++) {
    $prevPythonPathRetry = $env:PYTHONPATH
    $env:PYTHONPATH = Join-Path $ProjectRoot "src"
    try {
        $exitArgs = @($results | ForEach-Object { "{0}={1}" -f $_.Shop, $_.Exit })
        $retryLines = & python -c @"
from slot_analyzer.daily_fetch_report import summarize_shops, shops_needing_retry
import sys
exits = {}
for raw in sys.argv[1:]:
    k, v = raw.split('=', 1)
    exits[k] = int(v)
for s in shops_needing_retry(summarize_shops(exits, days=$Days)):
    print(s)
"@ @exitArgs
        $retryShops = @(
            $retryLines |
                ForEach-Object { "$_".Trim() } |
                Where-Object { $_ -ne "" -and $_ -match "^[a-z0-9_]+$" }
        )
    }
    catch {
        "retry resolve failed: $_" | Tee-Object -FilePath $LogFile -Append
        $retryShops = @($results | Where-Object { -not $_.Ok } | ForEach-Object { $_.Shop })
    }
    finally {
        $env:PYTHONPATH = $prevPythonPathRetry
    }

    if ($retryShops.Count -eq 0) {
        "=== Fetch retry round ${retryRound}: nothing to retry ===" | Tee-Object -FilePath $LogFile -Append
        break
    }

    "=== Fetch retry round $retryRound : $($retryShops -join ', ') ===" |
        Tee-Object -FilePath $LogFile -Append
    foreach ($shop in $retryShops) {
        if ($PauseSeconds -gt 0) {
            "Pause ${PauseSeconds}s before retry $shop..." | Tee-Object -FilePath $LogFile -Append
            Start-Sleep -Seconds $PauseSeconds
        }
        $shopExit = Invoke-ShopFetch $shop
        $ok = ($shopExit -eq 0)
        for ($i = 0; $i -lt $results.Count; $i++) {
            if ($results[$i].Shop -eq $shop) {
                $results[$i] = [pscustomobject]@{
                    Shop  = $shop
                    Label = (Get-ShopLabel $shop)
                    Ok    = $ok
                    Exit  = $shopExit
                }
                break
            }
        }
        if ($ok) {
            "RETRY OK: $shop" | Tee-Object -FilePath $LogFile -Append
        }
        else {
            $overallExit = [Math]::Max($overallExit, [Math]::Abs([int]$shopExit))
            "RETRY FAILED: $shop exit=$shopExit" | Tee-Object -FilePath $LogFile -Append
        }
    }
    # 再試行後に overall を DB 判定で再計算（成功したら落とす）
    $overallExit = 0
    foreach ($r in $results) {
        if (-not $r.Ok) {
            $overallExit = [Math]::Max($overallExit, [Math]::Abs([int]$r.Exit))
        }
    }
}

$endedAt = Get-Date
$elapsedMin = [Math]::Max(1, [int][Math]::Round(($endedAt - $startedAt).TotalMinutes))

$shopExitArgs = @($results | ForEach-Object { "{0}={1}" -f $_.Shop, $_.Exit })
$prevPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
try {
    $summaryArgs = @(
        "scripts/summarize_daily_fetch.py",
        "--days", "$Days",
        "--elapsed", "$elapsedMin"
    )
    if (-not $SkipDiscord) {
        $summaryArgs += "--notify"
    }
    $summaryArgs += $shopExitArgs
    & python @summaryArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -ne 0) {
        throw "summarize_daily_fetch.py exited $LASTEXITCODE"
    }
}
catch {
    $fallback = @(
        "【朝取得】要約生成失敗",
        ($results | ForEach-Object { "$(Get-ShopLabel $_.Shop) $(if ($_.Ok) { 'OK' } else { 'NG' })" }) -join " / ",
        "所要: ${elapsedMin}分",
        "error: $_"
    ) -join "`n"
    Send-DiscordSummary $fallback
}
finally {
    $env:PYTHONPATH = $prevPythonPath
}

# リセ/据え傾向レポート + Hist proxy 優先 backfill（ベストエフォート）
$prevPythonPathReset = $env:PYTHONPATH
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
try {
    $resetTrendArgs = @(
        "scripts/run_reset_trends_daily.py",
        "--days", "28",
        "--max-backfill-shops", "2",
        "--max-backfill-tables", "40"
    )
    foreach ($shop in $Shops) {
        $resetTrendArgs += @("--shop", $shop)
    }
    "=== Reset trend reports + hist proxy backfill ===" | Tee-Object -FilePath $LogFile -Append
    & python @resetTrendArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -ne 0) {
        "reset_trends_daily exited $LASTEXITCODE (best-effort, fetch unchanged)" |
            Tee-Object -FilePath $LogFile -Append
    }
    else {
        "reset_trends_daily OK -> data/reports/reset_trend_summary_latest.md" |
            Tee-Object -FilePath $LogFile -Append
    }
}
catch {
    "reset_trends_daily FAILED: $_" | Tee-Object -FilePath $LogFile -Append
    Write-Host "reset_trends_daily FAILED: $_" -ForegroundColor Yellow
}
finally {
    $env:PYTHONPATH = $prevPythonPathReset
}

# 研究対象店は shop_rollout（+データが溜まった候補の自動昇格）から解決
# 台出し成績・朝予測も同じ店で凍結する（研究のやり直し精度を本体にしない）
$prevPythonPath2 = $env:PYTHONPATH
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
try {
    $improveLines = & python -c @"
from slot_analyzer.setting_improve_shops import resolve_setting_improve_shops
r = resolve_setting_improve_shops(persist=True, notify=True)
print('\n'.join(r['shops']))
"@
    $improveShops = @(
        $improveLines |
            ForEach-Object { "$_".Trim() } |
            Where-Object { $_ -ne "" }
    )
}
catch {
    "improve shop resolve failed: $_ ; fallback shin+omega" | Tee-Object -FilePath $LogFile -Append
    $improveShops = @("super_dome_shinhorikawa", "entertainment_omega_teramachi")
}
finally {
    $env:PYTHONPATH = $prevPythonPath2
}
if ($improveShops.Count -eq 0) {
    $improveShops = @("super_dome_shinhorikawa", "entertainment_omega_teramachi")
}
"Setting research shops: $($improveShops -join ', ')" | Tee-Object -FilePath $LogFile -Append

# 取得完了後: 昨日の朝本命を採点（目標）→ 今日の台別予測を凍結
$prevPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
try {
    $today = Get-Date -Format "yyyy-MM-dd"
    "=== Setting scoreboard (yesterday morning picks) ===" | Tee-Object -FilePath $LogFile -Append
    $sbArgs = @(
        "scripts/run_setting_scoreboard.py",
        "--as-of", $today
    )
    foreach ($shop in $improveShops) {
        $sbArgs += @("--shop", $shop)
    }
    if ($SkipDiscord) {
        $sbArgs += "--no-notify"
    }
    & python @sbArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -ne 0) {
        "setting_scoreboard FAILED exit=$LASTEXITCODE" | Tee-Object -FilePath $LogFile -Append
    }
    else {
        "setting_scoreboard OK -> data/reports/setting_scoreboard_latest.md" |
            Tee-Object -FilePath $LogFile -Append
    }

    "=== Setting dai predict after fetch (freeze published) ===" | Tee-Object -FilePath $LogFile -Append
    foreach ($shop in $improveShops) {
        $daiArgs = @(
            "scripts/run_setting_dai_pred.py",
            "predict",
            "--date", $today,
            "--shop", $shop,
            "--top", "10"
        )
        if ($SkipDiscord) {
            $daiArgs += "--no-notify"
        }
        & python @daiArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
        if ($LASTEXITCODE -ne 0) {
            "setting_dai_pred FAILED shop=$shop exit=$LASTEXITCODE" | Tee-Object -FilePath $LogFile -Append
        }
        else {
            "setting_dai_pred OK ($today / $shop)" | Tee-Object -FilePath $LogFile -Append
        }
    }
}
catch {
    "setting_dai_pred FAILED: $_" | Tee-Object -FilePath $LogFile -Append
    Write-Host "setting_dai_pred FAILED: $_" -ForegroundColor Yellow
}
finally {
    $env:PYTHONPATH = $prevPythonPath
}

# 取得＋予測のあと: 設置狙い research を1周（仮説上限付き・重みは自動採用しない）
# 失敗しても取得本体の exit は落とさない（研究はベストエフォート）
$improveOk = @($results | Where-Object { $improveShops -contains $_.Shop -and $_.Ok }).Count
$improveFail = @($results | Where-Object { $improveShops -contains $_.Shop -and -not $_.Ok }).Count
if ($SkipResearch) {
    "=== Setting research SKIPPED (-SkipResearch) ===" | Tee-Object -FilePath $LogFile -Append
}
else {
    if ($improveOk -le 0) {
        "=== Setting research WARNING: improve shop fetch all failed; research still runs on existing DB ===" |
            Tee-Object -FilePath $LogFile -Append
    }
    elseif ($improveFail -gt 0) {
        "=== Setting research WARNING: $improveFail improve shop(s) fetch failed; research continues ===" |
            Tee-Object -FilePath $LogFile -Append
    }
    $researchScript = Join-Path $PSScriptRoot "run_setting_research_daily.ps1"
    "=== Setting research after fetch (max $ResearchMaxHypotheses hyps / $ResearchDays days) ===" |
        Tee-Object -FilePath $LogFile -Append
    try {
        & $researchScript `
            -Days $ResearchDays `
            -MaxHypotheses $ResearchMaxHypotheses `
            -Shops $improveShops `
            -SkipDiscord:$SkipDiscord 2>&1 |
            Tee-Object -FilePath $LogFile -Append
        if ($LASTEXITCODE -ne 0) {
            "setting_research FAILED exit=$LASTEXITCODE (fetch result unchanged)" |
                Tee-Object -FilePath $LogFile -Append
            Write-Host "setting_research FAILED exit=$LASTEXITCODE" -ForegroundColor Yellow
        }
        else {
            "setting_research OK → data/reports/setting_research_latest.md" |
                Tee-Object -FilePath $LogFile -Append
        }
    }
    catch {
        "setting_research FAILED: $_" | Tee-Object -FilePath $LogFile -Append
        Write-Host "setting_research FAILED: $_" -ForegroundColor Yellow
    }
}

# Keep-awake 解除（ES_CONTINUOUS のみ）
try {
    [SlotAnalyzer.PowerKeeper]::SetThreadExecutionState([uint32]"0x80000000") | Out-Null
}
catch { }

$finishedAt = Get-Date
$totalMin = [Math]::Max(1, [int][Math]::Round(($finishedAt - $startedAt).TotalMinutes))
$footer = "End: $($finishedAt.ToString('yyyy-MM-dd HH:mm:ss')) | ExitCode: $overallExit | ElapsedMin: $totalMin (fetch~$elapsedMin)"
$footer | Tee-Object -FilePath $LogFile -Append
Write-Host $footer -ForegroundColor $(if ($overallExit -eq 0) { "Green" } else { "Red" })

exit $overallExit
