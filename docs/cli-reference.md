# CLI Reference (`modelvault`)

Install into an isolated environment via `deploy/mac/setup.sh` (or `uv pip install -e cli/`).

```bash
modelvault --help
```

## Pairing & Status
```bash
# Pair Mac with Windows server (stores API key securely in OS keychain — never plaintext JSON)
modelvault server connect \
  --url https://<WINDOWS_IP>:8443 \
  --ca-cert /path/to/server-cert.pem \
  --llama-bin /path/to/llama-server \
  --streams 4

modelvault status [--json]
modelvault server status [--json]
modelvault server disconnect
modelvault diagnostics
modelvault doctor
```

## Model Management
```bash
modelvault models list [--search Q] [--format gguf|safetensors|mlx] [--mode mac-local|pc-remote] [--json]
modelvault models search <query> [--json]
modelvault models inspect <model-id-or-slug> [--json]
modelvault models register --slug <slug> --name "<Display Name>" --file <rel/path.gguf> [--version v1] [--provider qwen]
modelvault models verify <model-id-or-slug> [--json]
modelvault models remove <model-id-or-slug> [--delete-files] [--yes]
```

## Hybrid Inference
```bash
# Evaluate/recommend best feasible mode (never selects an unavailable mode)
modelvault inference modes --model-id <slug> [--preference auto|mac-local|pc-remote] [--json]

# Load model (Mode A streams over parallel HTTPS Range into macOS RAM disk + Metal; Mode B loads on Windows CPU)
modelvault inference load <slug> --mode auto|mac-local|pc-remote [--ctx 2048]

# Stream chat response
modelvault inference chat -p "Explain HTTP Range requests." --mode auto|mac-local|pc-remote [--max-tokens 256] [--temperature 0.2]

# Quick 3-prompt benchmark
modelvault inference benchmark --mode mac-local|pc-remote

# Unload model and detach RAM disk / release memory
modelvault inference unload [--mode all|mac-local|pc-remote]
```

## Security & Administration
```bash
modelvault devices list [--json]
modelvault devices register <name> --platform macos|windows|linux [--arch arm64]
modelvault devices revoke <device-id>

modelvault projects list [--json]
modelvault projects create <name> [--description "..."]

modelvault keys list [--json]
modelvault keys create --device <id> --project <id> --scopes status:read,models:list,models:read,inference:run [--name label] [--expires-days 90]
modelvault keys rotate <key-id> [--keep-previous]
modelvault keys revoke <key-id>
```

## Server Admin CLI (`modelvault-server`)
Run on the Windows PC inside `E:\ModelVault\.venv`:
```powershell
modelvault-server init-db
modelvault-server backup-db --dest E:\ModelVault\backups\manual.db
modelvault-server bootstrap --device-name windows-admin --platform windows
modelvault-server gen-cert --out-dir E:\ModelVault\certs --ip <WINDOWS_IP>
modelvault-server serve
```
