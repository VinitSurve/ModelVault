# Backup & Recovery

## What to Back Up
- **SQLite metadata database** (`E:\ModelVault\data\modelvault.db`) — contains models, versions, hashes, devices, projects, hashed API keys, and audit logs.
- **Configuration** (`E:\ModelVault\.env`) — store securely offline (never commit to Git).
- **TLS cert & key** (`E:\ModelVault\certs\`) — optional; can be regenerated if clients are re-paired.
- **Model weights** (`E:\ModelVault\models\`) — usually re-downloadable from original sources; back up only custom/fine-tuned or irreplaceable weights.

## Online Safe SQLite Backup
Do **not** copy a live WAL-mode `.db` file blindly with `Copy-Item`. Use SQLite's online backup API via:
```powershell
.\deploy\windows\backup.ps1 -RootDir E:\ModelVault
```
or directly:
```powershell
E:\ModelVault\.venv\Scripts\modelvault-server.exe backup-db --dest E:\ModelVault\backups\modelvault-backup.db
```

## Verify Backup Integrity
```powershell
python -c "import sqlite3; c=sqlite3.connect(r'E:\ModelVault\backups\modelvault-backup.db'); print(c.execute('PRAGMA integrity_check;').fetchone())"
```

## Restore Procedure
1. Stop ModelVault (`.\deploy\windows\stop.ps1`).
2. Replace `E:\ModelVault\data\modelvault.db` (and remove stale `-wal` / `-shm` sidecar files).
3. Start ModelVault (`.\deploy\windows\start.ps1`).
4. Run `modelvault doctor` and `modelvault models verify <slug>` to confirm DB and disk weights match.
