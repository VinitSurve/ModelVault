#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CLI_DIR="$REPO_ROOT/cli"

if ! command -v uv >/dev/null 2>&1; then
  echo "ERROR: uv is required. Install via: brew install uv"
  exit 1
fi

echo "[1/2] Creating isolated Python 3.12 virtualenv in cli/.venv ..."
uv venv --python 3.12 "$CLI_DIR/.venv"

echo "[2/2] Installing modelvault-cli ..."
uv pip install --python "$CLI_DIR/.venv/bin/python" -e "$CLI_DIR"

echo ""
echo "ModelVault Mac CLI ready:"
echo "  $CLI_DIR/.venv/bin/modelvault --help"
echo ""
echo "Next steps:"
echo "  1. Pair with your Windows server (stores API key in macOS Keychain):"
echo "     $CLI_DIR/.venv/bin/modelvault server connect --url https://<WINDOWS_IP>:8443 --ca-cert /path/to/server-cert.pem"
echo "  2. Run diagnostics:"
echo "     $CLI_DIR/.venv/bin/modelvault doctor"
