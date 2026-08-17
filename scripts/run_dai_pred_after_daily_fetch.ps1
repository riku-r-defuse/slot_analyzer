# Wait until SlotAnalyzer-DailyFetch finishes, then run Shinhorikawa dai prediction
# (+ optional setting research). Used when DailyFetch is already running and the
# in-progress script won't include new hooks.
param(
    [string]$TaskName = "SlotAnalyzer-DailyFetch",
    [int]$PollSeconds = 60,
    [int]$MaxWaitMinutes = 240,
    [string]$Shop = "super_dome_shinhorikawa",
    [int]$Top = 3,
    [switch]$SkipDiscord,
    [switch]$SkipResearch,
    [int]$ResearchDays = 14,
    [int]$ResearchMaxHypotheses = 2
)

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$env:PYTHONPATH = Join-Path $ProjectRoot "src"
$env:SLOT_ANALYZER_BROWSER_ROLE = "daily"
$LogDir = Join-Path $ProjectRoot "data\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("dai_pred_after_fetch_{0:yyyyMMdd_HHmmss}.log" -f (Get-Date))

function Log([string]$msg) {
    $line = "{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $msg
    $line | Tee-Object -FilePath $LogFile -Append
}

Log "Wait for $TaskName to finish (poll ${PollSeconds}s, max ${MaxWaitMinutes}m)"
$deadline = (Get-Date).AddMinutes($MaxWaitMinutes)

while ($true) {
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Log "Task not found: $TaskName"
        exit 1
    }
    $state = [string]$task.State
    Log "state=$state"
    if ($state -ne "Running") {
        break
    }
    if ((Get-Date) -ge $deadline) {
        Log "TIMEOUT waiting for fetch"
        exit 2
    }
    Start-Sleep -Seconds $PollSeconds
}

$today = Get-Date -Format "yyyy-MM-dd"
Log "Fetch finished. scoreboard yesterday then predict $today"

& python scripts/unlock_playwright_profile.py 2>&1 | Tee-Object -FilePath $LogFile -Append

$sbArgs = @(
    "scripts/run_setting_scoreboard.py",
    "--as-of", $today,
    "--shop", $Shop
)
if ($SkipDiscord) { $sbArgs += "--no-notify" }
& python @sbArgs 2>&1 | Tee-Object -FilePath $LogFile -Append

$args = @(
    "scripts/run_setting_dai_pred.py",
    "predict",
    "--date", $today,
    "--shop", $Shop,
    "--top", "$Top"
)
if ($SkipDiscord) { $args += "--no-notify" }

& python @args 2>&1 | Tee-Object -FilePath $LogFile -Append
$code = $LASTEXITCODE
Log "predict exit=$code"

if (-not $SkipResearch) {
    $research = Join-Path $PSScriptRoot "run_setting_research_daily.ps1"
    Log "setting research after predict"
    & $research -Days $ResearchDays -MaxHypotheses $ResearchMaxHypotheses 2>&1 |
        Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -ne 0) {
        Log "research exit=$LASTEXITCODE (non-fatal)"
    }
}

exit $code
