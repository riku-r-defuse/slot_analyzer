# Unlock Playwright profile by stopping only Chrome processes using playwright_profile.
param(
    [string]$ProfileDir = (Join-Path (Split-Path -Parent $PSScriptRoot) "data\playwright_profile")
)

$procs = Get-CimInstance Win32_Process -Filter "name='chrome.exe'" |
    Where-Object { $_.CommandLine -like "*$ProfileDir*" }

if (-not $procs) {
    Write-Host "No Chrome process is locking: $ProfileDir"
    exit 0
}

Write-Host "Stopping $($procs.Count) Chrome process(es) using playwright profile..."
foreach ($p in $procs) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    Write-Host "  stopped pid $($p.ProcessId)"
}
Start-Sleep -Seconds 2
Write-Host "Done."
