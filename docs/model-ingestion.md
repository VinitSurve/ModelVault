# Model Ingestion Guide

Initial releases use **manual ingestion** so you retain complete control over what enters `E:\ModelVault\models\`. ModelVault never silently downloads weights or moves/deletes existing files without explicit confirmation.

## Supported Formats
| Format | Mode A (Mac M5) | Mode B (Windows CPU) | Notes |
|---|---|---|---|
| **GGUF** | Supported (`llama.cpp-metal`) | Supported (`llama.cpp-cpu`) | Primary verified hybrid format |
| **MLX** | Declared (`mlx-lm`, unbenchmarked) | Unsupported | Mac-only format |
| **Safetensors** | Requires conversion | Unsupported directly | Convert to GGUF or MLX first |

## Step-by-Step Workflow (Windows PC)
1. Place model files inside `E:\ModelVault\models\` (e.g., `E:\ModelVault\models\qwen\qwen2.5-0.5b-instruct-q4_k_m.gguf`).
2. Never place files outside the storage root or use symlinks escaping it — the server rejects traversal and symlink escapes.
3. Register via **CLI**, **Dashboard → Model Library → Register Model**, or `POST /api/v1/models`:
   ```bash
   modelvault models register \
     --slug qwen2.5-0.5b-instruct \
     --name "Qwen 2.5 0.5B Instruct" \
     --file qwen/qwen2.5-0.5b-instruct-q4_k_m.gguf \
     --version q4_k_m \
     --provider qwen
   ```
4. During registration, the server automatically:
   - Confines and validates the relative path.
   - Parses GGUF binary header metadata (`architecture`, `context_length`, `tensor_count`).
   - Infers quantization from the filename when present.
   - Computes and stores the full **SHA-256** digest.
   - Populates honest per-mode compatibility rows.
5. Re-verify integrity any time via `modelvault models verify <slug>` (marks versions `ready`, `corrupted`, or `missing`).
6. Multi-file versions can be added via `POST /api/v1/models/{id}/versions` with multiple `{relative_path, role}` entries.
