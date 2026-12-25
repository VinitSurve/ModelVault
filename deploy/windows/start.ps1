# Start ModelVault Windows server using isolated venv and .env file
param(
    [string]$RootDir = "E:\ModelVault"
)

$ErrorActionPreference = "Stop"
$EnvFile = "$RootDir\.env"
$VenvExe = "$RootDir\.venv\Scripts\modelvault-server.exe"

if (-not (Test-Path $EnvFile)) {
    throw "Missing $EnvFile. Run deploy\windows\setup.ps1 first."
}

Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#")) { return }
    $idx = $line.IndexOf("=")
    if ($idx -gt 0) {
        $k = $line.Substring(0, $idx).Trim()
        $v = $line.Substring($idx + 1).Trim()
        [System.Environment]::SetEnvironmentVariable($k, $v, "Process")
    }
}

Write-Host "Starting ModelVault server on https://$($env:MODELVAULT_HOST):$($env:MODELVAULT_PORT) ..."
& $VenvExe serve
