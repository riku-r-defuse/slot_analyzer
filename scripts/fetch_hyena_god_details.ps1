# ゴッド台詳細のみ取得 → SQLite 更新（Hist proxy）。Discord 通知なし。
param(
    [string]$Shop = "super_dome_shinhorikawa",
    [switch]$AllShops,
    [int]$Workers = 1,
    [switch]$Headless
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

$pyArgs = @(
    "scripts/fetch_hyena_god_details.py",
    "--workers", "$Workers"
)
if ($AllShops) {
    $pyArgs += "--all-shops"
} else {
    $pyArgs += @("--shop", $Shop)
}
if ($Headless) {
    $pyArgs += "--headless"
}

python @pyArgs
exit $LASTEXITCODE
