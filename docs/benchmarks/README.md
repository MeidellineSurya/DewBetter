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

# Planner evaluation

Measured with `backend/scripts/evaluate_planner.py` (`make evaluate-planner`). It gives the rules planner and each model the same 9 test weeks, in memory: no database, Google or API. So it measures the planning alone. The models run in Ollama at temperature 0, so a run repeats. The decisions it led to are in DECISION_LOG.md D-055. Each JSON file holds every run and the full trace of each model's run on the design board's week.

## 2026-12-04: Apple M5, 16 GB, Ollama 0.40.18

| Planner | Weeks finished | Questions | Turns left out | Model replies | Refused calls | Time, all 9 weeks |
|---|---|---|---|---|---|---|
| Rules planner | 9 of 9 | 5 | 8 | none | 0 | 0.4 s |
| qwen2.5:7b | 9 of 9 | 6 | 12 | 90 | 2 | 195 s |
| qwen2.5:3b | 8 of 9 | 7 | 14 | 124 | 0 | 146 s |
| llama3.2:3b | 3 of 9 | 1 | 7 | 143 | 72 | 131 s |

- **Questions and turns left out** count only the weeks a planner finished.
- **Turns left out** are turns the plan's questions ask the person to give up. Seven of the rules planner's eight come from the week where two daily products can't share a day.
- **qwen2.5:7b** took 14 seconds for a typical week and 61 seconds for the slowest, the six-product week. A model reply takes about 1 to 3 seconds, plus about 6 seconds to load the model the first time.
- **`planner-2026-12-03-first-round.json`** is the first round, before the tools were changed for small models. It's kept for comparison.
