# Unlock the Playwright Chrome profile for the current browser role.
# Default: SLOT_ANALYZER_BROWSER_ROLE (daily -> playwright_profile_daily, else playwright_profile).
param(
    [string]$ProfileDir = ""
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$unlock = Join-Path $PSScriptRoot "unlock_playwright_profile.py"
if (-not (Test-Path $unlock)) {
    Write-Error "Missing: $unlock"
    exit 1
}

$pyArgs = @($unlock)
if ($ProfileDir) {
    $pyArgs += @("--profile", $ProfileDir)
}

& python @pyArgs
exit $LASTEXITCODE
