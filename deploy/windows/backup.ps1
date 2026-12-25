# Safe online SQLite backup for ModelVault
param(
    [string]$RootDir = "E:\ModelVault"
)

$ErrorActionPreference = "Stop"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$dest = "$RootDir\backups\modelvault-$stamp.db"
$env:MODELVAULT_DB_PATH = "$RootDir\data\modelvault.db"
$env:MODELVAULT_STORAGE_DIR = "$RootDir\models"
& "$RootDir\.venv\Scripts\modelvault-server.exe" backup-db --dest $dest
