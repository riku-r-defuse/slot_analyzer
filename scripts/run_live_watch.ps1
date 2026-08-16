# Live P-town watcher with Discord notifications.
param(
    [string]$Shop = "super_dome_shinhorikawa",
    [string]$Start = "10:00",
    [string]$End = "21:00",
    [double]$IntervalMinutes = 5,
    [switch]$TestDiscord
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

if ($TestDiscord) {
    python scripts/watch_live_ptown.py --test-discord
    exit $LASTEXITCODE
}

$args = @(
    "scripts/watch_live_ptown.py",
    "--shop", $Shop,
    "--start", $Start,
    "--end", $End,
    "--interval-minutes", "$IntervalMinutes"
)
python @args
exit $LASTEXITCODE
