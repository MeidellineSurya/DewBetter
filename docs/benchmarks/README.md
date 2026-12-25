# Benchmarks

Scan latency, the planner evaluation, the wishes evaluation and the AI quality gate's runs in CI, each with its raw JSON.

# Scan latency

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

## 2026-12-08: run again, and sampled (DECISION_LOG.md D-063)

```bash
cd backend && .venv/bin/python scripts/evaluate_planner.py                              # as the app runs
cd backend && .venv/bin/python scripts/evaluate_planner.py --temperature 0.7 --runs 5   # seeds 1 to 5
```

- **`planner-2026-12-08.json`, temperature 0:** every planner made exactly the same choices on every week as on 4 December. Only the times differ: 276 s for qwen2.5:7b's 9 weeks, against 195 s.
- **`planner-2026-12-08-t0.7-x5.json`, temperature 0.7, five seeds:** how much a result depends on the one path temperature 0 takes. The rules planner has no randomness, so it runs once.

| Planner | Week-runs finished | Weeks finished in all 5 runs | Questions | Turns left out | Model replies | Refused calls | Time |
|---|---|---|---|---|---|---|---|
| Rules planner | 9 of 9 | 9 of 9 | 5 | 8 | none | 0 | 0.9 s |
| qwen2.5:7b | 43 of 45 | 7 of 9 | 31 | 61 | 541 | 25 | 1,557 s |
| qwen2.5:3b | 40 of 45 | 6 of 9 | 29 | 67 | 551 | 14 | 1,780 s |
| llama3.2:3b | 4 of 45 | 0 of 9 | 1 | 4 | 1,259 | 258 | 1,457 s |

Questions and turns left out count only the runs that finished. qwen2.5:7b's two unfinished runs ran out of its 40 replies on the two busiest weeks.

# Wishes evaluation

Measured with `backend/scripts/evaluate_wishes.py` (`make evaluate-wishes`). Each model reads the same 18 sentences, written by the developer, holding 27 wishes, with the app's own checks. Decisions: DECISION_LOG.md D-062 and D-063.

| File | qwen2.5:7b | qwen2.5:3b | llama3.2:3b |
|---|---|---|---|
| `wishes-2026-12-07-first-round.json`: four lists, no checks | 3 of 18 exact, 62 wishes invented | 5 of 18, 60 invented | 1 of 18, 126 invented |
| `wishes-2026-12-07.json`: one quoted list, checked | 18 of 18 exact | 15 of 18, 4 missed | 14 of 18, 11 missed |
| `wishes-2026-12-10.json`: and only quoted text shown back | 18 of 18 exact | 15 of 18, 4 missed | 14 of 18, 11 missed |

- With the checks, no model invented a wish. "Stopped by the checks" was 4, 9 and 26 readings, then 4, 9 and 27.
- **Sentences from other people** run with `--cases FILE`, once, and only if `backend/app/agent/wishes.py` matches the tag the script names: `wishes-reader-v1` for the first 10, `wishes-reader-v2` for the next 20. They're saved as `wishes-outside-<date>.json`.
- **Since D-068, `make evaluate-wishes` runs 28 sentences:** the developer's 18 and the first 10 from other people.

## 2026-12-24: sentences from other people, run once (DECISION_LOG.md D-067)

10 people who aren't developers each wrote one sentence for the same week and products. The expected readings, written down before the run, are in `wishes-outside.json`. The reader was `wishes-reader-v1`, on an Apple M5 with Ollama 0.40.18.

| File | qwen2.5:7b | qwen2.5:3b | llama3.2:3b |
|---|---|---|---|
| `wishes-outside-2026-12-24.json` | 2 of 10 exact, 8 of 20 missed, 13 invented | 3 of 10, 13 missed, 21 invented | 2 of 10, 17 missed, 11 invented |

- **"Invented" here means a wish kept past the checks** that isn't in the expected reading: a wrong kind or wrong days, from words the person did write. The checks stopped 12, 14 and 35 readings.
- **Each sentence's entry** has what each model read and what the checks stopped, so anyone can score the judgment calls listed in D-067 another way.

## 2026-12-25: 20 more sentences, run once on each reader (DECISION_LOG.md D-068, D-069)

20 more people, none of whom wrote or saw the first 10, each wrote one sentence for the same week and products. The expected readings, 33 wishes in all, were committed before any model read them, in `wishes-outside-round-2.json`. Both readers ran once, on an Apple M5 with Ollama 0.40.18: `wishes-reader-v2`, with the two fixes from D-068, and `wishes-reader-v1`, run from `main`.

| File | qwen2.5:7b | qwen2.5:3b | llama3.2:3b |
|---|---|---|---|
| `wishes-outside-2026-12-25-v1.json` | 8 of 20 exact, 29 of 33 missed, 22 invented | 9 of 20, 31 missed, 10 invented | 8 of 20, 32 missed, 16 invented |
| `wishes-outside-2026-12-25-v2.json` | 10 of 20 exact, 29 of 33 missed, 21 invented | 5 of 20, 32 missed, 40 invented | 7 of 20, 32 missed, 21 invented |

- **The checks stopped** 25, 31 and 96 readings for v1, and 26, 20 and 86 for v2.
- **11 of the 20 sentences ask for nothing the app can act on,** so reading nothing is right. On the other 9, qwen2.5:7b read 2 exactly with either reader.
- **D-069 lists the judgment calls** in the key: 9 sentences could be read two ways.

# AI quality gate in CI

The wish sentences (18 until D-068, then 28) and the 9 test weeks, run by `.github/workflows/ai-quality.yml` on GitHub's CPU runners, plus the broken prompts and the controls from `backend/evals/mutants.py`. All runs used qwen2.5:7b with Ollama 0.40.18 at temperature 0. Each report is judged against `backend/evals/baseline.json`. Decisions: DECISION_LOG.md D-066 and D-070.

| File | llama.cpp's CPU code | Unchanged code | Broken prompts caught | Controls passed | Held-out controls passed |
|---|---|---|---|---|---|
| `ai-gate-2026-12-23.json` | mostly AVX-512, as each runner chose | 3 runs of each test set: all the same | 6 of 10 | 1 of 2 | |
| `ai-gate-2026-12-24.json` | AVX2 on every job | 5 runs of each test set, on 4 processor models in all: all the same, week by week | 6 of 10 | 7 of 7 | |
| `ai-gate-2026-12-25.json`: the v2 wish reader, 28 sentences | AVX2 on every job | 3 runs of each test set, on 3 processor models: all the same | 7 of 10 | 7 of 7 | 1 of 3 |

- **2026-12-25: two mutant runs, identical** on the 17 reports they share, across 5 processor models. The first had only the 7 original controls. Their movement set the wishes tolerance (1 fewer exact, 6 more stopped), which was committed before the held-out controls were judged.
- **The held-out controls never set a tolerance.** Both planner ones used up 40 replies on the six-product week, which unchanged code finishes in 21; each entry has `replies_per_week`.

- **The first two files differ on unchanged code.** The planner left out 14 turns on the AVX-512 code and 13 on the AVX2 code. That difference is why every job now runs the AVX2 code.
- **The 2026-12-23 reports are judged with that day's rules:** totals, no tolerance. Those of 2026-12-24 count questions and turns only on the weeks finished in both runs. They allow the planner 1 more turn left out, the most any control moved it.
- **Each 2026-12-24 entry** records the processor, the planner's outcome for each week, the rules it broke at the final tolerance (`broken`) and at none (`broken_at_tolerance_0`), and the gate's full report.
