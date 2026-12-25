# ADR-0004: Mac-Local Inference Without Intentional Persistent Weight Writes

- **Status:** Proposed (pending Experiment A)
- **Date:** 2026-12-25

## Context
Mode A requires running inference on the Apple M5 without intentionally saving persistent model-weight files on the MacBook Air SSD. However, standard ML runtimes (`llama.cpp`, `mlx-lm`, `safetensors`) typically expect a filesystem path and often call `mmap()`.

Furthermore, macOS virtual memory may page RAM contents out to SSD swap under memory pressure.

## Decision
1. **Application-level guarantee only**: ModelVault commits to **not intentionally writing persistent model-weight files** to the Mac SSD and never silently populating local caches (e.g., disabling default Hugging Face/MLX disk caching). We explicitly **do not** claim zero OS-level disk writes because macOS may swap under memory pressure.
2. **Experimentally evaluate three loading mechanisms in Phase 1 (Experiment A)**:
   - **Option 1: In-memory / RAM-disk mount (`hdiutil attach -nomount ram://...`)** — gives standard runtimes a POSIX path while backing storage lives strictly in RAM; detach on unload immediately frees RAM. Note: macOS may still page RAM-disk memory to swap under pressure.
   - **Option 2: Direct memory-buffer loader** — passing an in-memory buffer / fd directly into `llama.cpp` or a custom C/Python binding if supported without double-copying.
   - **Option 3: Authenticated network-backed mount (SMB / HTTP FUSE)** — test only as a benchmark baseline; do not assume `mmap` over SMB is efficient or resilient to network drops.
3. **Mandatory pre-flight budget check**: Before fetching model bytes, estimate required memory (`weights + KV cache + runtime overhead + safety buffer`) and compare against available Mac unified memory and current memory pressure.
4. **Swap, disk activity & pressure telemetry**: Surface macOS memory pressure, disk I/O activity, and swap delta (`sysctl vm.swapusage`) during benchmarking and load diagnostics. Measure **peak memory during loading** (not only steady-state). Do **not** claim zero SSD writes if macOS swap increases.

## Consequences
- If Option 1 (RAM disk) causes double memory usage (RAM disk copy + Metal/heap runtime copy), max usable model size on a 16 GB MacBook Air may be limited to ~3–5 GB quantized models. Experiment A must measure this exact overhead before committing to an implementation.
