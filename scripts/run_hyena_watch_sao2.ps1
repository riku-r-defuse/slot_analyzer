# SAO2 ハイエナ監視 — Discord channel=hyena
param(
    [string]$Shop = "amuse_kawaramachi_marutamachi",
    [switch]$AllShops,
    [string]$Start = "10:00",
    [string]$End = "21:00",
    [double]$IntervalMinutes = 5,
    [int]$Workers = 1,
    [switch]$Headless,
    [switch]$Once,
    [switch]$TestDiscord,
    [switch]$CacheOnly
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$env:PYTHONPATH = "src"
$env:SLOT_ANALYZER_BROWSER_ROLE = "hyena"
Remove-Item Env:PSCUBE_CDP_URL -ErrorAction SilentlyContinue

$unlockScript = Join-Path $PSScriptRoot "unlock_playwright_profile.py"
if (Test-Path $unlockScript) {
    python $unlockScript 2>&1 | Out-Null
}

if ($TestDiscord) {
    python scripts/watch_hyena_ptown.py --test-discord --machine sao2_online2 --channel hyena
    exit $LASTEXITCODE
}

$pyArgs = @(
    "scripts/watch_hyena_ptown.py",
    "--machine", "sao2_online2",
    "--channel", "hyena",
    "--interval-minutes", "$IntervalMinutes",
    "--workers", "$Workers",
    "--start", $Start,
    "--end", $End
)

if ($AllShops) {
    $pyArgs += "--all-shops"
} else {
    $pyArgs += @("--shop", $Shop)
}

if ($Headless) { $pyArgs += "--headless" }
if ($CacheOnly) { $pyArgs += "--cache-only" }
if ($Once) { $pyArgs += "--once" }

python @pyArgs
exit $LASTEXITCODE
