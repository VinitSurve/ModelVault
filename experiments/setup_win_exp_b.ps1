# Isolated Phase 1 Experiment B setup script for Windows PC
# Keeps all binaries, models, and Python dependencies strictly under E:\modelvault\exp1
# Does NOT touch HomeVault or install global packages.

$ErrorActionPreference = "Stop"

$BaseDir   = "E:\modelvault\exp1"
$BinDir    = "$BaseDir\bin"
$ModelsDir = "$BaseDir\models"
$VenvDir   = "$BaseDir\.venv"
$LlamaZip  = "$BaseDir\llama-b13710-bin-win-cpu-x64.zip"
$LlamaUrl  = "https://github.com/ggml-org/llama.cpp/releases/download/b13710/llama-b13710-bin-win-cpu-x64.zip"
$ModelFile = "$ModelsDir\qwen2.5-0.5b-instruct-q4_k_m.gguf"
$ModelUrl  = "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"
$ModelSha  = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"

New-Item -ItemType Directory -Force -Path $BinDir, $ModelsDir | Out-Null

# 1. Isolated Python 3.12 virtualenv via uv
if (-not (Test-Path "$VenvDir\Scripts\python.exe")) {
    Write-Host "[1/4] Creating isolated uv venv (Python 3.12) at $VenvDir ..."
    uv venv --python 3.12 $VenvDir
}
Write-Host "[2/4] Installing fastapi, uvicorn, httpx, psutil into isolated venv ..."
uv pip install --python "$VenvDir\Scripts\python.exe" fastapi uvicorn httpx psutil

# 2. Download llama.cpp b13710 Windows x64 CPU binary
if (-not (Get-ChildItem -Path $BinDir -Filter "llama-server.exe" -Recurse -ErrorAction SilentlyContinue)) {
    Write-Host "[3/4] Downloading llama.cpp b13710 (win-cpu-x64) ..."
    curl.exe -L --fail -o $LlamaZip $LlamaUrl
    Expand-Archive -Path $LlamaZip -DestinationPath $BinDir -Force
    Remove-Item -Force $LlamaZip
}
$LlamaExe = Get-ChildItem -Path $BinDir -Filter "llama-server.exe" -Recurse | Select-Object -First 1
if (-not $LlamaExe) { throw "llama-server.exe not found after extraction!" }
Write-Host "llama-server: $($LlamaExe.FullName)"
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $LlamaExe.FullName --version 2>&1 | Select-Object -First 5
$ErrorActionPreference = $prevEAP

# 3. Download small test GGUF and verify SHA-256
if (-not (Test-Path $ModelFile)) {
    Write-Host "[4/4] Downloading qwen2.5-0.5b-instruct-q4_k_m.gguf (~469 MB) ..."
    curl.exe -L --fail -o $ModelFile $ModelUrl
}
$ActualSha = (Get-FileHash -Path $ModelFile -Algorithm SHA256).Hash.ToLower()
$SizeBytes = (Get-Item $ModelFile).Length
Write-Host "Model size: $SizeBytes bytes"
Write-Host "Model SHA-256: $ActualSha"
if ($ActualSha -ne $ModelSha) {
    Write-Host "WARNING: SHA-256 differs from expected ($ModelSha)!" -ForegroundColor Yellow
} else {
    Write-Host "SHA-256 MATCH VERIFIED." -ForegroundColor Green
}

Write-Host "SETUP COMPLETE."
