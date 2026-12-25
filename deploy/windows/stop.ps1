# Stop ModelVault Windows server & managed llama-server ONLY (never touches HomeVault)
param(
    [string]$RootDir = "E:\ModelVault"
)

$ErrorActionPreference = "SilentlyContinue"
$targetPrefix = $RootDir.ToLower()

Get-Process -Name "modelvault-server", "uvicorn" | ForEach-Object {
    if ($_.Path -and $_.Path.ToLower().StartsWith($targetPrefix)) {
        Write-Host "Stopping $($_.Name) (PID $($_.Id)) ..."
        Stop-Process -Id $_.Id -Force
    }
}
Get-Process -Name "llama-server" | ForEach-Object {
    if ($_.Path -and $_.Path.ToLower().StartsWith($targetPrefix)) {
        Write-Host "Stopping llama-server (PID $($_.Id)) ..."
        Stop-Process -Id $_.Id -Force
    }
}
Write-Host "Done."
