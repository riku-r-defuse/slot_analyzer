# Copy mitmproxy .cer to Desktop (iPhone needs .cer not .pem)
$srcDir = Join-Path $env:USERPROFILE ".mitmproxy"
$cer = Join-Path $srcDir "mitmproxy-ca-cert.cer"

if (-not (Test-Path $cer)) {
    Write-Host "ERROR: cert not found. Run start_mitm_capture.ps1 first."
    exit 1
}

$destDirs = @(
    [Environment]::GetFolderPath("Desktop"),
    (Join-Path $env:USERPROFILE "OneDrive")
)

foreach ($base in $destDirs) {
    if (-not (Test-Path $base)) { continue }
    $desktop = Join-Path $base "Desktop"
    $onedriveDesktop = Join-Path $base ([char]0x30c7 + [char]0x30b9 + [char]0x30af + [char]0x30c8 + [char]0x30c3 + [char]0x30d7)
    foreach ($dir in @($desktop, $onedriveDesktop, (Join-Path $env:USERPROFILE "OneDrive\Desktop"))) {
        if (Test-Path $dir) {
            Copy-Item $cer (Join-Path $dir "mitmproxy-cert.cer") -Force
            Write-Host "Copied: $(Join-Path $dir 'mitmproxy-cert.cer')"
        }
    }
}

# Also OneDrive Japanese desktop path
$jpDesktop = Join-Path $env:USERPROFILE "OneDrive\デスクトップ"
if (Test-Path $jpDesktop) {
    Copy-Item $cer (Join-Path $jpDesktop "mitmproxy-cert.cer") -Force
    Write-Host "Copied: $(Join-Path $jpDesktop 'mitmproxy-cert.cer')"
}

Write-Host "Done. Use mitmproxy-cert.cer on iPhone."
