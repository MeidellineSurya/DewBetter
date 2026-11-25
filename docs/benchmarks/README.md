# Scan latency benchmarks

Measured with `backend/scripts/benchmark_scans.py`, which drives the real API in one process. It uses Postgres, Tesseract and Ollama on the same machine, and the 60 real Open Beauty Facts label photos from `ml/data/real/photos/`. Requests run one at a time, so these figures are latency for one user, not throughput under load. Raw numbers are in the JSON file for each run. The decisions they led to are in DECISION_LOG.md D-038.

```bash
cd backend && .venv/bin/python scripts/benchmark_scans.py --repeats 3
```

## 2026-11-25: Apple M5, 16 GB

**Software:** macOS 26.3.1, Python 3.12.2, Tesseract 5.5.4, Ollama 0.40.18. The cleanup model was `dewbetter-cleanup:q8_0`, the 8-bit GGUF export of the Phase 6 fine-tune.

### Warm: 3 passes over the 60 photos, 180 scans

| Stage | p50 | p95 | Share of a typical scan (p50) |
|---|---|---|---|
| preprocess (decode, orient, resize) | 37 ms | 116 ms | 3% |
| ocr (Tesseract) | 256 ms | 746 ms | 22% |
| **llm_cleanup (whole model call)** | **843 ms** | **4,286 ms** | **72%** |
| ↳ llm_load (Ollama: loading the model) | 1.3 ms | 1.5 ms | |
| ↳ llm_inference (Ollama: prompt and answer) | 832 ms | 4,273 ms | |
| matching (database match, flags, interactions) | 32 ms | 81 ms | 3% |
| **total (whole photo pipeline)** | **1,170 ms** | **3,796 ms** | |
| whole request, as the client waits for it | 1,179 ms | 3,805 ms | |

**Scan outcomes:**
- **Model used:** 147 scans.
- **Fell back to the rule-based splitter:** 21 scans, the same 7 photos in each pass. All 21 hit the answer limit, a repetition loop.
- **No text found:** 12 scans, the same 4 photos in each pass. These return 422 before the model runs.

The per-stage percentiles cover different sets of scans: the "no text" scans have no cleanup or matching stage but do count in `total`. So `total`'s p95 can come out below `llm_cleanup`'s.

### Cold start: the model unloaded first, one scan

| Stage | Time |
|---|---|
| llm_load | 296 ms |
| llm_inference | 672 ms |
| total | 1,429 ms |

The 531 MB model file was already in the operating system's file cache from earlier runs. After a reboot, the first load also has to read it from disk, which this run doesn't measure. Ollama keeps the model in memory for `CLEANUP_KEEP_ALIVE`, 30 minutes by default, so only the first scan after an idle spell pays this.

### For comparison: the rule-based splitter, no model, 60 scans

| Stage | p50 | p95 |
|---|---|---|
| preprocess | 22 ms | 100 ms |
| ocr | 238 ms | 735 ms |
| matching | 27 ms | 82 ms |
| total | 286 ms | 831 ms |

### What the numbers say

1. **Model inference is the bottleneck:** about 0.83 s of a typical 1.17 s scan. OCR comes second at about 0.26 s. Model loading is negligible once the model is in memory, and matching takes 0.03 s.
2. **Repetition loops make the slow tail.** About 1 scan in 8 (21 of 168 that reached cleanup) loops until the answer limit and then falls back to the splitter. Those scans spend seconds producing output that is thrown away, and they are the scans above the 95th percentile.
3. **What the model costs:** about 0.9 s at p50 and 3 s at p95, for an ingredient F1 of 0.767 against the splitter's 0.646 on the same photos (`ml/results/README.md`).

### Next levers, not built

- **Stop loops early:** stream the answer and abandon it the moment an entry repeats. That would turn the slowest scans into quick fallbacks. It is the biggest p95 win available.
- **Shorter prompts:** the system prompt is re-read on every call. Ollama can reuse a cached prompt prefix, but that wasn't measured here.
- **OCR:** page segmentation mode and cropping to the ingredient panel. They would affect both OCR time and accuracy, and are untested.
