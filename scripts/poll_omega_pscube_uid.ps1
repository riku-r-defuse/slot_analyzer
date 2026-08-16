# UID が mitm キャプチャに現れるまで待ち、見つかったら自動 activate する
param(
    [int]$IntervalSec = 15,
    [int]$MaxMinutes = 60
)

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LogFile = Join-Path $ProjectRoot "data\logs\omega_pscube_poll.log"
New-Item -ItemType Directory -Force -Path (Split-Path $LogFile) | Out-Null

Set-Location $ProjectRoot
$env:PYTHONPATH = "src"

$deadline = (Get-Date).AddMinutes($MaxMinutes)
"=== omega pscube poll start $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Tee-Object -FilePath $LogFile

# mitmweb 起動待ち（最大90秒）
$mitmReady = $false
for ($i = 0; $i -lt 18; $i++) {
    $probe = & python scripts/extract_pscube_from_mitm.py --shop entertainment_omega_teramachi 2>&1 | Out-String
    if ($probe -notmatch "mitmweb token not found") {
        $mitmReady = $true
        break
    }
    Start-Sleep -Seconds 5
}
if (-not $mitmReady) {
    "=== mitmweb not ready after 90s ===" | Tee-Object -FilePath $LogFile -Append
}

while ((Get-Date) -lt $deadline) {
    $output = & python scripts/extract_pscube_from_mitm.py --shop entertainment_omega_teramachi --auto-activate 2>&1
    $output | Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -eq 0) {
        "=== SUCCESS $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') exit=$LASTEXITCODE ===" | Tee-Object -FilePath $LogFile -Append
        exit 0
    }
    Start-Sleep -Seconds $IntervalSec
}

"=== TIMEOUT $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Tee-Object -FilePath $LogFile -Append
exit 1
