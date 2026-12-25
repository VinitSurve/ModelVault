# ModelVault Windows Server Setup Script (Native Deployment)
# Keeps all storage, database, certs, and venv isolated under E:\ModelVault
# NEVER modifies HomeVault.

param(
    [string]$RootDir = "E:\ModelVault",
    [string]$RepoDir = "$PSScriptRoot\..\..",
    [string]$LanIp   = "",
    [string]$LlamaBin = ""
)

$ErrorActionPreference = "Stop"

$ModelsDir = "$RootDir\models"
$DataDir   = "$RootDir\data"
$LogsDir   = "$RootDir\logs"
$CertsDir  = "$RootDir\certs"
$BackupsDir = "$RootDir\backups"
$VenvDir   = "$RootDir\.venv"
$EnvFile   = "$RootDir\.env"

New-Item -ItemType Directory -Force -Path $ModelsDir, $DataDir, $LogsDir, $CertsDir, $BackupsDir | Out-Null

if (-not $LanIp) {
    $detected = Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
        Select-Object -First 1 -ExpandProperty IPAddress
    $LanIp = if ($detected) { $detected } else { "127.0.0.1" }
}

if (-not (Test-Path "$VenvDir\Scripts\python.exe")) {
    Write-Host "[1/4] Creating isolated Python 3.12 virtualenv at $VenvDir ..."
    uv venv --python 3.12 $VenvDir
}

Write-Host "[2/4] Installing modelvault-server into $VenvDir ..."
uv pip install --python "$VenvDir\Scripts\python.exe" -e "$RepoDir\server"

$env:MODELVAULT_STORAGE_DIR = $ModelsDir
$env:MODELVAULT_DB_PATH     = "$DataDir\modelvault.db"

Write-Host "[3/4] Initializing SQLite database & migrations ..."
& "$VenvDir\Scripts\modelvault-server.exe" init-db

if (-not (Test-Path "$CertsDir\server-cert.pem")) {
    Write-Host "[4/4] Generating local LAN SAN TLS certificate for $LanIp ..."
    & "$VenvDir\Scripts\modelvault-server.exe" gen-cert --out-dir $CertsDir --ip $LanIp
}

if (-not (Test-Path $EnvFile)) {
    @"
MODELVAULT_HOST=$LanIp
MODELVAULT_PORT=8443
MODELVAULT_ENV=production
MODELVAULT_STORAGE_DIR=$ModelsDir
MODELVAULT_DB_PATH=$DataDir\modelvault.db
MODELVAULT_TLS_CERT=$CertsDir\server-cert.pem
MODELVAULT_TLS_KEY=$CertsDir\server-key.pem
MODELVAULT_LLAMA_BIN=$LlamaBin
MODELVAULT_LLAMA_PORT=18081
MODELVAULT_LLAMA_CTX=2048
MODELVAULT_CORS_ORIGINS=https://${LanIp}:8443,http://localhost:5173,http://127.0.0.1:5173
MODELVAULT_DASHBOARD_DIST=$RepoDir\dashboard\dist
"@ | Set-Content -Path $EnvFile -Encoding ASCII
    Write-Host "Wrote config to $EnvFile"
}

Write-Host "[5/5] Ensuring MODELVAULT_KEY_PEPPER is configured in $EnvFile ..."
& "$VenvDir\Scripts\modelvault-server.exe" init-pepper --env-file $EnvFile | Out-Null

Write-Host ""
Write-Host "ModelVault Windows setup complete."
Write-Host "Next steps:"
Write-Host "  1. Restrict ACLs on $EnvFile, $CertsDir\server-key.pem, $DataDir, and $ModelsDir to SYSTEM, Administrators, and your user."
Write-Host "  2. (Elevated PowerShell) Allow LAN port on Private profile ONLY:"
Write-Host "     New-NetFirewallRule -DisplayName 'ModelVault HTTPS LAN' -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private"
Write-Host "  3. Create your initial admin key in Windows Credential Manager (zero plaintext printed):"
Write-Host "     $VenvDir\Scripts\modelvault-server.exe bootstrap --device-name windows-admin --platform windows --project-name personal --store-keyring --expires-days 7"
Write-Host "  4. Start server: .\deploy\windows\start.ps1 -RootDir $RootDir"
