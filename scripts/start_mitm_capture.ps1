# pscube_uid capture helper (PC side)
# Usage:
#   .\scripts\start_mitm_capture.ps1 -Shop omega
#   .\scripts\start_mitm_capture.ps1 -Shop f1
param(
    [ValidateSet("omega", "f1")]
    [string]$Shop = "omega",
    [switch]$OpenFirewall
)

$ErrorActionPreference = "Continue"

$ShopProfiles = @{
    omega = @{
        Name = "エンターテイメントオメガ寺町 (7047)"
        AppStep = "DMM Pachi Town app -> オメガ寺町 -> スロット台データ"
        PcStep = "https://p-town.dmm.com/shops/kyoto/7047 -> 台データ"
        Extract = "python scripts/extract_pscube_from_mitm.py --shop entertainment_omega_teramachi"
        Activate = "python scripts/activate_omega_pscube.py cXXXXXX"
    }
    f1 = @{
        Name = "F-1 (7055)"
        AppStep = "DMM Pachi Town app -> F-1 -> スロット台データ"
        PcStep = "https://p-town.dmm.com/shops/kyoto/7055/jackpot -> 台データ"
        Extract = "python scripts/extract_pscube_from_mitm.py --shop f1_kyoto_kawaramachi"
        Activate = "python scripts/activate_f1_pscube.py cXXXXXX"
    }
}

$Profile = $ShopProfiles[$Shop]

$MitmCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Packages\PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\LocalCache\local-packages\Python312\Scripts\mitmweb.exe")
    (Join-Path $env:LOCALAPPDATA "Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\local-packages\Python313\Scripts\mitmweb.exe")
)

$MitmWebExe = $MitmCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

function Get-ListeningPid {
    param([int]$Port)
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($conn) { return $conn.OwningProcess }
}

function Stop-StaleMitmProxy {
    param([int]$Port = 8080)
    $ownerPid = Get-ListeningPid -Port $Port
    if (-not $ownerPid) { return }

    $proc = Get-Process -Id $ownerPid -ErrorAction SilentlyContinue
    if (-not $proc) { return }

    $isMitm = ($proc.ProcessName -match "python|mitm")
    if ($isMitm) {
        Write-Host "Port $Port is in use by $($proc.ProcessName) (PID $ownerPid). Stopping old mitmproxy..." -ForegroundColor Yellow
        Stop-Process -Id $ownerPid -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
        return
    }

    Write-Host "ERROR: Port $Port is already used by $($proc.ProcessName) (PID $ownerPid)" -ForegroundColor Red
    Write-Host "Stop that process, or run: Stop-Process -Id $ownerPid -Force"
    exit 1
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " pscube_uid capture: $($Profile.Name)" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

if (-not $MitmWebExe) {
    Write-Host "Installing mitmproxy..." -ForegroundColor Yellow
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m pip install mitmproxy
        $MitmWebExe = $MitmCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (-not $MitmWebExe) {
        & python -m pip install mitmproxy
        $MitmWebExe = $MitmCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
}

if (-not $MitmWebExe) {
    Write-Host "ERROR: mitmweb.exe not found" -ForegroundColor Red
    Write-Host "Run: python -m pip install mitmproxy"
    exit 1
}

$ip = (Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.PrefixOrigin -ne "WellKnown" } |
    Select-Object -First 1).IPAddress

if (-not $ip) {
    $ip = "(run ipconfig to find IPv4)"
}

Write-Host "[共通セットアップ]" -ForegroundColor Green
Write-Host ""
Write-Host "  A. PCブラウザのみ使う場合"
Write-Host "     Windows 設定 -> ネットワーク -> プロキシ -> 手動"
Write-Host "     127.0.0.1 : 8080"
Write-Host "     証明書: デスクトップの mitmproxy-cert.pem を信頼されたルートにインポート"
Write-Host "     または: .\scripts\export_mitm_cert.ps1"
Write-Host ""
Write-Host "  B. iPhone + ぱちタウンアプリ使う場合"
Write-Host "     Wi-Fi HTTP Proxy: $ip : 8080"
Write-Host "     Safari -> http://mitm.it -> 証明書インストール"
Write-Host "     証明書信頼: 設定 -> 一般 -> 情報 -> 証明書信頼設定"
Write-Host ""
Write-Host "[この店舗でやること]" -ForegroundColor Green
Write-Host ""
Write-Host "  1. $($Profile.AppStep)"
Write-Host "  2. または PC: $($Profile.PcStep)"
Write-Host ""
Write-Host "  3. mitmweb で確認: http://127.0.0.1:8081 -> 検索 pscube"
Write-Host "     URL例: .../dedamajyoho-P-townDMMpachi/cXXXXXX/cgi-bin/nc-m03-002.php"
Write-Host ""
Write-Host "  4. 別ターミナルで UID 抽出 (mitmweb 起動中に実行)"
Write-Host "     cd slot_analyzer"
Write-Host '     $env:PYTHONPATH = "src"'
Write-Host "     $($Profile.Extract)"
Write-Host ""
Write-Host "  5. 反映 + データ取得"
Write-Host "     $($Profile.Activate)"
Write-Host ""
Write-Host "iPhone で mitm.it が開かない場合:" -ForegroundColor Yellow
Write-Host "  管理者 PowerShell で: .\scripts\open_mitm_firewall.ps1"
Write-Host "  または: .\scripts\start_mitm_capture.ps1 -Shop $Shop -OpenFirewall"
Write-Host ""

if ($OpenFirewall) {
    $firewallScript = Join-Path $PSScriptRoot "open_mitm_firewall.ps1"
    if (Test-Path $firewallScript) {
        Write-Host "Opening firewall for mitmproxy (port 8080)..." -ForegroundColor Yellow
        $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        if ($isAdmin) {
            & $firewallScript
        }
        else {
            Write-Host "UAC prompt: allow administrator access to open port 8080" -ForegroundColor Yellow
            Start-Process powershell.exe -Verb RunAs -ArgumentList @(
                "-NoProfile",
                "-ExecutionPolicy", "Bypass",
                "-File", "`"$firewallScript`""
            ) -Wait
        }
        Write-Host ""
    }
}

Stop-StaleMitmProxy -Port 8080

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Starting mitmweb -> http://127.0.0.1:8081" -ForegroundColor Cyan
Write-Host " Stop: Ctrl+C" -ForegroundColor DarkGray
Write-Host ""

$LogDir = Join-Path (Split-Path -Parent $PSScriptRoot) "data\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$MitmLog = Join-Path $LogDir "mitmweb_latest.log"
$MitmToken = Join-Path $LogDir "mitmweb_token.txt"
$WebPassword = "slotanalyzer"
Write-Host " Log: $MitmLog" -ForegroundColor DarkGray
Write-Host ""

$WebPassword | Set-Content -Path $MitmToken -NoNewline -Encoding ascii
"" | Set-Content -Path $MitmLog -Encoding utf8

& $MitmWebExe --set "web_password=$WebPassword" 2>&1 | ForEach-Object {
    $line = $_.ToString()
    Add-Content -Path $MitmLog -Value $line -Encoding utf8
    Write-Host $line
}
