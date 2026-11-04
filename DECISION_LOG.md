# Decision Log

Every non-trivial architecture decision, the alternatives rejected, and why. Entries are append-only: when a decision changes, add a new entry and mark the old one superseded.

**Status values:** Accepted · Open (decision deferred to a named phase) · Superseded by D-xxx

---

## D-001 — Monorepo layout; the agent lives inside the backend

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Decision:** Four top-level folders: `backend/` (FastAPI), `mobile/` (Expo), `ml/` (offline fine-tuning), `infra/` (local setup scripts). The Phase 10 scheduling agent will be a package inside the backend, `backend/app/agent/`, rather than a top-level `/agent`.
- **Why:** The agent needs the backend's database session, the routine and scheduling-rule models, and the Google Calendar tool with its encrypted OAuth tokens. As a separate top-level package it would either import backend internals across a package boundary or duplicate them. Keeping it inside means one Python environment, one test suite, one deployable.
- **Why `ml/` is separate:** its dependencies (torch, peft, bitsandbytes, trl) are large, GPU-oriented, and run on Colab or Kaggle. They must never be installed into the API runtime. The trained model file is the only thing that crosses from `ml/` to `backend/`.
- **Rejected:** top-level `/agent` package, for the coupling reasons above.
- **Revisit if:** the agent needs to run as its own process, for example a background worker on a schedule. It can then move out with a small, explicit interface.

## D-002 — Native Apple Silicon Homebrew alongside the existing Intel one

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Context:** The dev machine is an Apple M5, but its existing Homebrew is the Intel build at `/usr/local`, running under Rosetta 2. Everything it installs is an emulated x86_64 binary. Python 3.12 and Node at `/usr/local/bin` are universal binaries and already run natively.
- **Decision:** Install native Homebrew at `/opt/homebrew` and use it for Postgres, fnm, and later Tesseract. The Intel Homebrew stays in place for anything else that depends on it.
- **Why:** Phase 7 benchmarks OCR latency on this machine. Tesseract running under Rosetta would report slower numbers than the hardware really delivers.
- **Rejected:**
  - *Keep using Intel Homebrew:* works, but distorts benchmarks.
  - *Avoid Homebrew* (Postgres.app, fnm install script): native, but leaves no clean way to install Tesseract.

## D-003 — Node 24 LTS via fnm, pinned in `.node-version`

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Context:** Expo SDK 58, the current release, requires Node `^22.13`, `^24.3` or `^26`. The machine had Node 20.12 installed globally.
- **Decision:** Install the fnm version manager and pin Node 24 in `.node-version` at the repo root. fnm switches to it automatically on `cd`. The GitHub Actions `setup-node` step can read the same file in Phase 12.
- **Rejected:**
  - *Upgrade global Node:* would change Node for every other project on the machine.
  - *Pin an older Expo SDK that supports Node 20:* the Expo Go app on phones only runs the latest SDK, and we'd start on outdated tooling.
  - *Node 22:* supported, but reaches end-of-life in April 2027. Node 24 is supported until April 2028.

## D-004 — Postgres 17 via native Homebrew for local development

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Decision:** Run Postgres 17 natively via `brew services`. `infra/setup_local_db.sh` creates a `dewbetter` role plus `dewbetter` and `dewbetter_test` databases. CI in Phase 12 will pin the same major version.
- **Rejected:**
  - *Docker Compose:* the most reproducible option, but Docker Desktop's VM takes 1 to 2 GB of RAM. On a 16 GB machine that will also run Ollama and the iOS simulator, that memory matters more.
  - *The already-installed Postgres 14:* end-of-life in November 2026, and free hosts like Supabase and Neon default to newer versions.
- **Note:** the old Intel Postgres 14 also defaults to port 5432. Only one can run at a time. The setup script checks it is talking to version 17.

## D-005 — Synchronous SQLAlchemy 2.x with psycopg 3

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Decision:** Regular `def` endpoints and a synchronous SQLAlchemy `Session`. FastAPI runs sync endpoints in a thread pool, so they don't block each other. Driver is psycopg 3, the maintained successor to psycopg2.
- **Why:** The expensive work in this app is OCR and model inference. Both are CPU-bound, so async I/O doesn't make them faster. Async SQLAlchemy adds `AsyncSession`, `await` on every query, and errors when a relationship is lazy-loaded outside an await. That is more to get wrong and more to explain, for no measurable gain here.
- **Rejected:** async SQLAlchemy with asyncpg.
- **Revisit if:** Phase 7 profiling shows threads waiting on I/O, such as many concurrent Google Calendar calls, as the bottleneck.

## D-006 — venv + pip + pinned requirements files

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Decision:** `backend/requirements.txt` (runtime) and `requirements-dev.txt` (tests and lint), with exact version pins, installed into `backend/.venv`. `pyproject.toml` holds only tool configuration.
- **Why:** No extra tooling to install or explain. CI is a single `pip install -r`.
- **Rejected:** Poetry or uv. Both give a full lockfile including transitive dependencies, and uv is much faster. Neither is needed at this project's size.
- **Revisit if:** a transitive dependency upgrade breaks a build. A lockfile would then pay for itself.

## D-007 — Latency metrics: Prometheus histograms plus an in-process rolling window

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Requirement:** report p50 and p95 latency per scan pipeline stage (OCR, LLM cleanup, matching, total) through a metrics endpoint.
- **Decision:**
  - `time_stage("ocr")` wraps each stage. Each successful run is recorded twice: in a Prometheus histogram served at `GET /metrics`, and in a rolling window of the last 1000 samples per stage.
  - `GET /metrics/latency` computes exact p50/p95 from that window with the nearest-rank method.
  - Failed stage runs increment an error counter instead of recording a duration, since failures usually end early and would make a stage look faster than it is.
  - A middleware also times every HTTP request, labelled by route template, not raw URL.
- **Why not just Prometheus:** the Python client's `Summary` type does not compute quantiles. Histograms only become percentiles inside a Prometheus server via `histogram_quantile`, which is extra infrastructure to run.
- **Why keep the histogram anyway:** it is the standard format any Prometheus server can scrape later, and unlike the window it can be aggregated across processes.
- **Limitation:** the window is per-process and resets on restart. Benchmarks must run uvicorn with a single worker.
- **Rejected:** running a Prometheus server locally (extra infra for a single-machine benchmark); third-party percentile sketch libraries like t-digest (approximate, more to explain, unnecessary at 1000 samples).

## D-008 — React Navigation instead of Expo Router

- **Date / phase:** 2026-11-04 · Phase 1 · **Accepted**
- **Decision:** All screens and routes are declared explicitly in `mobile/App.tsx`, with typed route parameters in `src/navigation/types.ts`.
- **Why:** One file shows the whole navigation structure, which is easy to walk through in an interview.
- **Rejected:** Expo Router, Expo's default. It builds routes from the folder structure and is built on React Navigation underneath. It's a fine choice, but the routing is implied by file names instead of written down.
- **Revisit if:** deep linking grows beyond the Phase 9 OAuth redirect. Expo Router generates deep links automatically.

## D-009 — Agent orchestration: hand-rolled ReAct loop vs LangGraph

- **Date / phase:** 2026-11-04 · Phase 1 · **Open: decide at the start of Phase 10**
- **Recommendation:** a hand-rolled loop.

| | Hand-rolled loop | LangGraph |
|---|---|---|
| Code you own | About 150 lines: call model, parse tool call, run tool, append result, repeat | Graph nodes, edges, and a state schema with reducers |
| Reasoning trace | One list you append to and save. Trivial to inspect | Available via callbacks or LangSmith; more indirection |
| Human-in-the-loop pause | You write it: stop the loop, persist state, resume on answer | Built in, via `interrupt` and checkpointers |
| Interview explanation | Every line is yours | Must also explain the framework's concepts |
| Dependencies | Ollama's HTTP API only | langgraph, langchain-core, langchain-ollama |

- **Model size, same phase:** this machine has 16 GB of unified memory. Candidates are Qwen2.5-3B and Qwen2.5-7B at 4-bit quantization. Both should fit, but I'll measure speed and constraint-following on real scheduling prompts before choosing. Multi-step constraint planning is genuinely hard for small models, which is why the constraint checks themselves will be deterministic code the agent calls as tools.
