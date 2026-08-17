# Daily data fetch with logging.
# Manual: .\scripts\run_daily.ps1 -NoHeadless
# Auto:   .\scripts\setup_scheduled_task.ps1  (defaults to -NoHeadless for CF)
# Note: pscube listing uses cookie warm + headed browser fallback on HTTP 403.
param(
    [string]$Shop = "super_dome_shinhorikawa",
    [int]$Days = 3,
    [int]$Workers = 0,
    [switch]$NoHeadless,
    # 朝取得は当日空殻を作らない（PAPIMOの「台詳細0%」誤報・無駄取得を防ぐ）
    [switch]$IncludeToday
)

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $ProjectRoot "data\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("daily_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))

if ([string]::IsNullOrWhiteSpace($Shop) -or $Shop -eq "-Shop") {
    Write-Error "Invalid -Shop value: [$Shop]. run_daily_all.ps1 must pass a hashtable splat."
    exit 2
}

Set-Location $ProjectRoot
$env:PYTHONPATH = "src"
$env:SLOT_ANALYZER_BROWSER_ROLE = "daily"
Remove-Item Env:PLAYWRIGHT_BROWSERS_PATH -ErrorAction SilentlyContinue

# Keep scheduled/night runs light: 1 Chrome worker when headed, else max 2.
if ($Workers -le 0) {
    $Workers = if ($NoHeadless) { 1 } else { 2 }
}
$Days = [Math]::Max(1, [Math]::Min($Days, 8))
$pythonArgs = @(
    "scripts/fetch_daily.py",
    "--shop", $Shop,
    "--days", "$Days",
    "--workers", "$Workers"
)
if (-not $NoHeadless) {
    $pythonArgs += "--headless"
}
if (-not $IncludeToday) {
    $pythonArgs += "--skip-today"
}

Write-Host "=== Slot Analyzer Daily Run ===" -ForegroundColor Cyan
Write-Host "Shop: $Shop | Days: $Days | Workers: $Workers | Headless: $(-not $NoHeadless) | Role: daily"
Write-Host "Log:  $LogFile"
Write-Host "Start: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"

$header = @"
=== Slot Analyzer Daily Run ===
Shop: $Shop
Days: $Days | Workers: $Workers | NoHeadless: $NoHeadless
Start: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
"@
$header | Out-File -FilePath $LogFile -Encoding utf8

# P'sCUBE CF: CDP Chrome を用意（既に起動中なら再利用）
$ensureCdp = Join-Path $PSScriptRoot "ensure_pscube_cdp.ps1"
if (Test-Path $ensureCdp) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $ensureCdp 2>&1 |
        Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -eq 0) {
        $env:PSCUBE_CDP_URL = "http://127.0.0.1:9222"
        "PSCUBE_CDP_URL=$($env:PSCUBE_CDP_URL)" | Tee-Object -FilePath $LogFile -Append
    }
}

$unlockScript = Join-Path $PSScriptRoot "unlock_playwright_profile.py"
if (Test-Path $unlockScript) {
    & python $unlockScript 2>&1 | Tee-Object -FilePath $LogFile -Append
}

& python @pythonArgs 2>&1 | Tee-Object -FilePath $LogFile -Append
$exitCode = $LASTEXITCODE

$footer = "End: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | ExitCode: $exitCode"
$footer | Tee-Object -FilePath $LogFile -Append
Write-Host $footer -ForegroundColor $(if ($exitCode -eq 0) { "Green" } else { "Red" })

exit $exitCode
