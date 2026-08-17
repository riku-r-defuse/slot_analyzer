# Hyena watcher — 一覧取得 → 変化/候補のみ詳細（他はキャッシュ）→ ルール判定 → Discord
# 既定機種: ゴッド / 北斗 / SAO2 / からサー2 / 東京喰種 / ガンダムUC2 / 海門決戦 / 乙女5 / 吉宗 / 攻殻 / かぐや
# 既定店: スーパードーム新堀川専（京一本店・ZETTAはネット台データ非公開のため監視不可）
# Discord: 本命 hyena=空き条件/接近(108%+) / 停止=hyena_idle・hyena_idle_long
# 通知しきい値: 機械割108%以上。【S】のみ104%以上も通知。【A】104は切る
# 周期: 通常30秒 / 熱いとき20秒。idle即=停止30秒
# スルー(REG連続):
#   - ぱちタウン: m06 Hist nmk_status
#   - PAPIMO: 「当日の大当り履歴」あり店のみ（アミューズ○ / オメガ×）
#
# Examples:
#   .\scripts\run_hyena_watch.ps1 -Once -CacheOnly
#   .\scripts\run_hyena_watch.ps1 -Start "10:00" -End "21:00"
#   .\scripts\run_hyena_watch.ps1 -Shops "super_dome_shinhorikawa"   # 新堀川だけ（既定）
#   .\scripts\run_hyena_watch.ps1 -Shops "amuse_kawaramachi_marutamachi,f1_kyoto_kawaramachi"
#   .\scripts\run_hyena_watch.ps1 -AllShops -ExcludeShops "entertainment_omega_teramachi,king_kawaramachi"
#   .\scripts\run_hyena_watch.ps1 -TestDiscord
param(
    [string]$Shop = "super_dome_shinhorikawa",
    [string]$Shops = "super_dome_shinhorikawa",
    [string]$Machine = "million_god_kiseki,hokuto_tenseisyo2,sao2_online2,karakuri_circus2,tokyo_ghoul,gundam_unicorn_kakusei_drive,kabaneri_kaimon,sengoku_otome5,shinuchi_yoshimune,koukaku_shell,kaguya_love_war,tokyo_revengers,monkey_turn_v,enen_fireforce2,biohazard_re3,nangoku_sp,okidoki_gold,okidoki_duo,monhan_rise,bigdream,takt_op_destiny,azur_lane,toaru_index2,tondemo_skill,street_fighter6",
    [string]$Channel = "",
    [switch]$AllShops = $false,
    # AllShops時の除外（既定運用は上の -Shops＝新堀川専）
    [string]$ExcludeShops = "entertainment_omega_teramachi,king_kawaramachi",
    [string]$Start = "10:00",
    [string]$End = "23:59",
    [double]$IntervalMinutes = 0.5,
    [int]$Workers = 4,
    [double]$MinPayout = 108,
    [switch]$Headless,
    [switch]$Once,
    [switch]$TestDiscord,
    [switch]$CacheOnly,
    [switch]$FullDetail,
    [switch]$NoIdleNotify,
    [switch]$NoApproachNotify
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$env:PYTHONPATH = "src"
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:SLOT_ANALYZER_BROWSER_ROLE = "hyena"
Remove-Item Env:PSCUBE_CDP_URL -ErrorAction SilentlyContinue

# 既存のハイエナ監視を止めてから起動（Chrome profile 二重起動防止）
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'watch_hyena_ptown\.py' } |
    ForEach-Object {
        Write-Host "Stopping existing hyena watch PID $($_.ProcessId)"
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
Start-Sleep -Seconds 1

$unlockScript = Join-Path $PSScriptRoot "unlock_playwright_profile.py"
if ((-not $CacheOnly) -and (Test-Path $unlockScript)) {
    python $unlockScript 2>&1 | Out-Null
}

if ($TestDiscord) {
    $pyArgs = @(
        "scripts/watch_hyena_ptown.py",
        "--test-discord",
        "--machines", $Machine
    )
    if ($Channel) {
        $pyArgs += @("--channel", $Channel)
    }
    python @pyArgs
    exit $LASTEXITCODE
}

$pyArgs = @(
    "scripts/watch_hyena_ptown.py",
    "--machines", $Machine,
    "--interval-minutes", "$IntervalMinutes",
    "--workers", "$Workers",
    "--min-payout", "$MinPayout",
    "--start", $Start,
    "--end", $End
)

if ($Channel) {
    $pyArgs += @("--channel", $Channel)
}

if ($Shops) {
    $pyArgs += @("--shops", $Shops)
} elseif ($AllShops) {
    $pyArgs += "--all-shops"
} else {
    $pyArgs += @("--shop", $Shop)
}

if (-not $Shops -and $ExcludeShops) {
    $pyArgs += @("--exclude-shops", $ExcludeShops)
}

if ($Headless) {
    $pyArgs += "--headless"
}

if ($CacheOnly) {
    $pyArgs += "--cache-only"
}

if ($FullDetail) {
    $pyArgs += "--full-detail"
}

if ($NoIdleNotify) {
    $pyArgs += "--no-idle-notify"
}

if ($NoApproachNotify) {
    $pyArgs += "--no-approach-notify"
}

if ($Once) {
    $pyArgs += "--once"
}

python @pyArgs
exit $LASTEXITCODE
