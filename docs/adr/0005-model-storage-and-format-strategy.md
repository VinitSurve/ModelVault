# ADR-0005: Central Model Storage & Format Compatibility Strategy

- **Status:** Accepted (GGUF verified cross-platform in Phase 1)
- **Date:** 2026-12-25

## Context
The Windows PC (~800 GB storage) is the single authoritative store for model weights. Candidate formats include **GGUF**, **Safetensors**, and **MLX-compatible directories/weights**.

## Decision
1. **Strict separation of metadata and weights**:
   - Model weights live exclusively in a configured external directory (`MODELVAULT_STORAGE_DIR`) outside Git, SQLite, and Docker image layers.
   - SQLite stores only metadata: model identity, versions, format, file manifest, byte sizes, SHA-256 hashes, source metadata, architecture details, and declared runtime compatibility.
2. **Manual ingestion for initial release**: Users place model files in managed storage and register/scan them via CLI or API. Automated Hugging Face pulling is deferred.
3. **Honest format compatibility (no universal claims)**:
   - **GGUF** (primary hybrid candidate): Expected to support **both** Mode A (`llama.cpp` Metal) and Mode B (`llama.cpp` CPU).
   - **Safetensors**: Often multi-file (`*.safetensors`, `config.json`, tokenizer files). Candidate for Mode A via MLX conversion/loading if supported; **not** natively supported by `llama.cpp` CPU without conversion.
   - **MLX-compatible format**: Mac-only (Mode A via `mlx-lm`); explicitly marked incompatible with Mode B (Windows CPU).
4. **Immutable content verification**: Record SHA-256 per file at registration time and verify integrity during or after transfer.

## Storage Location (Verified)
- Windows central storage root defaults to `E:\ModelVault\models\` (`310.25 GB` free on `E:\` at Phase 1 inspection), strictly separated from `HomeVault` (`C:\Users\Admin\Documents\HomeVault`).
