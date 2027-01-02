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

- **Date / phase:** 2026-11-04 · Phase 1 · **Decided in Phase 10: a hand-rolled loop (D-054)**
- **Recommendation:** a hand-rolled loop.

| | Hand-rolled loop | LangGraph |
|---|---|---|
| Code you own | About 150 lines: call model, parse tool call, run tool, append result, repeat | Graph nodes, edges, and a state schema with reducers |
| Reasoning trace | One list you append to and save. Trivial to inspect | Available via callbacks or LangSmith; more indirection |
| Human-in-the-loop pause | You write it: stop the loop, persist state, resume on answer | Built in, via `interrupt` and checkpointers |
| Interview explanation | Every line is yours | Must also explain the framework's concepts |
| Dependencies | Ollama's HTTP API only | langgraph, langchain-core, langchain-ollama |

- **Model size, same phase:** this machine has 16 GB of unified memory. Candidates are Qwen2.5-3B and Qwen2.5-7B at 4-bit quantization. Both should fit, but I'll measure speed and constraint-following on real scheduling prompts before choosing. Multi-step constraint planning is genuinely hard for small models, which is why the constraint checks themselves will be deterministic code the agent calls as tools.

---

## D-010 — UUID primary keys

- **Date / phase:** 2026-11-05 · Phase 2 · **Accepted**
- **Decision:** Every table uses a UUID primary key. Python generates it by default, and Postgres's `gen_random_uuid()` covers rows inserted with plain SQL.
- **Why:** The mobile app is meant to be local-first. With UUIDs it can create products and routines offline and sync them later without ID collisions. IDs in URLs also don't reveal row counts or invite guessing neighbouring records, although authorization checks are still what actually protects data.
- **Rejected:** auto-incrementing integers. Smaller and easier to read, but they need the server to hand out IDs.
- **Revisit if:** index size or insert speed matters. UUIDv7, which is time-ordered and keeps indexes compact, becomes easy once the project moves to Python 3.14.

## D-011 — Text columns with named CHECK constraints instead of Postgres ENUM types

- **Date / phase:** 2026-11-05 · Phase 2 · **Accepted**
- **Decision:** Fixed-choice columns such as `skin_type` and `frequency_kind` are plain text, limited by a named CHECK constraint generated from the Python enums in `app/models/choices.py`.
- **Why:** Changing the allowed values later is an ordinary migration that drops and re-adds a constraint. Native ENUM types are awkward to change: a new value can't be used in the same transaction that adds it, and removing a value means rebuilding the type. Named constraints also make test failures precise, because each test asserts which constraint fired.
- **Rejected:** native Postgres ENUM types; validation in the API only, which would let bad rows in through scripts or future code paths.

## D-012 — Schedule rules are the routine-to-product link

- **Date / phase:** 2026-11-05 · Phase 2 · **Accepted**
- **Context:** Users can have several routines (your answer before Phase 2). A product such as a cleanser may sit in more than one.
- **Decision:** `product_schedule_rules` is the link table itself: one row per product per routine, holding time of day and frequency. The same product can follow different rules in different routines.
- **Frequency model:** one of `daily`, `every_n_days`, `times_per_week` or `weekdays`, each with exactly the fields it needs. A CHECK constraint enforces the shape.
- **Multiple routines:** every routine has `is_active`. The Phase 10 agent schedules all active routines together and checks conflicts across them, so separate morning and evening routines work. Deactivating a routine, such as a summer one, leaves it out.
- **Rejected:** a separate routine-products table plus a rules table, which needs two rows to express one fact; rules per product regardless of routine, which can't express "twice a week in summer, every other day in winter".

## D-013 — Never-together: ingredient rules are the source of truth, product marks are stored

- **Date / phase:** 2026-11-05 · Phase 2 · **Accepted**
- **Context:** Your answer before Phase 2: check never-together rules between ingredients, mark products that contain clashing ingredients, and support both levels.
- **Decision:**
  - `ingredient_interactions` holds rules between two curated ingredients. Each has a kind (`avoid_same_day`, `avoid_same_session` or `use_with_caution`), a plain-language reason, and a required citation.
  - `product_conflicts` stores marks between two of a user's products. Derived marks have `source = ingredient_rule` and name the interaction that caused them, one row per rule. Users can also declare a pair themselves with `source = user`.
- **Why store the marks rather than compute them on every read:** the scheduler and the UI read them often, the user wanted products visibly marked, and user-declared marks have to be stored anyway.
- **The cost:** derived marks can go stale. Whenever a product's ingredient list changes, Phase 5 must recompute that product's derived marks. Deleting an interaction removes its derived marks automatically through the foreign key.
- **Rejected:** product-level rules only, which means writing the same retinol and AHA rule for every product pair; ingredient-level only, which loses user-declared pairs.

## D-014 — Composite foreign keys keep cross-table links within one user

- **Date / phase:** 2026-11-05 · Phase 2 · **Accepted**
- **Decision:** Every link between two user-owned rows carries `user_id` and points at its target through a composite key, for example `(product_id, user_id)` to `products(id, user_id)`. The database itself refuses a rule that puts another user's product into your routine. Six links work this way: schedule rule to routine and to product, conflict to each of its two products, scan to product, and calendar entry to schedule rule.
- **Why:** The API will check ownership too. This is a second layer, because a missed check in one endpoint would otherwise silently link two users' data.
- **Nullable links:** a scan's product and a calendar entry's rule become NULL when the target is deleted. Plain `SET NULL` on a composite key would also null `user_id`, which must never be NULL. These two keys use `SET NULL (product_id)` and `SET NULL (schedule_rule_id)`, a Postgres 15 form that clears only the named column. I first assumed SQLAlchemy couldn't express that and planned to leave these two checks to the API; testing showed SQLAlchemy 2.1 handles it, so the database enforces them too.
- **ORM note:** the schedule rule's two composite keys share `user_id`. Only the routine relationship writes it, using the pattern from the SQLAlchemy docs section "Overlapping Foreign Keys".

## D-015 — Scans store text, never photos

- **Date / phase:** 2026-11-05 · Phase 2 · **Accepted**
- **Context:** Your answer before Phase 2: keep the extracted label text, or let users type ingredients in.
- **Decision:** A `scans` row holds `raw_text`, either Tesseract's output or what the user typed, with `input_method` recording which. The cleaned ingredient list from Phase 7 goes in `cleaned_ingredients`. The photo is discarded after OCR.
- **Why:** No user images to store, secure or delete, which makes Phase 11 simpler.
- **Consequence:** the Phase 6 evaluation set of real label photos must be collected separately, with photos you take yourself, not from user scans.

## D-016 — Schema tests run the real migration on a real Postgres test database

- **Date / phase:** 2026-11-05 · Phase 2 · **Accepted**
- **Decision:** At the start of each test run, `dewbetter_test` is wiped and rebuilt by running the Alembic migration. Each test runs in a transaction that is rolled back. Tests assert the exact constraint name that rejected bad data. A guard refuses to run unless the database name ends in `_test`.
- **Why:** The constraints are Postgres features: arrays, NULLS NOT DISTINCT, and CHECK constraints with SQL's NULL rules. SQLite would not behave the same. Running the migration rather than `create_all()` also tests the migration itself, and a further test checks that the models and migration match.
- **Evidence it was worth it:** the first run caught a real hole. A frequency CHECK passed when a required field was NULL, because SQL treats a comparison with NULL as unknown and Postgres lets unknown pass. Fixed with explicit `IS NOT NULL` checks, and covered by tests.
- **Rejected:** SQLite in-memory tests, which are faster but can't run these constraints; mocking the database, which tests nothing about the schema.

---

## D-017 — Short-lived JWT access tokens plus single-use refresh tokens

- **Date / phase:** 2026-11-05 · Phase 3 · **Accepted**
- **Decision:**
  - **Access token:** a JWT signed with HS256, valid for 15 minutes. It carries the user ID, a type, and issue and expiry times. Decoding pins the algorithm, which blocks "alg: none" and algorithm-swap forgeries. Every request still loads the user, so a deleted account's token stops working at once.
  - **Refresh token:** 256 random bits, valid for 30 days. The server stores only its SHA-256 hash. Each one works once: refreshing revokes it and issues a new pair. The token row is locked during refresh, so two simultaneous refreshes can't both succeed.
  - **Reuse detection:** if a revoked refresh token is presented again, it was probably stolen, so every session for that user is revoked.
  - **Logout** revokes the refresh token and needs no access token, so an app whose access token expired can still log out.
- **Known trade-off:** after logout, the current access token keeps working until it expires, at most 15 minutes. That is the price of not checking a token list on every request. A test documents it, and the app should discard the token on logout.
- **Why SHA-256 and not argon2 for refresh tokens:** slow hashing protects guessable secrets like passwords. A 256-bit random token can't be guessed, so a fast hash loses nothing.
- **Rejected:**
  - *One long-lived JWT:* simplest, but impossible to revoke when a phone is lost.
  - *JWT refresh tokens:* revocation still needs a database lookup, so signing them adds nothing.
  - *Cookie sessions:* awkward for a native mobile app, and the brief asks for JWT.
- **Revisit in Phase 11:** used and expired token rows accumulate and need periodic cleanup, and login and refresh need rate limiting.

## D-018 — Passwords: argon2id, length-only rule, no account probing through login

- **Date / phase:** 2026-11-05 · Phase 3 · **Accepted**
- **Decision:**
  - Hash with argon2id through `argon2-cffi`, using its defaults: 3 passes over 64 MiB with 4 lanes, the low-memory profile from RFC 9106. Each hash records its own parameters, and a successful login rehashes anything made with weaker settings.
  - Passwords must be 12 to 128 characters. No composition rules such as "one digit, one symbol", following NIST's guidance that length matters and composition rules mostly produce predictable passwords. The upper bound caps hashing work per request.
  - Unknown email and wrong password return the same 401 and take about the same time, because a dummy hash is verified when the email doesn't exist.
- **Accepted leak:** registration returns 409 for an email that's already taken, which reveals that the account exists. Most sign-up flows accept this. Rate limiting in Phase 11 limits bulk probing.
- **Rejected:**
  - *bcrypt:* can only use the first 72 bytes of a password. Older versions silently truncate and newer ones reject longer input, so it would force a lower length limit or pre-hashing.
  - *passlib:* no longer maintained.
  - *pwdlib:* a thin wrapper over the same argon2 library, one more layer to explain.

## D-019 — Ownership: every query is scoped to the user, and other users' data returns 404

- **Date / phase:** 2026-11-05 · Phase 3 · **Accepted**
- **Decision:** Every lookup filters by the current user's ID, so another user's product, routine or profile is simply "not found". The API answers 404 rather than 403, so a guessed ID doesn't reveal that the resource exists. The composite foreign keys from D-014 are the second layer if a query ever forgets the filter.
- **Rejected:** 403 for other users' resources, which confirms the ID is real.

## D-020 — API shape

- **Date / phase:** 2026-11-05 · Phase 3 · **Accepted**
- **Resources:** plural collections, `/products` and `/routines`, plus a singular `/profile` because each user has exactly one. `PUT /profile` replaces the whole profile and returns 201 the first time, 200 after.
- **Products added beyond the brief:** Phase 3 named `/profile` and `/routine`, but a routine is a list of products, so routines are unusable without a way to create products. Products currently take a typed ingredient list; Phase 4 adds filling it from a scan.
- **Schedule rules** live at `PUT /routines/{routine_id}/products/{product_id}`. A product appears at most once per routine, so the pair identifies the rule. PUT adds it with 201 or replaces it with 200, and DELETE removes it.
- **Frequency** is a tagged union. `kind` picks the variant, and each variant accepts exactly its own fields, mirroring the database constraint. For example `{"kind": "every_n_days", "every_n_days": 2}`.
- **Strict input:** request bodies reject unknown fields, so a typo becomes a 422 rather than being silently ignored.
- **Login** takes a JSON body, and protected endpoints read a standard `Authorization: Bearer` header. In the interactive docs at `/docs`, paste an access token into "Authorize".
- **Rejected:** OAuth2's form-encoded password flow, which only exists to make the docs page's login button work and is unnatural for a mobile client.

## D-021 — API tests share the rolled-back test session

- **Date / phase:** 2026-11-05 · Phase 3 · **Accepted**
- **Decision:** API tests replace the app's database dependency with the test's own session from D-016. Everything an endpoint commits is rolled back when the test ends, and tests can set up or inspect rows directly, for example by expiring a refresh token.
- **Trade-off:** in production every request gets a fresh session, but in tests requests share one. A bug that only appears with stale objects across requests could hide. Each commit expires loaded objects, which narrows the gap, and the live smoke test against a running server covers the real per-request path.

---

## D-022 — Run Tesseract's command-line tool directly, image on stdin

- **Date / phase:** 2026-11-05 · Phase 4 · **Accepted**
- **Decision:** Tesseract 5.5, installed natively through Homebrew (D-002), runs once per scan as a subprocess. The prepared PNG goes in on stdin and the text comes back on stdout, with no temporary files. The command is an argument list, never a shell string, and is stopped after 30 seconds.
- **Settings:** English, page segmentation mode 3 (fully automatic layout, Tesseract's default), and a stated 300 DPI. Phone photos carry no meaningful DPI, and without one Tesseract guesses 70 and warns. The segmentation mode is a setting so Phase 7 can tune it against real photos.
- **Known cost:** every call starts a new process and loads the language model. A prototype on a clean synthetic label took about 36 ms just to start, of about 63 ms in total. Those were five runs on an easy image, not a benchmark, and the real breakdown is Phase 7's job.
- **Rejected:**
  - *pytesseract:* a wrapper around the same command-line tool that writes temporary files. It adds a dependency without changing how Tesseract runs.
  - *tesserocr:* binds Tesseract's library directly and keeps the model loaded between calls, which removes the startup cost. It often has to be compiled against the installed Tesseract, which is more setup to explain. It's the first thing to try if Phase 7 shows startup dominating OCR time.
- **Not handled yet:** many simultaneous scans each start a Tesseract process, and Tesseract can use several CPU threads per process. Limiting how many run at once belongs with the Phase 7 load measurements and the Phase 11 rate limiting.

## D-023 — Validate and prepare uploads before OCR

- **Date / phase:** 2026-11-05 · Phase 4 · **Accepted**
- **Decision:** `app/ocr/image.py` treats every upload as untrusted:
  - **Format:** only the JPEG, PNG and WebP decoders are enabled, whatever the client's Content-Type header claims. Pillow can read dozens of formats, and every extra decoder is attack surface.
  - **Size:** at most 10 MB, and at most 50 megapixels, checked from the header before any pixels are decoded. A tiny file claiming hundreds of megapixels, a "decompression bomb", is rejected cheaply. A test sends a 57-byte PNG claiming 200 megapixels.
  - **Orientation:** the EXIF orientation tag is applied, because phones often store a sideways photo plus a tag, and Tesseract ignores the tag.
  - **Transparency** is flattened onto white, so a transparent background doesn't become black around black text.
  - **Grayscale**, and photos longer than 4000 pixels on a side are shrunk, keeping their shape.
- **HEIC isn't supported.** iPhones save HEIC by default, and Pillow can't read it without an extra plugin. The Phase 8 app will send JPEG, which Expo's camera produces.
- **Limitation:** the web framework receives the whole upload before the endpoint can check its size, buffering large files to disk. A hard limit on request size belongs at the server or proxy level, in Phase 11.
- **Rejected:** trusting the Content-Type header; storing the original photo (D-015).

## D-024 — Scan API shape and honest stage timing

- **Date / phase:** 2026-11-05 · Phase 4 · **Accepted**
- **Endpoints:** `POST /scans` takes a photo as multipart form data. `POST /scans/text` takes typed or pasted ingredients, following your Phase 2 answer that users can type when they can't photograph. `GET /scans` and `GET /scans/{id}` read them back. The brief said `/scan`; the plural matches the other collections (D-020).
- **No text, no scan:** if OCR finds no text, the API returns 422 with advice to take a closer, sharper photo, and saves nothing.
- **Errors:** 413 too large, 415 not a supported image, 503 OCR engine missing, 504 OCR timed out. An OCR crash is deliberately left as a 500 with a full traceback, because it means a bug or a broken install.
- **Honest timing:** the pipeline now times a new `preprocess` stage, covering image decoding and resizing, separately from `ocr`, so Phase 7 can see which one costs more. Stages that aren't built yet, LLM cleanup and matching, are no longer run as timed placeholders. They report a count of 0 instead of near-zero times that would make them look fast.

## D-025 — Ingredient database: a committed snapshot of the EU CosIng inventory

- **Date / phase:** 2026-11-05 · Phase 5 · **Accepted**
- **Context:** you had no data source in mind and asked me to find the best fitting one. The rule was: real, free, licensed for reuse, nothing fabricated.
- **Decision:** the European Commission's CosIng database. Its Inventory of Ingredients has 30,396 active entries, each with an INCI name, functions, CAS number and description, plus INCI USA and INN names on some. Its Annex III lists the fragrance allergens EU labels must name. It is reused under CC BY 4.0, per the Commission's reuse decision 2011/833/EU and its legal notice. Attribution and the list of changes are in `backend/data/cosing/README.md`.
- **How it's fetched:** the CosIng website has no bulk export for the inventory. Its pages read from the Commission's public search API, using a key published in the site's own config file. `scripts/fetch_cosing.py` sends the same requests at one per second. The API returns at most 10,000 results per query, so the script pages by substance ID ("keyset pagination") and checks the row count against the API's total. A network failure stopped the first run at 14,600 rows, so the script now saves each page and resumes. Annex III comes from its official CSV export.
- **Snapshot, not live:** two gzip files (1.6 MB) are committed and loaded by `scripts/load_ingredients.py`. Results are reproducible, tests use real rows, and the app never depends on the Commission's servers at run time.
- **Schema:** `ingredients` gains `source` (`cosing` or `curated`), `cosing_id`, `aliases`, `functions`, `tags`, `cas_no`, `description` and `citation`. CHECK constraints require a CosIng ID on CosIng rows and a citation on curated rows. `common_name` is dropped: it was never used, and CosIng's glossary name always equals the INCI name. `inci_name` becomes `Text`, because 60 CosIng names exceed 255 characters, the longest 2,046.
- **Data quirks handled:** 12 INCI names appear twice in CosIng and are merged into one row each. Prescription retinoids aren't cosmetic ingredients, so adapalene and trifarotene are added as curated rows with PubChem and AAD citations. Tretinoin is an alias of CosIng's RETINOIC ACID: same CAS number, 302-79-4.
- **Rejected:**
  - A Zenodo fragrance and cosmetics dataset (NORMAN S13, CC BY 4.0): built from 2000 and 2006 data, so out of date.
  - Open Beauty Facts (ODbL): crowd-sourced product records rather than an ingredient reference. Set aside for later phases, e.g. barcode lookup.
  - Paid INCI dictionaries: ruled out by the free-only rule.
  - Writing an ingredient list myself: that would be fabricating a data source.
- **Revisit if:** CosIng publishes a bulk export, changes its API, or changes its licence. Refreshing is two commands, in the data README.

## D-026 — Rules live in a reviewed, cited TOML file, and say only what their sources say

- **Date / phase:** 2026-11-05 · Phase 5 · **Accepted**
- **Decision:** `backend/app/ingredients/rules.toml` holds sources, ingredient groups, never-together rules and personalized flags. Every entry names its sources, and each source carries a URL, the date checked and verbatim quotes. `rules.py` rejects unknown keys, unknown groups or sources, and invalid kinds or profile values at load time, so a typo can't silently drop a rule. The loader expands each group rule into one `ingredient_interactions` row per ingredient pair: 31 pairs today.
- **The rules:**
  - Retinoids with exfoliating acids, and benzoyl peroxide with exfoliating acids: separate days. AAD: "Exfoliating while using these products may worsen dry skin or even cause acne breakouts." The AAD gives no schedule, so "separate days" is my conservative reading. The rule's `interpretation` field says so, and the user sees it in the reason text.
  - Tretinoin with benzoyl peroxide: separate sessions, so morning and evening on one day is fine. Martin et al. 1998 found benzoyl peroxide degraded tretinoin in light, while adapalene stayed stable. So adapalene with benzoyl peroxide gets no rule, and nor does retinol, which the study didn't test.
- **Strict group membership:**
  - Retinoids are only those the AAD names: retinol, tretinoin, adapalene, tazarotene and trifarotene. Retinal and retinyl esters are left out until a source covers them.
  - Exfoliating acids are only the AHAs the FDA names, plus salicylic acid. Citric acid is on the FDA's list but excluded: on labels it is almost always a pH adjuster (CosIng: buffering, chelating), and including it would put sun warnings on most products. Acid salts are excluded too.
- **Not a rule:** vitamin C with niacinamide. The incompatibility is a myth, and no source supports it.
- **Fragrance is detected by name, never by CosIng function.** CosIng gives the PERFUMING or FRAGRANCE function to thousands of ingredients, including glycerin and tocopherol. The fragrance group is PARFUM, plus the 81 Annex III entries that labels must name. Those resolve to 133 ingredients: 77 entries by name, 4 by CAS number.
- **Rejected:**
  - Rules written in Python: citations would end up far from the rules they support.
  - Rules drafted by an LLM: fabrication risk, and impossible to audit.
  - Function-based detection, for the reason above.
- **Revisit if:** a source covers retinal or retinyl esters, or another pairing. Adding one is an edit to the TOML plus a rerun of the loader.

## D-027 — Matching: exact, alias, then n-gram retrieval with an edit-distance decision

- **Date / phase:** 2026-11-06 · Phase 5 · **Accepted**
- **Decision:** both sides are normalized the same way:
  - NFKC, upper case, collapsed spaces, no spaces around "/" and "-"
  - percentages and organic or natural-origin markers stripped
  - stray quote marks stripped from the edges

  Each label entry is then tried as a whole, and only then each of its "/" or bracketed parts. Each try goes exact INCI name, then alias, then fuzzy. Fuzzy has two stages:
  1. **Retrieve:** the 10 most similar names by character 2- and 3-gram vectors (cosine similarity, no IDF).
  2. **Decide:** score those 10 by edit similarity, where a substitution between OCR lookalikes (0/O, 1/I/L, 5/S, 8/B, 2/Z) costs half an edit. Accept the best at 0.75 or above.

  Entries shorter than 4 characters, or containing the word FREE, are never fuzzy-matched. Every match records its method and score, so the app can ask the user to confirm fuzzy ones.
- **Why, measured** (docs/matching-evaluation.md):
  - At 0.75, real Tesseract misreads are 96.5% right and 0% wrong, random CosIng names with simulated errors 97.0% right and 1.4% wrong, and no packaging-text negative matches.
  - Matching a 30-entry label takes 8 to 67 ms.
  - The remaining wrong matches are genuinely ambiguous, e.g. "RNETHYLPARABEN" is as close to ETHYLPARABEN as to METHYLPARABEN.
- **About "embedding-based":** the brief asked for embedding-based matching. Character n-gram vectors are embeddings, sparse ones built from spelling. A neural sentence embedding (all-MiniLM-L6-v2) was measured in the same retrieval slot and lost on every set: 44.5% against 90.6% right-first on noisy common names. It also takes 34 s against 0.4 s to build and needs 1.3 GB of dependencies.
- **Rejected:**
  - Vector similarity alone: to reject "FRAGRANCE FREE" it needed a threshold that lost most misreads.
  - Neural embeddings, for the reasons above.
  - A fuzzy-matching library such as rapidfuzz: edit distance is 20 readable lines, and fast enough on 10 candidates.
  - Postgres `pg_trgm`: it would put the retrieval in SQL, split the logic across two systems, and make it harder to evaluate offline.
- **Caching:** the index takes 0.4 s to build, so it is built once per process. It is rebuilt when the table's row count, latest `updated_at` or the threshold changes, so reloading the data needs no restart.
- **Revisit if:** Phase 7's real-photo evaluation shows different error patterns; the threshold is a setting.

## D-028 — A rule-based splitter until the Phase 7 cleanup model

- **Date / phase:** 2026-11-06 · Phase 5 · **Accepted**
- **Decision:** `app/ingredients/splitter.py` turns OCR or typed text into entries. It keeps text after the first "Ingredients:" heading, turns later headings into separators, and joins lines, gluing a line-end hyphen back on ("PEG-\n100"). It splits on commas, semicolons and bullets, except inside brackets or between digits ("1,2-Hexanediol"), and unwraps "[+/- …]" may-contain lists.
- **Known gaps:** stray lines such as "Made in France" become entries, and the matcher leaves them unmatched. Multi-column layouts, other languages and run-on lists with missing commas are Phase 7's job.
- **Rejected:** splitting on periods. "ALCOHOL DENAT." and "HC BLUE NO. 10" contain them.

## D-029 — Personalized flags are a pure function; derived conflicts are recomputed by diff

- **Date / phase:** 2026-11-06 · Phase 5 · **Accepted**
- **Flags:** `personalized_flags(entries, profile, avoided, rules)` touches no database or clock, so it is unit-tested directly.
  - **Avoided ingredients** are always a warning. They match by database ingredient, so avoiding "Fragrance" flags a label that says "Parfum", or by name when either side is unrecognized.
  - **Rule flags** fire when a group member is present and the profile is in the flag's audience: everyone, sensitive skin, a skin type or a concern. Today there are four: sun advice for AHAs and BHAs, shown to everyone; "a mild exfoliant may suit you" for sensitive, dry or acne-prone skin; and two for sensitive skin, covering retinoids or benzoyl peroxide, and fragrance or EU-listed allergens.
  - **Unused profile fields:** concerns other than acne, and skin types other than dry, drive no flag yet, because no gathered source ties an ingredient to them. They will get flags when a cited source does.
- **Derived conflicts:** `recompute_derived_conflicts(user)` works out which mark each pair of products should have under each rule, then inserts and deletes only the difference. Unchanged marks keep their IDs, and user-declared marks are never touched. It runs whenever a product's ingredient list is saved, and for every user after a data reload. Deleting a product removes its marks by cascade.
- **One product with both ingredients** of a rule, such as a retinol peel with glycolic acid, is not marked against itself: the pair table can't hold a self-pair, and a combined formula isn't two products to schedule apart. The analysis reports it as a finding within the product instead.
- **Rejected:** computing marks on every read, since D-013 chose to store them; and deleting and reinserting all of a user's marks on every save, which churns IDs.

## D-030 — API: analysis is computed on read; conflicts get their own endpoints

- **Date / phase:** 2026-11-06 · Phase 5 · **Accepted**
- **Scans:** `POST /scans`, `POST /scans/text` and `GET /scans/{id}` return the scan with an `analysis`: each entry's match, flags, and never-together findings within the list and against the user's saved products. It is recomputed on every read rather than stored, so editing the profile or products changes it, and only the text is kept (D-015). `GET /scans` lists scans without analysis, to stay cheap.
- **Products:** each saved ingredient now carries `match: {ingredient_id, inci_name, method, score}` or null. This replaces the bare `ingredient_id`, a breaking change accepted because nothing consumes the API yet. `GET /products/{id}/analysis` gives a saved product's flags and findings. Avoided ingredients in the profile carry the same `match`.
- **Conflicts:** `GET /conflicts` (optionally `?product_id=`), `POST /conflicts` to declare a pair, and `DELETE /conflicts/{id}`. Deleting a derived mark returns 409: it would come straight back, so the fix is to change an ingredient list. A user-declared mark is read as `avoid_same_day`, the stricter kind, because the scheduler needs a kind for every mark.
- **Timing:** scans now time a `matching` stage, covering splitting, matching, flags and findings. "total" still covers photo scans only, since typed lists would drag its percentiles down. Product saves and re-reads aren't timed, because they aren't scans.
- **Revisit if:** users want "never in the same session" as a separate choice for their own pairs. That needs a `kind` column on `product_conflicts`.

## D-031 — The cleanup model reads and cleans the list; it never decides what an ingredient is

- **Date / phase:** 2026-11-21 · Phase 6 · **Accepted**
- **Decision:** the model gets the OCR text and a fixed system prompt, and answers with JSON only: `{"ingredients": [...]}`. Entries are written as on the label, in label order, with obvious OCR errors fixed and non-ingredient text dropped. It does not translate entries into CosIng names. That stays with the deterministic matcher, so a model mistake shows up as an unmatched or wrong entry the user can see, never as a silent wrong ingredient.
- **One contract for training and serving:** the prompt, the target format and a forgiving parser live in `backend/app/ingredients/cleanup_format.py`. It uses only the standard library. The parser accepts chatter or code fences around the JSON, but requires an object whose `ingredients` is a list of strings. `ml/` imports it to build the training data, and Phase 7 will use it unchanged to serve the model.
- **Rejected:**
  - Asking the model for CosIng names: it would hallucinate plausible INCI names, and matching would become LLM-judged, which the brief rules out.
  - Free-text output split afterwards: it reintroduces the splitting problem.
  - A format with positions or confidences: more for a 0.5B model to get wrong, with no consumer yet.

## D-032 — Training data: real Open Beauty Facts lists, rendered and read by real Tesseract

- **Date / phase:** 2026-11-21 · Phase 6 · **Accepted**
- **Clean targets:**
  - **Source.** Open Beauty Facts (ODbL; attribution and share-alike notes in `ml/data/README.md`) has ingredient text for 24,063 of its 80,897 products.
  - **Why it can't be used as is.** Many lists were themselves typed in or OCR'd and carry mistakes ("hydrolyzed wheat prote alepa"), and training on them would teach those mistakes.
  - **Filter.** A list is kept only if the API's splitter gives 3 to 60 entries and every entry matches a CosIng name exactly or by alias. That leaves 6,602 distinct lists.
- **Noisy inputs:**
  - **Composition.** Each list is composed into a label with an optional heading, generic packaging lines and a varied separator.
  - **Rendering.** It's drawn in one of nine fonts and degraded: blur, downscaling, JPEG compression, tilt and speckles.
  - **OCR.** It's read back by Tesseract through the API's own preprocessing.
  - **Mix.** Because clean renders read almost perfectly, 37% of examples also get OCR-style typos after OCR, and 18% are typos only, with no image. A further 5% have no ingredient list and must produce `[]`.
- **No answer may contain what its input lost:** an example is dropped if any target ingredient is unreadable in its input (under half of its 3-letter sequences present). Otherwise the model would be trained to invent ingredients. About 12% of lists failed all three attempts, mostly renders too degraded to read, and dropped lists are no longer than kept ones (median 19 against 18 entries).
- **Splits:**
  - **By list.** Splitting is by list, so no list appears in two splits.
  - **Photo set held back.** 60 products with an ingredient photo are excluded from all three splits; they become the real-photo set (D-034).
  - **Sizes.** 4,643 train, 183 validation and 275 test examples.
  - **Determinism.** Seeding is per example, so reruns are identical.
- **Rejected:**
  - Lists assembled from random CosIng names: unrealistic composition and order.
  - Raw Open Beauty Facts text as targets: too noisy.
  - Character-level noise only: it misses Tesseract's real mistakes, such as merged lines, dropped punctuation and "!" for "l".
  - Generating data with a large LLM: paid, and its "OCR errors" would be its own idea of them.
- **Limits:** the renders are flat, single-column and in Latin fonts. Real labels are curved, glossy, multi-column and multilingual, which is why evaluation uses real photos.

## D-033 — QLoRA on Qwen2.5-0.5B-Instruct, trained on a free Colab T4

- **Date / phase:** 2026-11-21 · Phase 6 · **Accepted** (settings to revisit after the first run)
- **Model:** Qwen2.5-0.5B-Instruct (0.49B parameters, Apache 2.0, the size the brief names). It is small enough to serve on the M5 with little latency, which Phase 7 measures.
- **Method:**
  - **Weights.** The base weights are loaded in 4-bit NF4 with double quantization (bitsandbytes) and frozen.
  - **Adapters.** LoRA adapters go on every linear layer, with r = 16, alpha = 32 and dropout 0.05: 8.8M trainable parameters, or 1.75% of the model.
  - **Loss.** TRL's `SFTTrainer` computes it on the answer only, because the data is in prompt/completion form.
- **Settings:**
  - learning rate 2e-4, cosine schedule, short warm-up
  - 2 epochs, effective batch 16
  - sequences cut at 1,024 tokens
  - float16 on a T4, which has no bfloat16
  - the checkpoint with the lowest validation loss is kept
  - the adapter alone is a few tens of MB
- **Where it runs:** bitsandbytes 4-bit needs an NVIDIA GPU, so training runs on free Colab (T4) or Kaggle. `notebooks/train_on_colab.ipynb` takes a 1.7 MB bundle and returns the adapter. On the Mac, `--smoke-test` runs 3 CPU steps with plain LoRA to prove the script works end to end; it does, and it reports the 8.8M trainable parameters.
- **Honest note:** a 0.5B model in 16-bit (about 1 GB) would also fit a T4 for plain LoRA. 4-bit QLoRA is used because the brief asks for it, and it leaves memory headroom. `--no-4bit` allows a comparison.
- **Versions:** the code follows the current APIs of trl 1.18, transformers 5.23 and peft 0.22, checked against their documentation and the installed packages: `max_length`, `completion_only_loss`, `dtype=`, `activation_checkpointing`, and `warmup_steps`, since `warmup_ratio` no longer exists.
- **Update 2026-11-24, first GPU run (Kaggle T4):** it crashed at step 0. `torch.cuda.is_bf16_supported()` returns True on a T4, which counts emulation, so training chose bfloat16. TRL's loss kernel then hit a bfloat16 operation PyTorch allows only on compute capability 8.0+. The fix: choose bfloat16 only when the capability is 8.0 or higher, and otherwise use float16. On those older GPUs, also switch TRL's kernel to its plain float32 branch (a private flag of the pinned trl 1.18), because its mixed-precision path couldn't be tested on a T4 from here. That branch gives the same result and was checked numerically.
- **Update 2026-11-24, second T4 run:** it crashed at the first optimizer step. For 4-bit models, trl 1.18 converts the LoRA weights to bfloat16, per the QLoRA paper, assuming a bfloat16-capable GPU. Float16 training on a T4 then fails, because its gradient scaler can't unscale bfloat16 gradients. The fix: on such GPUs, put the ~9M trainable adapter weights back in float32, the standard setup for float16 training.
- **Rejected:**
  - Full fine-tuning: needs more memory, and its gain is unproven for a format task.
  - A bigger model: slower to serve, and the brief fixes 0.5B for cleanup.
  - A paid GPU or API: against the free-only rule.

## D-034 — Evaluation: three systems, a real-photo set checked by hand, and an OCR ceiling

- **Date / phase:** 2026-11-22 · Phase 6 · **Accepted**
- **Systems:**
  - the rule-based splitter the API uses today, which is the baseline to beat
  - the untuned base model with the same prompt
  - the fine-tuned model
- **Datasets:**
  - **Synthetic test:** 275 held-out lists, noised like the training data.
  - **Real photos:** 60 full-size Open Beauty Facts ingredient photos (CC BY-SA, kept out of git), set aside before splitting and run through the API's OCR. Their Open Beauty Facts lists are only drafts, so each must be checked by a person against the photo and marked `checked`. Scores on unchecked drafts are labelled provisional. You can add your own photos with `real_photos.py add`.
- **Metrics:**
  - **Ingredient F1:** the CosIng ingredients the matcher finds in the prediction against the correct list. This is what changes the flags.
  - **Entry F1:** spelled as on the label.
  - **Exact list:** the whole list right, in order.
  - **Valid JSON rate.**
  - **OCR ceiling:** the share of correct entries still readable in Tesseract's text, which no cleanup can beat.
- **Measured so far:**
  - **Splitter:** ingredient F1 0.839 on the synthetic test, 0.635 on the provisional real set.
  - **Untuned model:** 0.803 and 0.601, with 95% valid JSON. Of its wrong entries, 269 of 321 were names split into fragments and 52 weren't in the input at all.
  - **OCR ceiling:** 0.767 on the real photos, so a quarter of real ingredients are lost before any cleanup.
- **Rejected:** scoring only exact lists, which is too harsh to separate systems; scoring entries only, which misses that a spelling slip can still find the right ingredient; and treating drafts as ground truth.
- **Update 2026-11-23, real photos checked by hand:** 46 of 60 drafts were right, 13 were fixed and 1 photo had no readable list. Against the checked answers, the splitter scores ingredient F1 0.646 and the untuned model 0.612, with an OCR ceiling of 0.782. These replace the provisional figures above.

## D-035 — Phase 6 result: the fine-tuned model beats the rule-based splitter on real photos

- **Date / phase:** 2026-11-24 · Phase 6 · **Accepted**
- **Training run:** Kaggle T4 (Colab had no free GPU), 4-bit NF4 QLoRA in float16, 582 steps in 36.2 minutes. Validation loss fell every time it was measured, from 0.078 to 0.034 (final training loss 0.028); the kept checkpoint is step 576. Getting there took two fixes for pre-Ampere GPUs (D-033 updates).
- **Results on 60 real photos, answers checked by hand:**
  - **Ingredient F1:** 0.752, against 0.646 for the splitter and 0.612 for the untuned model.
  - **Recall:** 0.631, against 0.488 for the splitter, with an OCR ceiling of 0.782.
  - **Precision:** 0.932, against the splitter's 0.959.
  - **Synthetic test:** ingredient F1 0.964, and every "no list" input answered with an empty list.
- **Remaining failures:**
  - **Repetition loops:** 4 of 60 replies loop until they run out of tokens, so they aren't valid JSON.
  - **Inventions:** 13 entries name an ingredient not readable in the OCR text.
  - **Product names:** one photo with no list got its product name instead of an empty list.
- **Safeguards for Phase 7 to adopt:**
  - **Fallback:** use the rule-based splitter when a reply isn't valid JSON.
  - **Visibility filter:** drop entries not readable in the OCR text.

  Scored on the saved predictions, together they raise real-photo F1 to 0.760, raise precision to 0.945, and guarantee a list for every photo. They are cheap and deterministic. Phase 7 should also try decoding settings against the loops (a repetition penalty, or a token limit tied to the input length), measured on this same set.
- **Honest limits:**
  - **Sample size:** 60 photos, so small differences are noise. The 0.106 F1 gap to the splitter is not: a paired bootstrap (10,000 resamples) puts it between 0.060 and 0.160, and the model was ahead in every resample.
  - **Source:** the photos come from one crowd-sourced database.
  - **OCR:** it still loses about a fifth of real ingredients before any cleanup.
- **Not decided here:** how the model is served on the M5 (transformers, llama.cpp or Ollama), and whether its latency is acceptable. Phase 7 measures that, and only then do latency claims go in the README.


## D-036 — Serve the cleanup model with Ollama, from an 8-bit GGUF export

- **Date / phase:** 2026-11-25 · Phase 7 · **Accepted**
- **Decision:** `ml/export_model.py` folds the LoRA adapter into Qwen2.5-0.5B-Instruct and converts the result to one GGUF file with llama.cpp's converter. llama.cpp is MIT-licensed, pinned to release v1.0.0, and kept out of git under `ml/vendor/`. The script then registers the file with Ollama as `dewbetter-cleanup:q8_0`. Its Modelfile spells out Qwen's chat format, so the prompt Ollama builds is the one the model was trained on. The API calls Ollama's `/api/chat` over localhost.
- **Why Ollama:**
  - The brief already uses it for the Phase 10 agent, so one model server covers both.
  - It runs as a separate local program, so torch and the model never enter the API's environment (D-001). The API only needs an HTTP client.
  - It keeps the model loaded between requests.
  - It reports load and inference times itself, which gives the bottleneck split the brief asks for.
- **Why 8-bit:** measured on the 60 hand-checked photos, 8-bit and 16-bit both scored ingredient F1 0.758. 8-bit is half the size (531 against 994 MB) and about 1.7 times faster. Phase 6's model scored 0.760, so the export lost nothing measurable (`ml/results/README.md`).
- **Checked, not assumed:**
  - The served model was re-evaluated through the API's own code.
  - A test checks the template against what transformers' `apply_chat_template` produced in training.
  - Two live tests run against the real Ollama whenever it's available.
- **Rejected:**
  - **Loading the model in the API with transformers:** that puts about 1.4 GB of torch in the API, and each worker process would load its own copy.
  - **llama-cpp-python in the API:** it puts native inference code in the API process, and gives no shared server for Phase 10.
  - **MLX:** fast on Apple Silicon, but a separate stack from the Ollama that Phase 10 needs anyway.
  - **Importing the safetensors into Ollama directly:** documented, but the docs don't say which architectures it supports, while GGUF import is documented plainly.
- **Converter quirks:** it imports `sentencepiece` even though Qwen doesn't use it, and its pinned requirements (torch 2.11, transformers 4.57) are older than ours. It ran fine with ours, and the accuracy check is the proof.

## D-037 — How the model fits into a scan: safeguards, fallback, stored lists

- **Date / phase:** 2026-11-25 · Phase 7 · **Accepted**
- **Photo scans:** OCR, then `clean_ocr_text()` (`app/ingredients/cleanup.py`), then matching. The cleanup step:
  - sends the training prompt with temperature 0
  - drops any returned entry that isn't readable in the OCR text, using the check that also filtered the training data, now shared from `app/ingredients/visibility.py`
  - falls back to the rule-based splitter when Ollama is unreachable (`unavailable`), slower than `CLEANUP_TIMEOUT_SECONDS` (`timeout`), out of tokens (`too_long`, almost always a repetition loop), or the reply isn't the JSON list (`invalid_reply`)

  A scan never fails because of the model. Fallbacks are counted by reason in `dewbetter_cleanup_fallbacks_total`.
- **Answer limit:** the answer may use at most the OCR text's length in characters plus 32 tokens, capped at 768. Across 4,448 training and real answers, the longest used 0.85 tokens per character. On the real photos this cut only loops and rambling, never a correct answer, and loops end sooner.
- **Repetition penalty:** measured and rejected. 1.1 lowered F1 from 0.762 to 0.752, and 1.2 lowered it to 0.723, because ingredient lists legitimately repeat words and punctuation. It stays a setting, defaulting to off.
- **Typed lists** skip the model: a person typed them, so the splitter is enough and costs nothing.
- **Stored lists:** each scan stores `cleaned_ingredients` and `cleanup_method` (`model`, `splitter` or `splitter_fallback`). The migration adds the column, plus a CHECK that the two are set together. Reading a scan reanalyses the stored list against the current profile, and never calls the model again.
- **Settings:** `OCR_CLEANUP=splitter` turns the model off entirely. The tests use that by default, with a fake Ollama (an httpx mock transport) for the model path, so the suite never needs a running model.
- **Rejected:**
  - Failing the scan when the model fails: a working fallback exists.
  - Re-running the model when a scan is read: slower, and the answer could change.
  - Sending typed lists to the model: it adds latency for no measured gain.

## D-038 — Benchmark on the M5: model inference is the bottleneck, repetition loops make the tail

- **Date / phase:** 2026-11-25 · Phase 7 · **Accepted**
- **Method:**
  - **Harness:** `backend/scripts/benchmark_scans.py` drives the real API in-process, against Postgres, Tesseract and Ollama on the same Mac.
  - **Photos and load:** the 60 real photos, 3 warm passes, one request at a time.
  - **Cold start:** measured once, after unloading the model.
  - **Baseline:** one pass with the splitter only.
  - **Timing source:** stage times come from the same window `/metrics/latency` serves. `llm_load` and `llm_inference` are Ollama's own measurements, recorded through the new `record_stage()`.
- **Results (Apple M5, 16 GB, model in memory, 180 scans):**

  | Stage | p50 | p95 |
  |---|---|---|
  | preprocess | 37 ms | 116 ms |
  | ocr | 256 ms | 746 ms |
  | llm_cleanup | 843 ms | 4,286 ms |
  | ↳ llm_load | 1 ms | 2 ms |
  | ↳ llm_inference | 832 ms | 4,273 ms |
  | matching | 32 ms | 81 ms |
  | **total** | **1.17 s** | **3.80 s** |

  The splitter-only pass ran at 0.29 s p50 and 0.83 s p95. The cold start added 296 ms of model loading, from the OS file cache; a first load after a reboot would be slower.
- **Bottleneck:** model inference, about 72% of a typical scan. OCR is second at 22%. Model loading, once the model is in memory, and matching are negligible.
- **The tail:** 21 of the 168 cleaned scans (the same 7 photos each pass) loop until the answer limit and then fall back. They are the slowest 5%.
- **Trade-off:** the model costs about 0.9 s at p50 and 3 s at p95 per photo, for ingredient F1 0.767 against 0.646 without it. For a photo scan a user is waiting on, that's worth it. The README gives these as measured figures for this machine, not as targets.
- **Next levers, not built:**
  - **Stop loops early:** stream the answer and abandon it the moment an entry repeats. That's the biggest p95 win.
  - **Prompt caching:** reuse the system prompt's cached prefix between calls.
  - **Better OCR:** page segmentation and cropping, which would help speed and recall.

## D-039 — The app's API types are written by hand

- **Date / phase:** 2026-11-26 · Phase 8 · **Accepted**
- **Decision:** `mobile/src/api/types.ts` mirrors the API's Pydantic schemas by hand. `mobile/src/api/endpoints.ts` has one typed function per endpoint, and screens call only those.
- **Why:** the generator we'd use, openapi-typescript, declares a peer dependency on TypeScript 5. Expo SDK 58 ships TypeScript 6, so npm refuses the install. The app uses 31 types, few enough to keep in step by reading `/docs`.
- **Rejected:**
  - **Forcing the install with `--legacy-peer-deps`:** it hides real incompatibilities, for every later install too.
  - **orval or openapi-generator:** they generate whole clients, more code to explain than the types themselves.
- **Risk:** the types can drift from the API. The E2E flows (D-044) catch drift in what the screens use.
- **Revisit:** when openapi-typescript supports TypeScript 6. Generate the types then, and diff them against these.

## D-040 — Sign-in tokens: access token in memory, refresh token in the Keychain

- **Date / phase:** 2026-11-26 · Phase 8 · **Accepted**
- **Decision:**
  - **Access token** (15 minutes): kept in memory only.
  - **Refresh token** (30 days, single use, D-017): kept in the iOS Keychain or Android Keystore through expo-secure-store.
  - **Renewal:** on a 401 the client swaps the refresh token once and retries. Concurrent requests share one renewal, because each refresh token works only once.
  - **Offline launch:** if the API can't be reached at launch, the user stays signed in, so the offline cache (D-041) can show their data.
  - **Clean slate:** the offline cache is emptied whenever a session starts or ends. The E2E flows found that without this, a new sign-in briefly showed the previous account's cached data.
- **Rejected:**
  - **AsyncStorage for the refresh token:** it isn't encrypted.
  - **Persisting the access token:** it lasts 15 minutes, so a fresh one costs one refresh call at launch.
- **Revisit:** Phase 11's security pass.

## D-041 — Offline: a read cache in SQLite, no offline writes

- **Date / phase:** 2026-11-26 · Phase 8 · **Accepted**
- **Decision:**
  - **Storage:** `mobile/src/storage/cache.ts` keeps the last API answer for each screen in one expo-sqlite table (`key`, `json`, `saved_at`).
  - **Reads:** `useCachedResource` shows the cached copy at once, then asks the API. If the API can't be reached, the screen keeps the copy and says how old it is.
  - **Writes:** scans, saves and deletes need the API. Offline they fail with "Can't reach DewBetter. Check your connection."
  - **Refreshing after a change:** `invalidate(...)` refetches only the screens that are open.
- **Why no offline writes:**
  - Scans need the server's OCR and model anyway.
  - Never-together marks and flags are computed on the server from the whole product list, so a queued edit would show stale analysis.
  - A write queue needs conflict handling between devices.
  - Reads are what people need in a shop or at the sink: "what's in this product, and is it in my evening routine?"
- **Rejected:**
  - **A full local-first database with sync (WatermelonDB, TinyBase):** more concepts, and the server would still own the analysis.
  - **AsyncStorage:** unencrypted, like SQLite, but with no queries and a size limit on Android.
- **Revisit:** if people ask to edit routines offline. Routine edits are the safest to queue, because they don't change any analysis.

## D-042 — Label photos come from the system camera and photo picker

- **Date / phase:** 2026-11-26 · Phase 8 · **Accepted**
- **Decision:** the Scan tab uses expo-image-picker. "Take a photo" opens the system camera and "Choose a photo" opens the system photo picker. A typed list is the third option.
- **Why:**
  - The system camera already handles focus, exposure and retakes.
  - The system picker needs no photo-library permission: the app only receives the photo chosen.
  - Both work in Expo Go, so development needs no native build.
- **Rejected:** expo-camera with our own viewfinder. That's only needed for the live-viewfinder stretch goal, which isn't built: its trade-offs are in the Phase 8 report and need a decision first.
- **Camera permission:** asked only when the user taps "Take a photo". If it was refused for good, the app points to Settings.

## D-043 — Navigation: the signed-in state and the profile decide the first screen

- **Date / phase:** 2026-11-26 · Phase 8 · **Accepted**
- **Decision:**
  - **Signed out:** the Welcome screen (create an account, or sign in).
  - **Signed in without a skin profile:** profile setup. `GET /profile` returning 404 means the profile hasn't been set up yet.
  - **Otherwise:** five tabs (Scan, Products, Routines, Calendar, Profile). Results, product, routine and schedule screens open above the tabs.
- **Why:** onboarding state lives on the server, so a second device or a reinstall starts in the right place.
- **Rejected:** a local "onboarding done" flag, which goes wrong on a second device and after a reinstall.
- **Calendar tab:** a placeholder until Phases 9 and 10.

## D-044 — End-to-end tests with Maestro, driving Expo Go in the iOS simulator

- **Date / phase:** 2026-11-26 · Phase 8 · **Accepted**
- **Decision:** `mobile/e2e/` holds four Maestro flows (Apache 2.0) that tap through the real app against the real API:
  1. onboarding and a typed scan
  2. a real label photo through the system picker
  3. products, never-together marks and a routine
  4. offline mode
- **How the flows work:**
  - **Fresh user:** each flow starts from its own new account, so the flows don't depend on each other.
  - **Selectors:** elements are found by `testID` or by what VoiceOver reads, which also checks the accessibility labels.
  - **The photo:** the photo flow uses one Open Beauty Facts photo from the Phase 6 evaluation set, added to the simulator by `e2e/add-test-photo.sh`.
- **Rejected:**
  - **Detox:** it needs a native development build, not Expo Go, and more setup.
  - **Appium:** heavier, and needs a WebDriver server.
  - **Component tests alone:** they mock fetch, files, storage and the keyboard. Three of the five bugs below were in exactly those parts.
- **Found by the flows and fixed:**
  - photo uploads failed (D-045)
  - the offline cache leaked between accounts (D-040)
  - the keyboard covered error messages
  - the pull-to-refresh spinner showed on background refreshes
  - VoiceOver read a decorative chevron
- **Limits:**
  - iOS only so far.
  - Flow 4 needs the API stopped by hand.
  - Each run leaves test accounts in the development database.
- **Revisit:** Phase 12. Decide whether CI runs these on a macOS runner, and use a throwaway database.

## D-045 — Photo uploads send an expo-file-system File

- **Date / phase:** 2026-11-26 · Phase 8 · **Accepted**
- **Decision:** `scanPhoto()` appends `new File(uri)` from expo-file-system to the FormData.
- **Why:** in Expo SDK 58, `expo/fetch` is installed as the global `fetch` on iOS and Android (Expo docs). It rejects React Native's older `{uri, name, type}` form parts with "Unsupported FormDataPart implementation"; Expo's own test suite checks for that rejection. The expo-file-system docs show appending a `File` to FormData. The E2E photo flow caught the failure: every upload failed before reaching the API.
- **Rejected:**
  - **`EXPO_PUBLIC_USE_RN_FETCH=1`:** it switches the whole app back to React Native's fetch, to keep one old pattern.
  - **Base64 in JSON:** about a third larger, and the API would need a second upload format.
  - **`File.createUploadTask`:** a separate upload API for a single call.

## D-046 — The app's look comes from the design canvas, as tokens in one file

- **Date / phase:** 2026-11-27 · Phase 8 follow-up (design) · **Accepted**
- **Decision:** the "DewBetter App Design" canvas's handoff board gave colour roles, a type scale, spacing, corner radii, elevation and motion values. They live in `mobile/src/theme.ts`; every component reads them from there.
  - **Colour:** an ivory ground, fern primary, and one colour pair per meaning: Avoid, Caution, Good to know, a never-together clash, a reading guess, morning, evening. The board checked every text and background pair against WCAG AA.
  - **Type:** Instrument Serif for headings at 24pt and up, Figtree for text, DM Mono for INCI names and small labels. All three are SIL Open Font License, loaded with `@expo-google-fonts` packages. Each style has a Dynamic Type limit from the board.
  - **Icons:** the board's own 24-point line icons, drawn with `react-native-svg` (`components/Icon.tsx`). It replaces `@expo/vector-icons`, which is removed.
  - **No pictures of products:** cards and headers use a "label swatch", the ingredient text in small mono capitals on a warm gradient. DewBetter has no packshots, and label photos aren't kept.
- **Colour is never the only signal:** each flag level also has an icon and a word, and a selected chip has a check.
- **Rejected:**
  - **A component library** (Tamagui, React Native Paper): another system to learn, and its look would fight the board.
  - **Keeping the system font:** the serif is half the brand.
  - **Dark mode now:** the board gives the values but plans it for later.

## D-047 — Navigation: Today, Shelf, a raised Scan button, Routines, You

- **Date / phase:** 2026-11-27 · Phase 8 follow-up (design) · **Accepted**
- **Decision:**
  - **The tabs:** Today, Shelf, Routines and You. The raised centre button opens the scan sheet (Take a photo, Choose a photo, Type the list) from anywhere. The tab bar is drawn by `navigation/TabBar.tsx`. The Scan "tab" is a placeholder that never shows.
  - **Today** answers "what now": a scan card, one next step, this morning's or tonight's routines, clashes worth a look, and recent scans.
  - **Scanning:** a photo goes to a full-screen Reading screen with the dew loader. Typed lists go straight to the results.
  - **Sheets:** the scan sheet and the source sheet are native form sheets sized to their content. Saving a product, a schedule rule and a new routine use the native page sheet.
  - **Every screen draws its own top bar.** A swatch header with a back or close button can't be a native header.
- **Why:** the design's strategy board. Scanning is an action, not a place. Calendar is a setting plus a review step, not a tab. "Shelf" is the community's word, and "Products" sounds like a store.
- **Two one-shot notes** (`lib/pendingIntent.ts`):
  - **Onboarding's "Scan my first label":** saving the profile swaps the whole navigator, so the button can't open the sheet itself. Today opens it instead.
  - **Saving a product:** it closes two screens on the way back to the Shelf. React Navigation 7's `popTo` goes back to the tabs, but the nested Shelf params didn't arrive, so the Shelf reads the note instead.
- **Rejected:**
  - **Keeping the five old tabs:** Scan was a tab you sat on, and Calendar a tab for something not built.
  - **A start-day picker for routines:** the planner picks days (Phase 10). Today lists frequencies without claiming which days.

## D-048 — Results lead with a summary strip, not a score

- **Date / phase:** 2026-11-27 · Phase 8 follow-up (design) · **Accepted**
- **Decision:** a results screen goes from the summary strip, to the flags for this profile, to clashes with the shelf, to the full ingredient list.
  - **The strip:** "1 to avoid · 2 cautions · 1 good to know", the clash by product name, and "4 of 6 recognised · 1 to confirm · 1 not recognised".
  - **Flags** start collapsed to their level and title. Expanding one shows the explanation, the ingredients that triggered it, and its sources.
  - **The full list** opens on demand.
- **Reading confidence:**
  - Each ingredient is recognised, a guess ("Read as GLYCERIN?"), or not recognised.
  - A guess has its own **Yes** (one tap) and **Change** (type the name). A confirmed guess is saved under its standard name, written as a person would ("Glycerin").
  - The save sheet lists unrecognised lines with one-tap **Remove**. They stay unless removed, because we can't be sure they aren't real ingredients.
- **Zero flags** reads "Nothing to flag for your profile", what was checked, and "That's about our rules, not a verdict on the product". It never says "safe".
- **Sources:** a chip's label (AAD, FDA, EU, Study, PubChem, CosIng) comes from the source link's site (`lib/sources.ts`). The chip opens a source sheet with the full title, the link, and the one "isn't medical advice" line.
- **All wording comes from the API** (`rules.toml`): flag titles, messages, clash reasons and sources. The app adds none.
- **Rejected:** a suitability score or rating. It implies a judgement the sources don't make (design brief, D-026).

## D-049 — What the design shows that the app doesn't do yet

- **Date / phase:** 2026-11-27 · Phase 8 follow-up (design) · **Partly resolved by D-050**
- **Built:** the canvas's "Launch · v1.0" scope, except for the gaps below.
- **Needs API work first:**
  - **The "Why we're saying 'separate days'" note as its own box.** The loader joins a rule's reason and interpretation into one string (`importer.py`), so the app shows them as one paragraph. Fix: store `interpretation` in its own column and return it.
  - **"Shown because: dry · sensitive · acne"** on each flag. The API doesn't say which profile answer matched.
  - **The zero-flag ledger's counts** ("4 skin checks · 3 pairing rules"). The app says "Skin checks for your profile" without a number, rather than hard-coding counts that would go stale when `rules.toml` changes.
  - **Ingredient detail** (CosIng functions, groups, other names). The database has them; the API doesn't return them yet. The canvas plans this for v1.1.
  - **Reordering a routine's products.** Schedule rules have no order, so rows are numbered in the order they come back.
- **Later on the canvas, not built:**
  - the planner, Plan my week and Google Calendar (Phases 9–10; shown as "Coming next")
  - the clash map
  - steady shot
  - the label photo as the card picture (photos aren't kept)
  - dark mode
- **Revisit:** before Phase 10. The interpretation column and "shown because" are small API changes worth making together.

## D-050 — API support for the design: interpretations, "shown because", counts, ingredient detail, order

- **Date / phase:** 2026-11-27 · Phase 8 follow-up (design) · **Accepted**
- **Decision:** five small API changes close the gaps D-049 listed as needing API work.
  1. **Interpretation apart from reason.** `ingredient_interactions.interpretation` is a new column. The loader stops joining it onto the reason, and analyses and `/conflicts` return both. The app shows the interpretation in its own dashed note ("Why we're saying 'separate days'"), so DewBetter's reading is never mistaken for the source's words. Rerun `make load-ingredients` after migrating.
  2. **`shown_because` on every flag.** The answers that matched the flag's audience (skin type, sensitive, concerns), or `everyone`, or `avoid_list`. `Audience.matching()` computes it, and `includes()` is now built on it. The app shows "Shown because: dry · sensitive · acne", which opens the profile editor.
  3. **`rules_checked` on every analysis.** The number of flag rules whose audience includes this profile, and the number of never-together rules. "Nothing to flag" shows real counts that follow `rules.toml`, not hard-coded numbers.
  4. **`GET /ingredients/{id}`.** It returns:
     - other names, each with its source (curated aliases cite theirs; the rest come from CosIng)
     - CosIng functions, with "NOT REPORTED" sent as none
     - DewBetter groups with their sources and interpretations
     - our own entry, for ingredients CosIng lacks
     - the flags that apply to this person, and the never-together rules seen from this ingredient's side

     It needs sign-in like everything else, because the flags are personal.
  5. **Routine order.** `product_schedule_rules.position` is a new column. New products go last. `PUT /routines/{id}/order` takes every product once, and anything else is a 422, so a stale screen can't drop one. The app's "Edit order" moves a product up or down. Buttons rather than dragging: they work with VoiceOver and need no gesture library.
- **Functions in CosIng's own words.** The app shows "Skin conditioning – humectant", not a rewrite like "Holds water in". Rewriting each term would put claims in DewBetter's mouth that no source checked. Revisit with CosIng's official function definitions as the source.
- **Rejected:**
  - **Working out "shown because" in the app:** it would copy the audience rules out of `rules.toml`.
  - **Splitting reason from interpretation in the app by matching the text:** brittle.
  - **Drag to reorder:** a gesture library, and harder with VoiceOver.
- **Still open from D-049:** the planner, Plan my week and Google Calendar (Phases 9–10), the clash map, steady shot, label photos as card pictures, and dark mode.

## D-051 — Connecting Google: the API holds the connection, the app hands in the answer

- **Date / phase:** 2026-12-01 · Phase 9 · **Accepted; checked with a real account on 2026-12-03** (connected, both permissions granted, busy times read; nothing written)
- **Who holds the tokens:** the API. The Phase 10 planner runs there and needs the calendar when the phone is off. The app never sees a Google token or password.
- **Permissions:** exactly two. `calendar.freebusy` (busy time ranges only) and `calendar.app.created` (make a calendar of our own and manage its events). The API checks which were granted, because people can untick one on Google's screen; a partial grant is revoked and explained.
- **The three steps:**
  1. The signed-in app asks to start. The API stores a hash of a random `state` and an encrypted PKCE verifier, for 10 minutes, and returns Google's consent page. The app opens it in the system's sign-in browser.
  2. Google sends the browser to `/calendar/google/callback`. Nobody is signed in there, so it only passes the answer on to the app's own address, which was checked against a short list when the sign-in started.
  3. The signed-in app hands the answer in. It must be the account that started, and it works once. Only then is the code exchanged for tokens.
- **Why not finish in the callback:** someone could start connecting, send the consent link to another person, and end up with that person's calendar on their own account. Step 3 stops it; a test covers it.
- **PKCE:** Google documents it for installed apps, not on the web-server page. Google's sign-in page accepted a request carrying it; the exchange is only proven once a real account connects. It stops a stolen code being used in another sign-in.
- **At rest:** both tokens are encrypted with Fernet (`cryptography`, Apache-2.0 or BSD). The keys are in `TOKEN_ENCRYPTION_KEYS`, with no built-in default: a key in the source protects nothing. The first key encrypts and all decrypt, so a key can be replaced. `make calendar-key` adds one.
- **When Google ends access** (after 7 days in Testing, or removed by the person): the tokens are wiped, the status becomes "needs reconnecting", and nothing else is lost. Checking the status renews an expired token, about once an hour at most, so "Connected" stays true.
- **Disconnecting** removes the DewBetter calendar first if asked, then revokes. If removal fails the connection is kept, because afterwards nothing can be deleted.
- **Rejected:**
  - **Tokens on the phone:** the planner couldn't use them.
  - **google-auth and google-api-python-client:** much larger than the seven calls needed, and harder to explain line by line.
  - **The broad `calendar` scope:** it can read every event.
  - **Asking for the person's email to show which account is connected:** a third permission for a label.
- **Limits:** Google accepts only `localhost` or public HTTPS callbacks, so connecting works in the simulator, not on a physical phone, until the API has a public address. Only the main calendar's busy times are read: listing the others needs another permission.

## D-052 — Calendar tools: what a model may not do is refused in code

- **Date / phase:** 2026-12-01 · Phase 9 · **Accepted**
- **Decision:** `app/calendar/tools.py` has four functions for the Phase 10 planner: read busy times, and create, move and delete a routine session. They aren't HTTP endpoints, apart from reading busy times.
- **Refused in code:** any calendar but DewBetter's; any event DewBetter didn't create for this person; another person's rules; dates in the past or over 60 days ahead; more than 31 days of busy times at once; unbounded text.
- **No duplicates:** each event's ID is chosen before the call, so repeating a call whose reply was lost is safe. Making the calendar itself isn't repeatable, so it isn't retried.
- **Retries:** 0.5, 1 and 2 seconds, for rate limits, 5xx and lost connections. Nothing else is retried.
- **Every event sent** leaves a row in `calendar_sync_log`, one per schedule rule, with a short reason if it failed. Google's replies and tokens are never stored or logged.
- **A session is one 15-minute event**, named after the routine, listing its products in order. It is marked free and private: it shouldn't make anyone look busy, or show colleagues a skincare routine. One reminder at the start.
- **Usual times** (07:30 and 22:00 to begin with) and the time zone live in `calendar_preferences`, apart from the connection, because a plan exists without Google.
- **Testing:** `tests/google.py` is a stand-in that follows Google's documented rules, and the tests can't reach the network. `scripts/fake_google.py` puts it behind a local server, so the app's whole flow runs in the simulator without a Google account. Eight safety checks were broken on purpose; the tests catch all eight, one after a weak test was fixed.

## D-053 — Screens showing the same data share every fresh copy

- **Date / phase:** 2026-12-01 · Phase 9 · **Accepted**
- **Problem:** tabs stay mounted. When one screen fetched newer data, others kept showing theirs; the calendar flow found Today still calling a dead connection connected.
- **Decision:** writing to the offline cache tells every screen showing that key, which then shows the same copy without fetching again.
- **Rejected:** a data library such as TanStack Query. It would do this and more, but replaces about 90 readable lines with a dependency and a second cache beside SQLite.

## D-054 — The planner: a hand-rolled ReAct loop over tools that check everything

- **Date / phase:** 2026-12-04 · Phase 10 · **Accepted.** Settles D-009.
- **The loop** (`backend/app/agent/loop.py`, about 150 lines):
  1. Send the conversation and the tool list to the local model through Ollama's `/api/chat`.
  2. The model replies with a tool call.
  3. Run the call. The tool checks it before changing anything, and its result goes back into the conversation.
  4. Repeat until the model calls `finish`, or it has used 40 replies.
  Temperature 0, so the same week gives the same steps.
- **Who decides what:**
  - **Code decides what's allowed.** `constraints.py` holds the rules: how often, spacing, morning or evening, clashes, busy times, the hours a session may start, and the past. `suggestions.py` finds the ways a product fits the week by trying every set of days (at most 127). `questions.py` writes the questions.
  - **The model decides the order of work:** which product to place first, which suggestion to take, whether to move a session's time, and when to stop and ask.
  - **The person** answers the questions and approves the week.
- **The tools:** `get_routines`, `get_busy_times`, `suggest_days`, `schedule` (adds slots), `unschedule`, `set_time` (a free time within 90 minutes of the usual time), `check_plan`, `ask_person` and `finish`.
  - `finish` is refused while any problem is neither fixed nor asked about.
  - It is also refused while a product is missing more turns than it has to. Without that, a model could place one turn, ask, and leave the person to skip the rest; qwen2.5:7b did exactly that in the app.
- **Asking, not guessing:**
  - The questions are part of the proposed week, shown with it, as on the design board. Planning never pauses mid-run, so no saved conversation is needed.
  - There are two kinds of question: a session busy with nothing free nearby, and a product that can't have a turn because of a clash or a busy time.
  - The words and choices come from the checks, never from the model, so a small model can't misstate someone's calendar. Every choice is tried on a copy of the plan first.
  - "I'll pick a time" is always offered for a busy session, and the person's time is accepted even inside a busy time.
- **Writing to Google:** after Approve, plain code copies exactly the sessions the person saw, with the Phase 9 tools. The model never has a tool that writes to Google. This was the user's choice; the brief's "only then call the calendar-write tool" holds because approval comes first.
- **When the model fails** (Ollama is down, or the budget runs out), the rules planner (`rules_planner.py`) drives the same tools in a fixed order. The plan is marked "Planned without the assistant". This was also the user's choice. The rules planner is the baseline in D-055.
- **The trace:** every step is a row of `plan_steps`, saved as it happens:
  - notes from the code (reading the calendar, which planner ran)
  - each model reply, with its time and token counts
  - each tool call, with its arguments, the model's one-line `why` and the result
  - reminders sent when the model replied without calling a tool
  - the person's answers and approval

  It can be read at `GET /plans/{id}/trace`, on the app's "How this was planned" screen, and with `scripts/show_plan_trace.py`.
- **Made for small models, after measuring (D-055):**
  - Every tool result has a `next` list, worked out by the checks.
  - Arguments are read leniently: a product's name for its key, a list written as one string, a slot written as an object, unknown arguments ignored.
  - The model's reasoning goes in each call's `why` argument instead of text before the call. These models either write or call in one reply, not both.
- **Rejected:**
  - **LangGraph:** its main gain, pausing for a person mid-run, isn't needed when questions are part of the proposed week.
  - **The model writing the questions:** it could misstate busy times.
  - **The model holding the write tool:** a write to someone's real calendar shouldn't depend on a 7B model's tool choice.
  - **A model-only planner with one check at the end:** in the first runs, models miscounted spacing and picked clashing days.

## D-056 — Plans are 7-day windows, and the latest approval is in force

- **Date / phase:** 2026-12-04 · Phase 10 · **Accepted**
- **A plan covers 7 days** from the day it starts: today, or the day after the last plan. Rolling windows avoid defining part-weeks; "3 times a week" means 3 times in those 7 days.
- **Planning again replaces the rest:** each day follows the most recently approved plan that covers it. Older plans stay, as history. Spacing counts from each product's last use in the 14 days before, by the plan in force on each day.
- **Drafting runs in the background:**
  - `POST /plans` answers 202 at once, and a FastAPI background task runs the planner. The app checks every 1.5 seconds and shows what the planner is doing.
  - Limit: this runs inside the API process, so a restart cuts a draft off. It is marked failed after 15 minutes without a step. A job queue (RQ, Celery) would survive restarts but isn't needed for one process.
- **Tables:**
  - `plans`, `plan_sessions` and `plan_uses` are relational, because Today, the Google copy and the history query them.
  - `plan_questions` keeps its choices as JSON.
  - `plan_steps` is the trace.
  - Busy times and skipped turns are JSON on `plans`, because they're only ever read back whole.
- **One session per morning or evening,** with every routine's products in it, and one Google event per session.
- **Out of date:** a plan records a fingerprint of the routines, rules, clashes and last uses it was made from. If they change before approval, answering or approving says "Plan again".
- **Not built:** the board's automatic drafts (when a routine changes, and every Sunday). The app says to plan again instead.
- **Rejected:**
  - **Monday-to-Sunday weeks:** planning on a Thursday would need rules for part-weeks.
  - **The whole draft as one JSON document:** Today and the Google copy would have to dig sessions out of it.

## D-055 — The planning model: qwen2.5:7b, measured against the rules planner

- **Date / phase:** 2026-12-04 · Phase 10 · **Accepted**
- **How it was measured:** `scripts/evaluate_planner.py` gives every planner the same 9 test weeks, in memory, on the M5. Each week tests one thing:
  - the design board's week: a clash and a full evening
  - two routines with no calendar
  - an "either" product clear of a same-session clash
  - a clash that costs a turn
  - a product used the day before
  - planning at noon
  - busy evenings with time free nearby
  - six products with two clashes and busy times
  - two daily products that can't share a day

  The models run at temperature 0, so a run repeats. Each run records whether the plan finished, how many questions it asks, how many turns it leaves out, model replies, refused calls and time. Results are in `docs/benchmarks/planner-*.json`, with the full trace of each model's run on the board's week.
- **Candidates:** the families the brief named that fit in 16 GB: qwen2.5:3b (1.9 GB), qwen2.5:7b (4.7 GB) and llama3.2:3b (2.0 GB), all 4-bit, from Ollama's library.
- **Three rounds, and what changed between them:**

  | Round | Change | qwen2.5:7b | qwen2.5:3b | llama3.2:3b |
  |---|---|---|---|---|
  | 1 | Hints in every result, lenient arguments, reasons in a `why` argument, and a product left out of a busy evening can be asked about | 7 of 9 | 7 of 9 | 1 of 9 |
  | 2 | `schedule` adds slots instead of replacing them, with an `unschedule` | 9 of 9 | 8 of 9 | 3 of 9 |
  | 3 | Questions can't stand for turns that fit (below); the hint names the exact slots to add | 9 of 9 | 8 of 9 | 3 of 9 |

  Before round 1, the first tries failed on the board's week with every model.
  - All three wrote "Call set_time with…" as text instead of calling it: these models either write or call in one reply, not both.
  - Llama re-read the routines in a loop.
  - The 3B tried clashing days the suggestions had ruled out.
- **The loophole round 3 closed:** in the app, qwen2.5:7b placed one turn of a serum, then asked about it. The question stood for every missing turn, so the person would have been offered to skip three turns that fit. `finish` now refuses that: a product may only miss the turns no option avoids. A test reproduces the case. Round 2's "finished" counts were too generous because of it.
- **Final results (round 3):**

  | Planner | Finished | Questions | Turns left out | Replies | Refused | Time, 9 weeks |
  |---|---|---|---|---|---|---|
  | Rules planner | 9 of 9 | 5 | 8 | none | 0 | 0.4 s |
  | qwen2.5:7b | 9 of 9 | 6 | 12 | 90 | 2 | 195 s |
  | qwen2.5:3b | 8 of 9 | 7 | 14 | 124 | 0 | 146 s |
  | llama3.2:3b | 3 of 9 | 1 | 7 | 143 | 72 | 131 s |

- **Decision:** qwen2.5:7b is the default (`PLANNER_MODEL`). It's the only model that finished every week. A week takes about 14 seconds typically and 61 seconds at most, which the app covers with progress from the planner's steps. The rules planner takes over whenever the model doesn't finish.
- **Honest reading:**
  - **The rules planner is as good or better on these weeks.** The model asked one more question in total and left out 4 more turns. On busy evenings it asks about leaving a product out, where the rules planner keeps the product in and offers a later time.
  - **The model's plans are valid only because the checks make anything else impossible.** Its real contribution is choosing the order of work and when to ask, and on weeks this small a fixed order does as well.
  - **Where a model could help more:** weeks with many products and conflicting wishes ("keep weekends light"), which plain rules don't express. That would need preferences the app doesn't collect yet.
- **Rejected:**
  - **qwen2.5:3b:** faster, but it looped on a week the 7B finished, and left out more turns.
  - **llama3.2:3b:** most of its calls were refused for bad arguments.
  - **A cloud model:** not free to run (brief).
  - **A larger local model:** 14B at 4-bit (about 9 GB) wouldn't leave room for the simulator, Postgres and the cleanup model in 16 GB.
- **Revisit if:** newer small models with better tool calling, such as Qwen3's smaller sizes, are worth trying. The script makes the comparison repeatable.

## D-057 — Encryption at rest: people's notes and Google's tokens, with the database checking

- **Date / phase:** 2026-12-06 · Phase 11 · **Accepted**
- **Decision:** encrypt with Fernet, in the API, before storing:
  - Google's tokens and the PKCE verifier, as in Phase 9
  - the free text people write about themselves: why they avoid an ingredient, their notes on a product, and their own never-together notes. This was the user's choice.

  A SQLAlchemy column type (`EncryptedText`) does it on every write and undoes it on every read, so the rest of the code sees plain text.
- **The database checks too:** every encrypted column has a CHECK that its value starts the way every Fernet value does (`gAAAAA`). A raw query or migration that forgot to encrypt is refused, instead of quietly storing plain text.
- **Keys:**
  - The keys are `ENCRYPTION_KEYS`, renamed from `TOKEN_ENCRYPTION_KEYS`, which still works. They are required outside development.
  - The first key encrypts and all of them decrypt, so a key is replaced by putting the new one first and running `scripts/rotate_encryption_keys.py`.
  - A note under a retired key reads as "This can't be read" instead of breaking the page.
- **What isn't encrypted, and why:** skin profiles, product names, ingredients, scans and plans are searched, matched or ordered in SQL, which encrypted values can't be. They rely on disk encryption: FileVault on a Mac (off on the development Mac; turning it on is the user's), or the hosting's encryption at rest. Passwords and DewBetter's refresh tokens are hashed, which is stronger than encrypting, because they never need reading back.
- **Existing notes:** the migration encrypted the 11 reasons already in the development database before adding the checks.
- **Rejected:**
  - **Disk encryption only:** a leaked dump or backup would show the notes.
  - **Postgres's pgcrypto:** the key would travel to the database with every query, and could appear in its logs.
  - **Encrypting every personal column:** matching and ordering would have to move out of SQL.

## D-058 — Rate limits, request size limits and redacted logs

- **Date / phase:** 2026-12-06 · Phase 11 · **Accepted**
- **Rate limits:** a sliding window per limit and caller (address, account or user), in the API process (`app/security/rate_limit.py`, about 60 lines). This was the user's choice. Refused requests get 429 with `Retry-After`, and aren't counted, so waiting always works.
  - Sign-in is limited per address and per account, so guessing one person's password from many addresses is slow too.
  - The expensive routes have their own limits: photo scans, planning, and connecting Google.
  - Every request from an address is limited too.
  - The numbers are in `docs/security.md`.
- **Limit of the approach:** counts reset when the API restarts and aren't shared between processes. The API runs as one process; a shared store (Redis, or a table) is the change for more.
- **Request size:**
  - Plain ASGI middleware refuses bodies over 256 KB, or 10 MB plus form overhead for the photo upload. It refuses them as soon as they're known to be too big, whether declared up front or counted as they arrive.
  - The biggest real JSON body, a long ingredient list, is under 30 KB.
- **Logs:** uvicorn's access log no longer shows the Google callback's query string, which carries a one-time sign-in code. Found in the API's own log while checking the real Google connection.
- **API docs:** `/docs`, `/redoc` and `/openapi.json` are only served while developing.
- **Rejected:**
  - **slowapi with Redis:** a library's decorators and a new service, for what 60 lines do in one process.
  - **Limits only at a proxy:** none runs in development, and per-account limits need the request body.

## D-059 — The input audit is a test, and the scanners are one command

- **Date / phase:** 2026-12-06 · Phase 11 · **Accepted**
- **Input audit:** every request field was checked for a type and a maximum size. Four gaps were fixed: an unbounded list of skin concerns, an unbounded list of product IDs, and time zones with no length limit (they were already checked against the real list of zones).
- **As a test:** `tests/test_input_bounds.py` reads the API's own OpenAPI description and fails if any text or list a request can send has no maximum, or any JSON body accepts unknown fields. New endpoints are covered without being listed. Removing a limit on purpose made it fail.
- **Scanners**, all free, run with `make audit`:
  - **pip-audit** (PyPA): no known vulnerabilities in the pinned Python packages.
  - **npm audit:** six findings, all in development tools rather than shipped code. Three were fixed within their allowed versions. Three moderate ones in Expo's build fingerprint tool are accepted; their only "fix" is a downgrade to Expo SDK 52.
  - **gitleaks** (MIT): one finding in the history, not a secret. It's the European Commission's public CosIng search key, recorded in `.gitleaksignore` with the reason.
- **Rejected:**
  - **A one-off audit written up and left:** the next endpoint would go unchecked.
  - **Paid scanners:** not free (brief).

## D-060 — Your data: a readable export, and deletion that asks for the password

- **Date / phase:** 2026-12-06 · Phase 11 · **Accepted**
- **Export:** `GET /account/export` returns everything DewBetter holds about the person as one JSON file, readable without the app:
  - account, profile and avoided ingredients with their reasons
  - products, routines with their rules, clashes and scans
  - plans with their questions and the planner's trace
  - calendar settings and the events sent to Google

  Notes come out decrypted, and products and rules by name. It never includes a password hash, a token, or anyone else's data. In the app, the file opens in the share sheet: save it to Files or send it on.
- **Deletion:** `DELETE /account` asks for the password again, even though the person is signed in, so a phone left unlocked isn't enough.
  - Google comes first: removing the DewBetter calendar if chosen (the default here, unlike disconnecting, because the person is asking for their data to go), and ending Google's access. Once the account is gone, DewBetter can't do either.
  - If Google can't remove the calendar, nothing is deleted, so the person can try again.
  - Then deleting the user deletes every row they own, through the database's cascades.
- **Rejected:**
  - **Deleting without the password:** anyone holding an unlocked phone could do it.
  - **A soft delete, kept for a while:** "delete" should mean gone, and nothing needs the rows afterwards.
  - **CSV files per table:** harder to read than one document, and the plans' structure doesn't fit rows.

## D-061 — CI: GitHub Actions on Linux, four jobs, every action pinned

- **Date / phase:** 2026-12-06 · Phase 12 · **Accepted**
- **When:** on every push to `main` and every pull request. A newer push cancels the older run.
- **Jobs** (`.github/workflows/ci.yml`), in parallel:
  - **Backend:**
    - ruff (lint and format)
    - the tests against a real Postgres 17 service, as on the Mac (D-016), with Tesseract installed so the OCR tests run
    - `alembic check`, which proves the migrations match the models
    - pip-audit
  - **ml:** ruff, and the tests, with only the backend's packages. The training libraries (torch and others, about 1.4 GB) are for GPU training, and the two tests that need them skip, as they would on a laptop without them.
  - **App:**
    - typecheck, lint and tests
    - a build check: Metro bundles the whole app for iOS, as a release build would, catching missing modules or files that typechecking misses
    - `npm audit` for high or critical findings
  - **Secrets:** gitleaks over the whole git history. It's downloaded from its GitHub release and checked against the checksum published with it, instead of a third-party action.
- **Supply chain:** every action is pinned to a full commit, with its version in a comment, so a moved tag can't change what runs. The workflow can only read the repository (`permissions: contents: read`), and the checkout doesn't keep its token.
- **Free:** the repository is public, and GitHub Actions runs public repositories free. Linux runners only, so a private copy would also stay within the free monthly minutes. No paid service, and no secrets needed.
- **Checked before pushing:**
  - Every command was run here first, the way CI runs it: the backend tests without `backend/.env`, and the ml tests in a fresh environment with only the backend's packages. That run found two tests that crashed instead of skipping without `transformers`; they now skip.
  - actionlint found no problems in the workflow.
- **Not in CI:**
  - **The end-to-end flows:** they need a macOS runner, the iOS simulator, Expo Go and Maestro.
    - Not the cost: the repository is public, and GitHub's hosted runners, macOS included, are free for public repositories. (This entry first gave cost as a reason. That was wrong for a public repository and is corrected here.)
    - The reasons that hold:
      - The flows take several minutes, and they depend on the simulator's timing, so a flow can fail on a slow runner with nothing wrong in the code.
      - They also need the API, Postgres and Ollama running beside the simulator.
  - **Anything needing Ollama and its models,** several GB. Those tests skip themselves. (D-066 later runs the model's evaluations in CI, in their own workflow.)
  - **A native iOS build:** it needs a macOS runner too.
- **Rejected:**
  - **A macOS runner for the end-to-end flows on every push:** see above. A nightly run that doesn't block pushes is worth adding once the flows wait on what the screen shows, never on fixed times.
  - **Third-party actions for gitleaks or Python audits:** a pinned download and a checksum do the same with less to trust.
  - **One job doing everything:** slower, and one failure would hide the others' results.

## D-062 — Wishes in the person's own words: a model reads them, code checks and applies them

- **Date / phase:** 2026-12-07 · after Phase 12 · **Accepted**
- **Why:** D-055 found the rules planner as good as the model or better. The model's only extra was the order it worked in and when it asked. Reading what a person writes is something rules can't do. So the model gets that one narrow job.
- **What the person does:** before planning, they can write what to plan around, up to 500 characters: "I'm away Thursday to Saturday. Keep weekends light. Vitamin C in the mornings." Before approving, they see:
  - what was planned around
  - what couldn't be kept this week, and why
  - what couldn't be used, in their own words
- **How it works** (`backend/app/agent/wishes.py`):
  1. **Read.** One call to the planning model, with Ollama given a JSON schema. The reply is a list of wishes, each one of four kinds:
     - away days
     - light days
     - a product in the mornings or the evenings
     - days to keep a product off
  2. **Check.** Each wish quotes the words it came from. Code keeps it only if three things hold:
     - the quote is really in the person's text
     - a product wish's words name that product
     - a day wish's words name a day

     Weekday names become this plan's dates, which is unique in 7 days. Anything else is shown back as "couldn't use".
  3. **Apply.** Away days are closed, so nothing is due then. The other kinds are preferences:
     - They rank the suggestions (`wish_cost`).
     - `finish` is refused while a wish is unkept that another valid option would keep. The refusal gives the exact `unschedule` and `schedule` calls that would keep it.
     - A wish the rules don't allow is explained instead of blocking. For example, a toner due on Mondays can't be kept off Monday.
     - The rules planner keeps wishes the same way. The loop's model sees them through `get_routines`.
- **Without the model** (`PLANNER=rules`, or Ollama down), the whole text is shown as not used. Nothing is guessed. End-to-end flow 06 checks this.
- **Stored:** the text and the reading are stored encrypted, in `plans.wishes` and `plans.wishes_read`, under the database check of D-057. Both are in the export (D-060).
- **Measured** (`make evaluate-wishes`, the M5, `docs/benchmarks/wishes-2026-12-07.json`):
  - The test set has 18 sentences holding 27 wishes. Some sentences contain nothing usable: "No fragrance please", "Make it a calm week", "I'll be away next week", and a product whose routine already fixes its time.
  - Results:

    | Model | Sentences read exactly | Wishes missed | Wishes invented | Stopped by the checks | Time, 18 sentences |
    |---|---|---|---|---|---|
    | **qwen2.5:7b** (the default) | **18 of 18** | 0 of 27 | 0 | 4 | 68 s |
    | qwen2.5:3b | 15 of 18 | 4 of 27 | 0 | 9 | 35 s |
    | llama3.2:3b | 14 of 18 | 11 of 27 | 0 | 26 | 45 s |

  - **How it got there:**
    - **The first shape failed.** It had one list per kind, and the reply had to include all four. On qwen2.5:7b it read 3 of 18 sentences exactly and invented 62 wishes. "No fragrance please" came back with away days, light days and a morning product. Taking the examples out of the prompt made it worse: 1 of 18, with 137 invented. The models filled every list they were made to write. The results are in `wishes-2026-12-07-first-round.json`.
    - **One list of quoted wishes fixed most of it:**
      - 14 of 18 with no example in the prompt
      - 16 of 18 with one example, which uses products and days of its own so a copy of it fails the quote check
    - **The checks fixed the two errors left:**
      - "no retinol" was read as the night serum
      - "away next week" was read as this week's days
  - **What the numbers don't show:**
    - **"Invented 0" holds only with the checks.** "Stopped by the checks" also counts correct refusals, such as a morning wish for an evening-only product. So it's an upper bound on what would otherwise have been invented. Most of the 3B models' errors were stopped, and turned into misses, which the person sees.
    - **The test set is small.** It's 18 sentences, written by the developer and not by users, for one week and one set of products. A misread that passes the checks would be planned on. That's why the person sees the reading before approving.
    - **The checks are cheap, so they can be wrong too:**
      - "vit c" doesn't name Vitamin C, so it's shown as not used.
      - With two serums, "the serum" goes to whichever one the model named.
  - **Time:** reading adds about 4 seconds to a plan on qwen2.5:7b.
- **Rejected:**
  - **The loop's model reading the text as it plans:** the reading would be invisible and untested. One call, one JSON reply, checked and shown, is something a person and a test can both look at.
  - **A list per kind:** measured above.
  - **A keyword parser:** it would read the simplest sentences, but phrasing varies ("at a wedding all weekend", "the 10th", "evenings for the vitamin C"). It would need endless cases. Instead, the checks take what a parser does well, matching words to products and days, and apply it to the model's reading.
  - **Light days as hard rules:** turns would be left out for a preference. A light day that can't be kept is explained instead.
  - **Filling in last week's wishes:** away days rarely repeat, so last week's text is offered behind a link instead.

## D-063 — Testing the two claims harder: other people's wish sentences, and repeated planner runs

- **Date / phase:** 2026-12-10 · after Phase 12 · **Accepted**
- **Why:** both of the README's AI claims rested on tests the developer wrote and ran once:
  - "The rules planner matched or beat the model" came from 9 test weeks, each run once.
  - "qwen2.5:7b read 18 of 18 wish sentences" came from sentences the developer wrote. The reply shape and checks were also changed while looking at those same sentences (D-062), so the score measures how well the code fits them.
- **The planner, run again** (`scripts/evaluate_planner.py`, `--temperature`, `--runs`):
  - **At temperature 0, as the app runs:** every planner made exactly the same choices on every week as on 4 December (`planner-2026-12-08.json`). So the D-055 table is reproducible. It isn't the luck of one run.
  - **Sampled at temperature 0.7, with seeds 1 to 5** (`planner-2026-12-08-t0.7-x5.json`). This asks how much a result depends on the one path temperature 0 takes:

    | Planner | Week-runs finished | Weeks finished in all 5 runs | Questions, finished runs | Turns left out, finished runs |
    |---|---|---|---|---|
    | Rules planner (no randomness, 1 run) | 9 of 9 | 9 of 9 | 5 | 8 |
    | qwen2.5:7b | 43 of 45 | 7 of 9 | 31 | 61 |
    | qwen2.5:3b | 40 of 45 | 6 of 9 | 29 | 67 |
    | llama3.2:3b | 4 of 45 | 0 of 9 | 1 | 4 |

  - **What it shows:**
    - With sampling, the 7B still finishes almost every week. Both failures ran out of its 40 replies, on the two busiest weeks. In the app, the rules planner would then take over, and the plan says so.
    - Per finished week, the 7B asks a little more than the rules planner (0.72 questions against 0.56) and leaves out more turns (1.4 against 0.9).
    - The finding stands: on these weeks the rules planner is as good or better.
- **Other people's wish sentences** (`scripts/evaluate_wishes.py --cases`):
  - The code that reads wishes is tagged `wishes-reader-v1`. The script refuses to run outside sentences unless `app/agent/wishes.py` matches that tag.
  - **The rules, set before any sentence is collected:**
    - People who aren't developers write the sentences.
    - Each sentence's expected reading is written down before any model sees it.
    - The run happens once, and the result is published as it comes. No fixes come in between, and none before job applications go out.
  - Each sentence is published only with its writer's agreement, and without their name.
  - **The result,** run on 2026-12-24: 2 of 10 read exactly (D-067).
- **A bug the demo recording found, fixed before the tag:**
  - **What happened:** the model copied the prompt's list of the week's dates into "not understood". The review then listed those dates under "Couldn't use", as if the person had written them. The checks applied to wishes, but not to that list.
  - **The fix:** anything shown back as the person's words must now be in their text. Otherwise it goes to the trace only.
  - **Re-measured:** on the developer's 18 sentences the scores are unchanged (`wishes-2026-12-10.json`); llama3.2:3b has one more stopped reading.
  - **Timing:** this happened before any outside sentence was collected. The tag is on the fixed code.
- **A planner gap the demo found, not fixed before v1.0:**
  - **What happened:** two clashing products, both every other evening and both first due on Friday 11 December, with "I'm away Saturday and Sunday. Keep Wednesday light." The serum took Friday, Monday and Thursday. `suggest_days` then had no full set of turns left for the toner, so it offered none. The question's only choice was to skip all 3 of the toner's turns, though Tuesday was free for one.
  - **Whose fault:** the code's, not the model's. The model followed every hint. `suggest_days` and the question's choices only offer every turn or none, so they never offer to place the turns that still fit.
  - **Why it isn't fixed now:** the fix changes the planner tools, so the planner evaluation above would no longer describe the code. It is the first thing to fix after applications go out, with the evaluation run again.
  - **The demo** uses "I'm away Sunday. Keep Wednesday light." For that week, the products alternate and one turn is skipped, the case the tools handle.
- **Rejected:**
  - **More planner weeks written by the developer:** they would add to the sample, but they wouldn't fix the doubt about who wrote the tests.
  - **Tuning on the outside sentences:** that would turn them into a second set the code fits, the problem this entry is about.
  - **Blog posts and publishing the models first:** worth doing only after applications go out. Posting 9 test weeks invites the small-sample criticism this entry tries to answer.

## D-064 — An MCP server for the ingredient checks: read-only, local, no one's data

- **Date / phase:** 2026-12-23 · after Phase 12 · **Accepted**
- **Why:** D-055 and D-063 showed that DewBetter's value is in its deterministic, cited checks, not in the planning agent. MCP lets other agents use those checks: Claude Code or Claude Desktop can check a label in a conversation. It also gives a concrete answer to how DewBetter treats an outside agent's permissions: the agent can ask the checks anything, and can change nothing.
- **What it exposes** (`backend/app/mcp_server/`, over stdio):
  - three tools: `check_ingredients`, `check_pair`, `lookup_ingredient`
  - one resource: `dewbetter://rules`
  - one prompt: `review_label`
- **How it's built:**
  - `checks.py` holds plain functions, testable without MCP. They reuse the scan's code: the splitter, the matcher, `personalized_flags` and the never-together rules.
  - Two small refactors let the API and the server share code, with the API's behaviour unchanged. An ingredient's detail moved from the `GET /ingredients/{id}` route into `app/ingredients/detail.py`. `analysis.py` gained `findings_within` (pairs inside one list) and `findings_between` (pairs across two).
  - `server.py` wraps the functions as tools. `backend/scripts/mcp_server.py` starts it, and `.mcp.json` in the repo root registers it for Claude Code.
  - The SDK is pinned: `mcp==2.4.1`.
- **What the two Claude Academy courses changed:**
  - *Introduction to Model Context Protocol:*
    - Tools are for the model, resources for the app, and prompts for the person. So the checks are tools Claude decides to call, the rules are a resource a person or app attaches, and "review a label" is a prompt the person picks.
    - Every argument has a description, and the prompt names the tool it expects Claude to call.
  - *Build an MCP server:*
    - **One tool per question a person would ask,** not one per internal function. Reading and changing data are never mixed; here nothing changes anything.
    - **Every argument is described and bounded,** with the API's limits: a list of at most 10,000 characters, 20 concerns, 100 names to avoid, and 200 characters a name.
    - **Only what Claude needs comes back:** small dicts, which arrive as structured content and as the same JSON in text. No internal IDs, rule codes or match scores.
    - **Errors are in DewBetter's words, with the next step** (`ToolError`). They never repeat an exception's text. A database failure says to start Postgres and run the migrations.
    - **Logs go to stderr only,** because on stdio, stdout carries the protocol.
    - **Annotations are hints the client may ignore,** so the read-only promise is kept by Postgres (below), not by `read_only_hint`.
    - **Claude Code doesn't take spaces in prompt arguments,** so `review_label` takes none. The person pastes the list after it.
    - **No secrets in `.mcp.json`:** the server reads `DATABASE_URL` from `backend/.env`, like the API.
- **Different from the plan:** the course runs slow synchronous work with `asyncio.to_thread` inside async tools. SDK 2.4.1 already runs a plain `def` tool in a worker thread (`mcp/server/mcpserver/utilities/func_metadata.py`), so the tools are plain functions. The matcher's first load, an index of 30,000 names, still doesn't block the server.
- **Read-only, enforced:** the server's connection sets `default_transaction_read_only=on`, so Postgres refuses any write from it. A test tries an insert. No tool takes an account, so the server never queries people's profiles, products, scans or plans. A skin profile passed to a tool is used for that call only, and isn't stored or logged.
- **Checked:** `backend/tests/mcp_server/` tests the checks directly, and the server through the SDK's own in-process client. That includes an audit that every tool is annotated read-only and every argument has a description and a limit. Before committing, a script with the SDK's stdio client started the server exactly as `.mcp.json` does.
- **Limits, honestly:**
  - It runs locally over stdio, for one person on their own machine.
  - It has no sign-in, because it holds no one's data and runs only as a child process of its client.
  - Results are information with cited sources, not medical advice. The server's instructions and tool descriptions say so.
- **Rejected:**
  - **Planner and calendar tools:** they would let an outside agent change someone's plan or write to their Google Calendar. The planner adds little over the rules (D-055), and the calendar is written only after the person approves the week (D-054).
  - **HTTP with OAuth:** needed for a hosted server that many people reach. Nothing here is hosted, and a local stdio server started by its own user needs no sign-in.
  - **Tools over a signed-in person's saved products, scans and plans:** they would need sign-in, per-person access and an audit trail. The checks are useful without them, with the profile passed in.
  - **Tools that call a model,** such as OCR cleanup or reading wishes: the calling agent is already a model, and DewBetter's part is the deterministic checks. They would also need Ollama running.
  - **SDK v1's `FastMCP`:** the introductory course uses it, but v2 is current and renamed it `MCPServer`. Starting on v1 would mean starting on an old API.
  - **The MCP Inspector in CI:** it's a web page for calling a server by hand, and `npx` downloads it. The tests check the same things through the SDK's client. `make mcp-inspect` is there for trying it by hand.

## D-065 — The planner's trace text is encrypted at rest

- **Date / phase:** 2026-12-23 · after Phase 12 · **Accepted**
- **The gap:** D-062 encrypted the wishes and what was read from them (`plans.wishes`, `plans.wishes_read`). But the trace kept a plain-text copy in `plan_steps.text`:
  - the wishes step saves the model's reply, and every wish in it quotes the person's words
  - the note after it lists the words the model couldn't use
  - without the planning model, the note shows the whole text as not used

  So a copy of the database showed what D-062 meant to protect. It was found while answering an interviewer's question about auditability. Only the development database held plans, from tests and the demo.
- **Decision:** `plan_steps.text` is an encrypted column like the others, with the same CHECK that refuses plain text. It's on the key-rotation list (`ENCRYPTED_COLUMNS`). A hand-written migration encrypts the steps already stored, then adds the check; its downgrade decrypts them.
- **Why the whole column, not just the wishes steps:** one rule is easier to keep. A future step that quotes the person can't slip through, and the database refuses any plain value, so a forgotten case fails loudly instead of leaking.
- **What it costs:** the trace text can't be searched in SQL, and nothing did. Reading a trace decrypts up to about 100 short values, well under a millisecond each.
- **Not encrypted:** the steps' tool arguments and results (`arguments`, `result`). The planning agent never sees the person's words, only labels that code writes, like "Away Tuesday: no sessions then". Those labels say what the plan itself already shows in `plan_sessions`, which isn't encrypted either.
- **Checked:**
  - an API test reads the wishes step as written while every stored value starts with Fernet's prefix and holds none of the words
  - the database refuses a plain step (`test_the_database_refuses_plain_text_in_encrypted_columns`)
  - a migration test writes a plain step at the revision before, upgrades, checks it's encrypted, then downgrades and gets the words back
  - in the dev database all 49 stored steps were encrypted and all read back
- **Rejected:**
  - **Leaving the model's reply out of the trace:** the trace is the record of what the model said (D-054). Without the reply, a wrong reading couldn't be explained afterwards.
  - **A second, encrypted column for sensitive steps only:** each new step would have to choose the right column, and a wrong choice would be silent.
  - **Logging the gap and fixing it later:** the fix is small, and the claim that the person's words are encrypted was already in `docs/security.md`.

## D-066 — An AI quality gate in CI: the real model on both test sets, and prompts broken on purpose

- **Date / phase:** 2026-12-24 · after Phase 12 · **Accepted**
- **Why:** CI's tests (D-061) give the agent a scripted fake model, so they check the code around the model, not the model's answers. The evaluation scripts (D-055, D-062, D-063) ran the real model, but only by hand on the Mac. So a worse prompt, tool description or model setting could merge with CI green.
- **What runs** (`.github/workflows/ai-quality.yml`, `backend/evals/`):
  - **When:** on a pull request or a push to `main` that changes `backend/app/agent/`, `backend/evals/`, the settings, the packages or the workflow. Not on every push: the planner's job takes 27 to 53 minutes on CPU.
  - **Where:** GitHub's free Linux runners (the repository is public), with Ollama 0.40.18 as a service container and qwen2.5:7b pulled at the start, which takes about 20 seconds.
  - **What:** the 18 wish sentences and the 9 test weeks, moved unchanged out of the two evaluation scripts into `backend/evals/` so that the scripts and the gate share them. The scripts behave as before.
  - **No secrets, database or Google:** both test sets run in memory, as the scripts do.
  - **Runtime, measured:** the wishes jobs take 4 to 7 minutes and the planner's 27 to 53, in parallel. The slowest broken prompt took 72 minutes, well inside the jobs' 3-hour limit.
- **The rules** (`evals/rules.py`):
  - **Wishes:**
    - **No invented wish, ever.** It is the error D-062 exists to stop: the plan would follow something the person never asked for.
    - **Sentences read exactly: at least the baseline's.**
    - **Readings stopped by the app's checks: at most the baseline's.** Added after the first mutant run (below). The checks keep a guessing model's wishes out of the plan, so the person's result can look perfect while the model got worse. This rule notices.
  - **Planner:**
    - **Weeks finished: at least the baseline's.**
    - **Questions and turns left out: at most the baseline's, counted on the weeks finished both in the baseline and in this run.** A week that isn't finished has no questions or turns to count. With totals, losing a week lowered both numbers, which could hide another week getting worse. So the baseline keeps each week's outcome (`per_week`), and a baseline for other test weeks refuses to run.
  - **Tolerances:** the planner may leave out 1 more turn than the baseline; every other number must be as good. Both come from measuring harmless edits (below), not from a guess.
  - **Reported, not compared:** time, model replies and refused calls. Time depends on the machine. Replies and refused calls are how the model got there, and the rules already compare what the person gets.
  - **Exit status:** 0 passed, 1 a rule broke, 2 the gate couldn't run (no Ollama, no model, or no baseline for this model and these weeks). The baseline is checked before the run, so a run that can't be compared stops at once.
- **The same model gave different plans on different runners, and every job now runs the same CPU code:**
  - **Found when** the planner's baseline was recorded again on unchanged code: it left out 13 turns, not 14. Week 1 left out 1 turn instead of 2.
  - **Why:** GitHub's runners are a mix of machines; some have AVX-512, others only AVX2. Ollama 0.40.18 carries several builds of llama.cpp's CPU code and loads the best one the processor supports: `zen4` with AVX-512, `haswell` with AVX2 only. The jobs' logs showed the two runs on different builds. The builds round differently, so even at temperature 0 the model can pick a different word, and the plan follows from there.
  - **Fix:** Ollama has no setting to choose the CPU build (`OLLAMA_LLM_LIBRARY` only chooses among GPU libraries in this version). So `.github/actions/start-model` deletes every CPU build but `haswell` inside the Ollama container before the model loads. It then reads llama.cpp's `system_info` line and fails the job if AVX-512 code is in use. `haswell` because every runner has AVX2, and not every one has AVX-512. Each report also records the processor it ran on (`cpu`).
  - **Checked:** after the fix, unchanged code ran 5 times for each test set, on 4 processor models: Intel Xeon Platinum 8573C, Intel Xeon 6975P-C, and AMD EPYC 9V45 and 9V74. Every run gave the same result, week by week (`docs/benchmarks/ai-gate-2026-12-24.json`).
  - **What it costs:** AVX2 code is slower. The planner's job took 18 to 26 minutes on AVX-512 and takes 27 to 53 now.
- **The baseline** (`backend/evals/baseline.json`) **is recorded on GitHub's runners, not the Mac:**
  - On the M5 (Metal) the planner asks 6 questions and leaves out 12 turns, the D-055 numbers. On the runners' AVX2 code it asks 7 and leaves out 13 (14 on AVX-512 code). All 9 weeks finish everywhere.
  - The wishes are the same on all three: 18 of 18 exact, 0 invented, 4 stopped by the checks. Their baseline was recorded on AVX-512 code before the fix, and all 5 runs on AVX2 code matched it, so it stands.
  - **When a change makes the AI better,** the baseline is recorded again from the Actions tab (`write_baseline`) and committed with the change, so the gain can't be lost later without the gate failing.
- **Does the gate catch a worse prompt?** `evals/mutants.py` holds 10 deliberate breaks and 7 controls:
  - **How:** each one changes the prompt or tool descriptions in memory with `unittest.mock.patch`, never in a file. So `app/agent/wishes.py` stays identical to the tag `wishes-reader-v1`, and the one-time test on other people's sentences (D-063) can still run.
  - **No silent no-ops:** each break checks that the text it changes still exists, so a later prompt edit can't turn it into a change that does nothing.
  - **Controls:** harmless edits, whitespace only: an empty line in four different places, and a newline at the end of each prompt. The most any control moves a compared number the wrong way becomes that number's tolerance. So every harmless edit passes, and the tolerance is measured, not chosen. `python -m evals.mutants --tally` prints this spread and judges every report again against the committed baseline, so changing a tolerance needs no new run.
  - **First run, on the Mac:** it caught 8 of 10, and both controls it had then passed. Of the two misses:
    - **`wishes_guess_more` was a gap in the gate.** Told to guess wishes the person probably has, the model guessed 7 across 3 sentences. The app's checks stopped all of them, so nothing was invented and every sentence still read exactly. Readings stopped went from 4 to 11, and that number wasn't compared. It is now, and the rule catches this break.
    - **`wishes_own_words` changed nothing.** Asked for its own words instead of the person's, the model gave exactly the same 18 readings as with the real prompt. No gate can catch a change that doesn't change the output.
  - **First run in CI** (2026-12-23, AVX-512 code, totals, one control per test set): it caught 6 of 10, but the planner's control failed. With one extra empty line, the planner ran out of its 40 replies on the six-product week and didn't finish it. Two changes came from this: the comparison on weeks finished in both, and more controls, so that the tolerance comes from several harmless edits, not one.
  - **In CI after the fix** (2026-12-24, all on AVX2 code, `docs/benchmarks/ai-gate-2026-12-24.json`):
    - **Controls:** the 3 wishes controls gave the same 18 readings. Of the 4 planner controls, one left out 1 more turn on week 1. The other 3 did better on the six-product week: 2 questions and 2 turns left out, against 3 and 4. No control lost a week or asked more questions. So the planner's turns left out get a tolerance of 1, and everything else 0.
    - **It caught 6 of 10, and all 7 controls passed:**
      - `planner_text_calls_allowed` lost 2 weeks
      - `planner_no_next_list` lost the six-product week
      - `planner_no_ask_step` lost "busy, but free nearby"
      - `wishes_no_example` invented 7 wishes and read 16 of 18 exactly
      - `wishes_no_kind_definitions` invented 1 and read 16 of 18 exactly
      - `wishes_guess_more` had 16 readings stopped by the checks, against 4
    - **Every lost week, in both CI runs, used up its 40 replies without a finished plan.**
    - **The 4 misses:**
      - **`planner_no_busy_step` and `planner_no_steps`:** their only change on the 9 weeks was week 1 leaving out 2 turns instead of 1, the same change one empty line made. On these weeks the prompt's numbered steps barely matter. The tools' `next` lists and the rules carry the plan, as D-055 designed. A gate can't tell these breaks from whitespace without a test week where a step changes the plan.
      - **`planner_blank_tool_descriptions`:** week 1 left out 1 more turn, and the six-product week did better. On AVX-512 code it lost the "two routines, no calendar" week and was caught; on AVX2 code it finished every week. So catching it depended on the processor.
      - **`wishes_own_words`:** the same 18 readings, as on the Mac.
    - **With no tolerance** it would have caught 8 of 10 but failed 1 of the 7 harmless edits. A gate that fails on whitespace gets ignored, so 6 of 10 with every control passing is the number that counts.
- **Limits, honestly:**
  - **The test sets are small, and the developer wrote them,** like the broken prompts. A catch rate says how the gate does against breaks someone thought of, not against every way a prompt can get worse.
  - **The planner's weeks are thin where the prompt matters.** Two of the misses changed the prompt's steps and nothing measurable followed. Weeks that need each step would make those breaks visible.
  - **The tolerance comes from 4 harmless edits on the planner.** Another may move a number further. If a harmless change fails the gate, the tally shows by how much; the tolerance is raised and the reason recorded here. A break that costs exactly 1 turn passes.
  - **It compares with a baseline.** It finds the AI getting worse, not whether the baseline is good. D-055 and D-063 say how good it is.
  - **Temperature 0 follows one path.** A change can pass here and still do worse when sampled; D-063's sampled runs are the check for that, run by hand.
  - **What it doesn't measure, it can't protect,** for example the wording of a plan's questions.
- **Rejected:**
  - **A self-hosted runner on the Mac,** which would be faster with Metal: on a public repository, a pull request from a fork could run its code on it.
  - **qwen2.5:3b in CI because it's faster:** it would test a model the app doesn't ship.
  - **A baseline recorded on the Mac:** the planner's numbers differ on CPU (above), so the gate would fail on unchanged code.
  - **The AVX-512 build for every job,** which is faster: not every runner has AVX-512, so some jobs would fail or need retrying.
  - **A baseline for each CPU build:** which one applied would depend on the machine a job happened to get, and every baseline would be recorded twice.
  - **A tolerance wide enough to cover both CPU builds:** the processor's noise would use up the room meant for harmless edits. Running one build removed the noise instead.
  - **Running on every push:** most pushes don't touch the AI, and the planner takes up to an hour.
  - **An LLM judge:** every number compared is exact, counted by code. A judge would add its own noise and need a bigger model.
  - **Caching the model with `actions/cache`:** pulling it takes about 20 seconds, and a 4.7 GB cache would push the other jobs' caches out of the repository's 10 GB.
  - **Tolerances set before measuring:** they would hide real changes or fail on noise. They come from the controls instead.

## D-067 — Other people's wish sentences, run once: 2 of 10 read exactly

- **Date / phase:** 2026-12-24 · after Phase 12 · **Accepted**
- **What was run:** the test D-063 set up, under the rules it set before any sentence was collected.
  - **The writers:** 10 people who aren't developers each wrote one sentence. They were given the same week and products as the developer's 18 sentences: Monday 7 to Sunday 13 December, with Vitamin C, Night serum, AHA toner, Barrier cream and Sunscreen.
  - **What they were told:** what the box is for, but no example sentences. The app's own example is almost word for word in the developer's set, so showing it would have brought those sentences back.
  - **Consent:** each writer agreed to publication without their name. Only the sentences are published.
  - **The answer key:** the developer wrote down each sentence's expected reading before any of the three models read it (`docs/benchmarks/wishes-outside.json`). Six sentences could reasonably be read two ways, and one reading was chosen for each, listed below, so anyone can score them another way.
  - **The run:** once, on 2026-12-24, with `app/agent/wishes.py` exactly as tagged `wishes-reader-v1` (the script checks), on all three models. The result is published as it came (`docs/benchmarks/wishes-outside-2026-12-24.json`).
- **Result** (20 expected wishes in all, counting each day separately):

  | Model | Sentences read exactly | Wishes missed | Wishes invented, past the checks | Stopped by the checks |
  |---|---|---|---|---|
  | **qwen2.5:7b** | **2 of 10** | 8 of 20 | 13 | 12 |
  | qwen2.5:3b | 3 of 10 | 13 of 20 | 21 | 14 |
  | llama3.2:3b | 2 of 10 | 17 of 20 | 11 | 35 |

  On the developer's 18 sentences the same reader scored 18 of 18 with none invented (D-062).
- **The judgment calls in the key** (the chosen reading first):
  1. sleeping over at a friend's on Thursday, bringing products: not away (or away Thursday)
  2. "skip the aha this week": the toner off all 7 days (or only its own days, Monday and Thursday)
  3. a trip Friday to Sunday, "friday night might be too tired": away Friday to Sunday and Friday light (or light Friday to Sunday)
  4. a date Friday night, "no aha … before then. can i do my aha earlier in the week?": the toner off Thursday (or Monday to Thursday, or nothing)
  5. "move my night serum to tuesday thursday saturday": nothing, since the app can't move a product (or the serum off the other four days)
  6. two nights at a boyfriend's with "just the essentials": Wednesday and Thursday light (or away)
- **qwen2.5:7b, sentence by sentence:**
  - **Right, or the same plan (4):** two were exact. Two missed only on the key's strictness and would give the same plan:
    - It kept the toner off Monday to Friday instead of all week. The toner is never due at the weekend.
    - It left out "Friday light" on a Friday she is away.
  - **The other reading of a judgment call (1):** the two nights at a boyfriend's came out as away, not light.
  - **Wrong (4):**
    - **"make saturday and sunday night as simple as possible but dont remove anything important":** it kept the night serum off both days. The product check let this through, because "sunday **night**" shares a word with "**Night** serum".
    - **"going to the beach on tuesday and saturday … pls make sure i dont forget sunscreen":** it marked both days away. Away days get no sessions, so the plan would drop the sunscreen she asked for.
    - **"can we move my night serum to tuesday thursday saturday instead?":** it kept the serum off exactly those three days. It also made Monday and Thursday light, from "monday and thursday are fine for aha".
    - **The date night:** the check dropped the toner wish, because its words ("no aha … before then") name no day; Friday is in another part of the sentence.
  - **Partly wrong (1):** "monday night im going out so i'll probably do my skincare earlier" became Monday light, and the sleepover became away Thursday, the other reading.
- **What it shows:**
  - **The checks stop words the person didn't write, not wrong readings of words they did.** They confirm that a quote is in the text and names a day or a product. They can't tell whether the kind or the days are right. "Invented 0" on the developer's sentences was a property of those sentences, not a guarantee.
  - **The product check is too loose:** any word of 3 letters or more from a product's name counts, so "night" names Night serum.
  - **The day check can drop a real wish** when the day is in another part of the sentence.
  - **People asked for much that the four kinds can't hold:** reminders (4 of 10), moving a product to other days (3), what to pack, doing skincare earlier, alternating two products. The developer's sentences made the four kinds look like enough.
  - **The smaller models did worse overall.** qwen2.5:3b read one more sentence exactly but missed 13 wishes and invented 21; it read "skip the aha this week" as away all week.
- **What changes now: the claims, not the code.** The README and walkthrough say what this test found. As D-063 decided, no fix comes before job applications go out.
- **Next, after that:**
  - **Fixes:** a stricter product check, a way to move a product to other days, and a reader that doesn't treat "out all day" as away.
  - **These 10 sentences then become ones the code was fixed against,** like the developer's 18. Measuring the fixes needs new sentences from other people, under the same rules.
- **Rejected:**
  - **Scoring again with the other readings as the headline:** the key was set before the run so that it couldn't be fitted to the answers afterwards. Each sentence's reading is published, so anyone can score it their own way.
  - **Running again, or fixing first, before publishing:** the rule was one run, published as it came.
  - **Leaving out sentences that ask for things the app doesn't do:** real people wrote them, and finding nothing to plan around is an answer the reader has to give.
  - **Adding the sentences to the AI quality gate now** (D-066): every later change would be measured against these 10, which would make them a second set the code is fitted to. They can join the gate once new outside sentences exist to measure the fixes.

## D-068 — Fixing the wish reader now, with the fixes chosen before the new sentences were read

- **Date / phase:** 2026-12-24 · after Phase 12 · **Accepted**
- **Changes D-063's timing.** D-063 held every fix until job applications go out. The developer chose to fix now instead: "2 of 10, then a fresh measure after the fixes" says more than the 2 of 10 alone. The rest of D-063 still holds: other people's sentences, an answer key written before any model reads them, one run on frozen code, published as it comes.
- **The fixes, chosen from D-067 before any of the new sentences were read, and no others:**
  1. **The product check ignores day and time words in a product's name.** "night" no longer names Night serum, so "sunday night" can't become a serum wish. "the serum" still names it.
  2. **"Away" means no skincare at all.** The model is told that if the person will still use some products that day, it isn't away. The wording comes from the first 10 sentences only: the beach, a day out and a night elsewhere with products.
  3. **A day named elsewhere in the same sentence counts.** A day wish's words still have to quote the person, but the day may be anywhere in the sentence they come from, as in "tues and wed so i'll be up late, super simple those nights".
  4. **A new kind: a product only on some days** ("move my night serum to tuesday thursday saturday"). The model reads the days the person named; code keeps the product off the plan's other days, so the planner needs nothing new.
- **What was measured as each fix went in:** the developer's 18 sentences and the first 10 from other people, now one set of 28 (`evals/sentences.py`). Those 10 are a set the code is fixed against from here on, as D-067 said they would be. The AI quality gate (D-066) runs all 28.
- **The fair measure:** 20 new sentences from other people. The rule for them is that their writers didn't write or see the first 10. They arrived before the fixes were written, so the fix list above was set first, and the answer key was written before any code changed. The test runs once, on the reader tagged `wishes-reader-v2`, and is published as it comes.
- **What happened to each fix,** measured with qwen2.5:7b on the Mac, on the 28 seen sentences. The developer's 18 stayed at 18 of 18 with none invented throughout. On the first 10:

  | Reader | Read exactly | Missed (of 24) | Invented | Kept? |
  |---|---|---|---|---|
  | v1, as published | 2 | 12 | 13 | |
  | + fix 1, the product check | 2 | 12 | 11 | yes |
  | + fix 2, "away" means no skincare at all | 3 | 10 | 9 | yes |
  | fix 2 in plainer words instead | 3 | 8 | 13 | no: more invented, the worse error |
  | + fix 4, a product only on some days | 1 | 7 | 20 | no |

  (24 expected, not 20, because "move my night serum to tuesday thursday saturday" now expects the serum kept off the other four days, which fix 4 would have allowed.)
  - **Fix 2 mostly didn't hit its targets.** The beach days and two nights at a boyfriend's were still read as away. Its gains were side effects: "make saturday and sunday night as simple as possible" became light days. A change to the prompt moves readings far from what it aimed at.
  - **Fix 3 was dropped before it was measured.** An existing test failed: in "no retinol on Monday, barrier cream in the morning, away next week…", "away next week" became away days, because "Monday" is in the same sentence. A looser day check lets back in the invented wishes the checks exist to stop. As written, it also wouldn't have reached the case it was meant for: there, the days are in the sentence before.
  - **Fix 4 was dropped after measuring.** The model used the new kind for things that weren't moves. "make sure sunscreen is included" on Sunday became sunscreen only on Sunday, which keeps it off the other six days. "move my monday aha to sunday night" became the toner only on Sunday, which drops Thursday's turn too. One wrong reading of this kind removes a product from most of the week.
  - **The other models, v1 to v2:** qwen2.5:3b went from 15 to 14 of the developer's 18, and now invents 3 there; llama3.2:3b went from 14 to 13. The fixes help the shipped model a little and the smaller ones not at all.
- **The gate's rule on invented wishes changed** (`evals/rules.py`). "No invented wish, ever" can't pass on the first 10, where the reader still invents. It now holds for the developer's 18. Across all 28, a run may invent no more wishes than the baseline did. The baseline, recorded in CI from the v2 reader, reads 21 of 28 exactly and invents 17 wishes, none on the developer's 18. On the Mac the same reader invents 9: CI's processor gives different readings on 3 of the first 10.

## D-069 — The second outside test: v2 read 10 of 20, v1 8 of 20

- **Date / phase:** 2026-12-25 · after Phase 12 · **Accepted**
- **What was run:** the fair measure D-068 set up.
  - **The writers:** 20 people who didn't write or see the first 10, one sentence each, for the same week and products. Each agreed to publication without their name.
  - **The answer key** was written before any model read the sentences, and committed before either run (`docs/benchmarks/wishes-outside-round-2.json`). Nine sentences could reasonably be read two ways; one reading was chosen for each, listed below.
  - **Both readers, once each, on 2026-12-25** (Mac M5, Ollama 0.40.18): v2 as tagged `wishes-reader-v2`, and v1 as tagged `wishes-reader-v1`, run from `main`. Running v1 too wasn't in D-068's plan. It was added before the run, so the change between readers is measured on the same sentences: comparing with the first test would mix the fixes with different sentences.
- **Result** (33 expected wishes, counting each day separately):

  | Model | v1: read exactly | v2: read exactly | Missed, v1 → v2 | Invented, v1 → v2 | Stopped by the checks, v1 → v2 |
  |---|---|---|---|---|---|
  | **qwen2.5:7b** | **8 of 20** | **10 of 20** | 29 → 29 | 22 → 21 | 25 → 26 |
  | qwen2.5:3b | 9 of 20 | 5 of 20 | 31 → 32 | 10 → 40 | 31 → 20 |
  | llama3.2:3b | 8 of 20 | 7 of 20 | 32 → 32 | 16 → 21 | 96 → 86 |

- **The judgment calls in the key** (the chosen reading first): the wedding, Friday light (or nothing, or Friday and Saturday light); outdoor work with "maybe skip aha if its not a good idea", nothing (or the toner off Monday, Wednesday and Friday); an overnight flight, nothing (or away Thursday); a house party, nothing (or Saturday light); camping with a smaller routine, Friday to Sunday light (or away); relatives staying and rushed mornings, nothing (or light all week); a day trip on Sunday, nothing (or Sunday light); a damaged barrier, the toner and Vitamin C off all week (or also light all week); office events, Wednesday and Thursday light, the nights before (or nothing).
- **qwen2.5:7b, v1 against v2:**
  - **v2 got two more right, and one more wrong in a new way.** v1 read the overnight flight as away Thursday, and "spontaneous trip … make sure i dont forget sunscreen" on Sunday as the sunscreen kept off Sunday. v2 read nothing in both, as the key says. But v2 read "attending a wedding saturday" as away Saturday, where v1 read nothing; both were wrong there, as the key expects Friday light. It also read the outdoor workdays as light instead of away, still wrong, but no longer a day with no sessions and no sunscreen.
  - **Both missed the same wishes, mostly because of the day check.** In "wanna take it easy this week. can we pause aha and maybe vitamin c too?" and "feeling a bit sick this week … can u make it low effort", the words the model quoted for the wish named no day, so the checks dropped it. "this week" was elsewhere in the message. That is 21 of the 29 missed days.
  - **Both read activities on named days as away:** swimming on Monday, Wednesday and Friday evenings, and camping from Friday to Sunday, so those days would get no sessions.
  - **Both misread routines and vague requests:** "aha monday and thursday, night serum every other night starting monday … dont move anything" became products kept off days, in v2 the toner off exactly its own two days. "running at 6am every day this week" became five light days.
- **What it shows:**
  - **No measurable gain on sentences no one had tuned against:** 2 more of 20 read exactly and 1 fewer invented wish (22 → 21). Two sentences in 20 could be chance. Both gains were on sentences that ask for nothing the app can act on; on the 9 that hold a wish, each reader read 2 exactly. The fixes were aimed at invented wishes, and most errors here are misses.
  - **The two rounds' exact rates can't be compared:** 11 of these 20 sentences have nothing the app can act on, where reading nothing is right, against 3 of the first 10. The fair comparison is v1 against v2 on the same 20.
  - **The day check is now the biggest cause of misses,** and loosening it is the trade-off fix 3 ran into: the check stops invented days by insisting the quote names one.
  - **The prompt change hurt the smaller models,** qwen2.5:3b most (invented 10 → 40). The app uses qwen2.5:7b.
- **Decision:** ship v2. For qwen2.5:7b it is no worse on any set measured: 18 of 18 on the developer's sentences, 3 of 10 against 2 on the first outside set (tuned against), 10 of 20 against 8 on the second (within chance). Fix 1 also closes a real loophole, shown by a test: a product named only by a time word like "night".
- **Next:** these 20 sentences are now seen too. The next fixes would be a day check that can look one sentence back without letting "away next week" through, telling activities on a day apart from being away, and not turning a restated routine into days kept off. Measuring them fairly needs new sentences from new people again.
- **Rejected:**
  - **Running either reader again, or changing the key after seeing the answers:** one run each, published as it came.
  - **Running only v2:** the change from the first test would then mix the fixes with easier or harder sentences.
  - **Keeping "no invented wish, ever" across all 28 sentences:** it can't pass on the sentences other people wrote, so the gate would always fail and be ignored.

## D-070 — Three held-out controls, to test the gate's tolerance on harmless edits it wasn't set from

- **Date / phase:** 2026-12-25 · after Phase 12 · **Accepted**
- **The problem:** the gate's tolerances are the most any of the 7 controls moved each number (D-066). So those 7 pass by design, and "it passed all 7 harmless edits" says nothing about harmless edits in general.
- **The change:** 3 more controls in `evals/mutants.py`, marked `held_out`, written after the tolerance was set. The tally reports them on their own line, and `controls_moved` leaves them out, so they never set a tolerance.
  - **Planner:** a space at the end of the prompt's first line; two spaces between the sentences of step 4.
  - **Wishes:** two spaces before "Put anything else they asked for".
  - **Different kinds of edit from the 7:** those add an empty line or a newline at the end. These add a space inside a line.
  - **Two of the three are on the planner,** because that's where harmless edits moved numbers before; the wishes controls moved none.
- **The rule, fixed before the run:**
  1. The 7 controls set the tolerance, as before. If any of them moves a number further than `evals/baseline.json` allows, the tolerance is raised to that first. This run is also the first on the v2 prompt and the 28 sentences.
  2. The 3 held-out controls are then judged against that tolerance, and the result is published as it comes.
  3. A held-out control that fails doesn't widen the tolerance. Widening it would turn that control into one more tuning control, and the gate would have false alarms on some harmless edits, which is the finding.
- **What it can show:** 3 of 3 passing means the tolerance isn't fitted only to its own 7 edits. It doesn't mean no harmless edit can fail: 3 is few, and all are whitespace.
- **Rejected:**
  - **Counting the 7 controls as evidence:** they set the tolerance, so they pass by construction.
  - **Rewording as a control,** such as a synonym: a reworded prompt can really change what the model does, so the gate failing it wouldn't be a false alarm.
  - **Raising the tolerance if a held-out control fails:** see rule 3.
- **Outcome** (2026-12-25, GitHub's CPU runners on AVX2 code). Run 51773385538 had the 7 original controls on the v2 prompts; run 51780332912 had all 10. The 17 reports the two runs share were identical, across 5 processor models.
  - **Rule 1: the wishes controls now move the numbers.**
    - On the v2 prompt and 28 sentences, the 3 original wishes controls read up to 1 sentence fewer exactly and had up to 6 more readings stopped. On the 18 sentences alone, they had moved nothing (D-066).
    - Every change was on the 10 sentences from other people; the developer's 18 read the same under every control.
    - The wishes tolerance is now 1 fewer exact and 6 more stopped; invented stays at 0. It was committed before the held-out controls were judged. The planner's controls moved only turns left out, by 1, as before.
  - **Rule 2: the held-out controls passed 1 of 3.**
    - **The wishes one passed:** 20 of 28 exact and 15 stopped, inside the new tolerance.
    - **Both planner ones failed.** With one more space, the planner used up its 40 replies on the six-product week without a finished plan. Unchanged code finishes that week in 21 replies, and the original controls finished it in 21 to 26, on the same processor model.
  - **Rule 3: no tolerance changed because of them.** Allowing 1 unfinished week would have passed both. It would also have passed `planner_no_ask_step` and `planner_no_next_list`, which fail the same way. D-066's limits said a harmless change that fails would raise the tolerance; for the planner that now costs 2 of its 3 catches, so this entry replaces that line.
  - **The broken prompts, judged with the new tolerance: caught 7 of 10.** All 4 wishes breaks: `wishes_own_words`, missed on the 18 sentences, now changes readings on the outside ones. And the same 3 of 6 planner breaks as in D-066.
  - **What it shows:**
    - **On the planner, the gate can't tell a harmless edit from these breaks.** Both lose one week the same way. The gate reported a real failure: the planner didn't finish that week. But the change that caused it means nothing.
    - **The six-product week sits on an edge.** D-063's sampled runs failed only on the two busiest weeks, and D-066's first CI run lost this week to one empty line. At temperature 0, a space changes the path the model takes, and on this week some paths don't end within 40 replies.
    - **"Passed all 7 harmless edits" is true only because those 7 set the tolerance.** On harmless edits it wasn't set from, the planner part of the gate failed 2 of 2. A pull request that changes the planner's prompt can fail the gate for no real reason.
  - **Next, not done here:** each way to make the planner part less brittle has a cost.
    - **Run each week under several harmless variants of the prompt and compare finish rates:** several times the CI time.
    - **Give the gate more replies than the app:** it would then test a setting the app doesn't ship.
    - **Make the six-product week finish with fewer replies:** a change to the planner itself, to be measured on its own.

## D-071 — A public demo: the ingredient check only, on one Oracle Always Free Arm server

- **Date / phase:** 2026-12-26 · after Phase 12 · **Accepted.** Its server is replaced by D-073: a free 1 GB Micro, without the model.
- **The need:** a link to send with job applications that strangers can use without an account. Working and honest matter more than size. The budget is $0: nothing that can bill, including trials that turn into paid plans.
- **What it does, and nothing else:**
  - A web page: upload a label photo, paste a list, or try a sample photo, optionally with a skin profile, and see the flags with their sources. It says which reader read the label: the fine-tuned model, or the splitter and why.
  - Later, after the page is approved: a Telegram bot that does the same check.
  - No accounts, saved products, planner, Google Calendar or MCP. The existing API isn't exposed.
- **How it's built:** a separate small FastAPI app, `backend/app/demo/`, that reuses `prepare_image`, `extract_text`, `clean_ocr_text` and the MCP server's checks. The matching, rules and planner aren't copied or changed.
  - **A pasted list** goes to `check_ingredients`, which splits it.
  - **The model's list** goes to `check_names`, the same check for a list that's already split, as the app's own scans do. The plan was to join it with commas and let `check_ingredients` split it again. A check of all 30,384 CosIng names found 62 that come apart that way, such as `N,N-DIMETHYL-P-PHENYLENEDIAMINE`. So `check_ingredients` now splits, then calls `check_names`.
- **Where it runs:** one Oracle Cloud Always Free Arm server (VM.Standard.A1.Flex), with Docker Compose running the app, Postgres 17 with the CosIng data, Ollama with `dewbetter-cleanup:q8_0`, and Caddy for HTTPS.
  - **Oracle's limits,** read on 2026-12-26 from its Always Free Resources page: 2 OCPUs and 12 GB of A1 in total; 200 GB of boot and block volumes; Always Free servers only in the home region; 10 TB a month outbound. A tenancy over the A1 limit has its A1 servers disabled, then deleted after 30 days.
  - **Every image has an arm64 build:** `postgres:17`, `ollama/ollama:0.40.18`, `caddy:2`, `python:3.12-slim-bookworm`.
  - **Size: 2 OCPUs and 6 GB.** Memory measured on the M5: the model 594 MB loaded, the app with its matcher 240 MB at peak, Tesseract 55 MB during a scan. With Postgres, Caddy and the system, about 2 GB in all, to be measured on the server.
  - **Why 2 OCPUs:** the model runs on the CPU there, and on 1 it would often miss its 20-second timeout.
  - **Why 6 GB, not 12: Oracle's idle rule.** Oracle may reclaim a server if, over 7 days, its 95th-percentile CPU, its network and (A1 only) its memory are all under 20%. A demo's CPU and network will almost always be under 20%, so memory decides. About 2 GB is 17% of 12 GB, so the server would count as idle, and 33% of 6 GB, so it wouldn't. The model stays loaded, which also keeps the first scan fast. How Oracle measures memory isn't documented, so its own metric is checked after a few days. A tested one-command rebuild is kept either way.
- **Staying at $0:** only resources the console marks Always Free-eligible; the account is never upgraded to Pay As You Go. HTTPS certificates come from Let's Encrypt through Caddy, and Telegram's bot API is free.
- **Safety:**
  - The app's database role can only SELECT on `ingredients` and `ingredient_interactions`.
  - Photos, ingredient text, profiles and Telegram messages are never stored or logged, and the page and the bot say so.
  - Rate limits per visitor and overall, one model call at a time, the existing timeout and upload limits. When the model is busy, the splitter answers and the page says so.
  - Only ports 80, 443 and SSH are open, and SSH takes keys only. Postgres and Ollama are on an internal network.
  - Secrets live only in an env file on the server.
- **`APP_ENV=demo`:** the shared settings refuse to start outside dev and test without a JWT signing secret and encryption keys, which protect accounts and stored notes. The demo has neither, so `demo` is an environment where those two aren't required, and the full API refuses to start in it.
- **Rejected:**
  - **Exposing the existing API, or a cut-down copy of it:** accounts and stored data that the demo doesn't need, and a bigger attack surface.
  - **12 GB of memory:** by Oracle's rule, normal use would look idle.
  - **Generating load to stay above the idle thresholds:** it works against the rule's purpose. Rebuilding is the answer if the server is reclaimed.
  - **Render:** its servers asked for a card.
  - **Vercel as the first choice:** no Tesseract and no long-running Ollama in its functions. It stays plan B, with pasted lists and the splitter only, if Oracle refuses the card or has no capacity.
  - **Running the demo as `APP_ENV=dev`:** it would look like a development server, and allow things a deployment shouldn't.
  - **A bot in its own process:** it would load a second matcher and could call the model while the page does. In the demo app's process it shares the limits, the one-at-a-time model and the read-only role.
  - **A bot webhook:** it needs an inbound route. Long polling needs none.
- **Built so far (2026-12-27), run in Docker on the Mac; the server isn't created yet:**
  - **The page:** Jinja2 templates, which escape everything by default (Jinja2 3.1.6 added). It works without its small script, which adds the tabs, checks a photo's size before upload and shows that it's checking. The page loads nothing from other sites.
  - **Limits:** per visitor, 60 requests, 10 checks and 5 photo checks a minute; for everyone together, 120 checks and 20 photo checks a minute. A visitor's own limits are counted first, so their refused retries can't use up everyone else's.
  - **Health:** `/health` checks AQUA, RETINOL, GLYCOLIC ACID and expects 3 recognised and 1 never-together pair, so it goes through the matcher, the rules and the database. Otherwise it answers 503 and says which part failed.
  - **Sample photo:** Open Beauty Facts product 1636088559001999, credited on the page as CC BY-SA, with an importer's sticker covered because it showed part of a name (`backend/app/demo/SAMPLE_PHOTO.md`). All 60 evaluation photos were run through the demo's check in its container. This was the one the model read in full that shows a flag with no profile.
  - **Compose:** Postgres and Ollama on a network with no route out; the app on a read-only filesystem with `/tmp` in memory. A one-off `setup` service runs the migrations, the loader and the read-only role, so the passwords never pass through a shell. TCP only, no HTTP/3, so the firewall opens just 80 and 443.
  - **Found in the try-out:** `CLEANUP_KEEP_ALIVE: "-1"` made Ollama refuse every request (`missing unit in duration`), so every photo quietly fell back to the splitter. It's `-1m` now. The page had said the model "isn't running", which wasn't true, so a failed request now reads "couldn't answer".
  - **Measured in Docker on the Mac,** CPU only, so not the server's numbers: photos the model read took 1.8 to 7.2 s, and a pasted list about 7 ms. Memory: the app 213 MiB, Postgres 53 MiB, Caddy 11 MiB, and the model 763 MB loaded on the CPU (594 MB on the M5's GPU).
  - **Oracle:** the account is Free Tier with no payment method on file. The home region is US West (Phoenix), one of the five of Oracle's 45 regions with three availability domains, which gives three chances at free capacity. On 2026-12-27 the A1 shape was out of capacity in all three; retrying. On 2026-12-28 a retry made an AMD E2.1.Micro (1 GB) instead, as the form had reset the shape; it isn't used.
- **The page's redesign (2026-12-28),** to the "Dew & Ink" mock: a green band with the checker beside it, tabs for the sample label (open first, so no photo is needed), a photo and a pasted list, the skin answers as chips, and the answer as a strip of counts, flags that open to their message and sources, and every name in label order.
  - **Every name in label order:** the check now runs in two halves, `match_names` then `check_entries`, so the page can see how each name matched. One matched by spelling alone (fuzzy) shows as "Read as X?" with a Yes, as in the app. The Yes only changes the screen: the guess was already checked, and nothing is sent.
  - **Fonts:** the visitor's own. A book serif for headings (New York on Apple devices, else Iowan Old Style, Charter or Georgia), the system sans for text, and its monospace for INCI names. The mock's Instrument Serif, Figtree and DM Mono are under the SIL Open Font License and could be shipped, but would add font files, their licences and a `font-src` to the security policy, for a page that reads well without them.
  - **Found while checking it in a browser:** an icon and the checker card shared the id `check`, so "Skip to the checker" pointed at a hidden icon; icons are now `i-…`, and a test fails if any id is used twice. And the browser kept an old copy of the script after a rebuild, because static files had no `Cache-Control`; they're now `no-cache`, so a browser checks again and an unchanged file costs a 304.
  - **Rejected:** loading the fonts from Google Fonts (it would tell another site about every visit, and the security policy allows nothing from other sites); the mock's fixed sample result and its "1 to 4 seconds" (not measured on the server); its avoid-list box (the demo's check doesn't take one).
- **Its import boundary (2026-12-28),** as D-072 planned: `backend/scripts/check_boundaries.py` lists what `app/demo` may import, and `tests/test_boundaries.py` runs it in CI. The list is what the demo already imports: the config and database session, the ingredient code, the MCP server's `checks` (not the server), the OCR code, the scan text limit, and the API's body size and rate limits. Accounts, Google, the agent and planner, the API's routes, the encryption and every model but `choices` stay out. Postgres's read-only role already stops it writing; this stops the code reaching for anyone's data in the first place.

## D-072 — Rules a machine can check are checks, not prose

- **Date / phase:** 2026-12-28 · after Phase 12 · **Accepted**
- **Why:** from Lauren Tan's talk "All Code Is Slop (Except Mine)" (AI Engineer CODE 2026). An agent can skip a line in an AGENTS.md or in this log, but not a check that fails. So a rule a machine can check becomes a check, with a message that says what to do instead. Prose stays for judgment calls.
  - **What showed it here:** D-046 says every component reads its colours from `mobile/src/theme.ts`. 44 colours in 20 files didn't.
- **What's checked, and where:**
  - **Colours only in `theme.ts`** (D-046): `no-restricted-syntax` in `mobile/eslint.config.js`, on any `#` hex, `rgb()`, `rgba()`, `hsl()` or `hsla()` string outside the theme. The 44 moved into the theme as named tokens with the same values, and two gradients into a new `gradients` export, so nothing looks different.
  - **No Expo Router** (D-008): `no-restricted-imports` on `expo-router` and its subpaths.
  - **Calls to the API only through `src/api/`:** `no-restricted-globals` on `fetch`, and `no-restricted-imports` on `expo/fetch`, outside `src/api/`. `request()` in `client.ts` handles the base URL, sign-in tokens and their refresh (D-017), timeouts and errors.
  - **The MCP server imports only the ingredient code** (D-064): `backend/scripts/check_boundaries.py` holds an allowlist of the `app` modules it may import, and `tests/test_boundaries.py` runs it in CI. An import of accounts, Google, the planner, the API or the user models fails, naming the line and D-064.
  - **Every message says what's wrong, how to fix it, and which decision it comes from,** because the one reading it is often an agent in the middle of a change.
- **When they run:**
  - **CI** runs all of them, in the existing lint and test steps. The app's lint is `npm run lint`, which checks `src/` and `App.tsx`: `expo lint` alone skips `App.tsx`.
  - **A Claude Code hook** (`.claude/settings.json`, `.claude/hooks/check-edited-file.sh`) runs the matching one on each file an agent edits: ESLint for app files, Ruff and the boundary check for backend files, Ruff for `ml/`. The agent sees a failure straight away instead of in CI. It checks the same files CI does, in the session's checkout or a worktree of it, so it never blocks on a file CI skips. It says nothing when the file passes or the tools aren't installed. It leaves to CI an unused import, which is often added one edit before its use, and formatting, because rewriting a file under the agent would break its next edit.
- **The order:** the rule first, so no new cases appear; then the old cases cleaned up, so it passes on today's code; then CI and the hook; then the prose. `mobile/AGENTS.md` loses the lines the checks now enforce.
- **Rejected:**
  - **Banning `useEffect`,** as the talk's team did: 11 uses here, and no sign they cause trouble.
  - **Removing comments,** as the talk suggests: here they give reasons and cite decisions, which a check can't.
  - **Formal methods** (TLA+, Lean): nothing here has the kind of concurrency or algorithm that would repay them.
  - **Ruff's banned-api for the boundary:** it lists what's forbidden, and "holds no one's data" needs a list of what's allowed.
  - **import-linter:** a new dependency for one boundary.
  - **One hook for every repository on the Mac:** each runs its checks differently.
- **Limits:**
  - **Only direct imports are checked.** What `app.ingredients` imports in turn isn't. Postgres still keeps the MCP server read-only (D-064).
  - **Not caught:** named colours (`'white'`), colours built in template strings, and `globalThis.fetch`.
  - **The demo** (`app/demo`, D-071) gets its own boundary in `check_boundaries.py` once it's merged.
  - **The hook runs only in Claude Code,** so CI is the gate.

## D-073 — The public demo on Oracle's free 1 GB Micro, without the model

- **Date / phase:** 2026-12-30 · after Phase 12 · **Accepted.** Replaces D-071's choice of server; the rest of D-071 stands.
- **Why:** D-071's Arm server (A1, 6 GB) never came. Oracle had no free A1 capacity in any of Phoenix's three availability domains from 2026-12-27 to 2026-12-30. The budget is still $0, with no card on file.
- **What changed:**
  - **The server:** a VM.Standard.E2.1.Micro, also Always Free (up to two per account): AMD x86_64, 1 GB of memory, and 1/8 of a core that can borrow more (`nproc` says 2). Ubuntu 24.04, `dewbetter-demo-vcn`'s public subnet.
  - **No model:** the model and Ollama don't fit beside the app, Postgres and Caddy in 1 GB. The app runs with `OCR_CLEANUP=splitter`. The page says at the top that this server runs without the label-reading model, its "How it works" says the full app uses one, and each answer says the splitter read it. `infra/demo/compose.model.yaml` adds the model back on a server with about 4 GB, turned on by one line in `.env` that `make-env.sh` writes when asked.
  - **Swap in memory:** zram, as large as the memory, compressed. Never a swap file on disk.
- **Measured on the server, 2026-12-30,** from the Mac over HTTPS, splitter only:
  - **Photos,** as the page timed them: the sample label 15.9, 18.7 and 18.9 s; the same 619 KB photo uploaded 18.5, 18.6 and 23.4 s. 19 of its 24 names recognised, 2 to confirm. Tesseract's limit is 30 s. (On the Mac, with the model, the same photo gave 26 names, 22 recognised.)
  - **A pasted list** of 7 names: 20 to 21 ms on the server, 0.75 to 0.88 s from the Mac.
  - **Memory** after those checks: 471 of 952 MB available, 188 MB in zram. The app showed 55 MiB, with the rest of it swapped to zram, Postgres 21 MiB and Caddy 11 MiB.
  - **Start:** the app's server answered 24 s after its container started.
- **Rejected:**
  - **Hugging Face Spaces:** its docs (read 2026-12-30) say Docker Spaces now need a paid plan to create.
  - **Render's free web service:** its docs no longer ask for a card (D-071 rejected it when they did), but it has 0.1 CPU and 512 MB and sleeps after 15 minutes. Squeezed to that size in Docker on the Mac (`--cpus 0.1`, 512 MB, the splitter): the app was ready after 69 s and used 190 to 221 MB, pasted lists took 0.08 to 0.10 s, and all 6 photos hit Tesseract's 30 s limit. A core of the M5 is faster than Render's, so photos wouldn't work there. Its free Postgres is deleted after 30 days.
  - **Neon for the database:** free with no card, but the database would be reachable from the internet, behind a password.
  - **Fly.io, Railway, Koyeb, Google Cloud, AWS:** a card, or credits that run out.
  - **The check in the browser, on a free static host:** it would mean rewriting the matching, which D-071 rules out.
  - **A swap file on disk:** memory paged out there could hold a visitor's photo or text after the request.
  - **Waiting longer for A1:** three days of "out of capacity".
- **Oracle's idle rule on the Micro:** CPU and network both under 20% at the 95th percentile over 7 days (memory counts only on A1). A quiet demo will likely count as idle, and the rule's page doesn't say whether reclaiming means stopped or deleted. As in D-071, no load is made up to dodge it: the uptime monitor says when it's gone, and the first deploy rebuilds it.
- **Found on the server:** with no access log, Caddy still logged each failed request with the visitor's address, path and headers: 35 lines in the 11 s before the app answered, almost all bots probing for secrets ([docs/incidents.md](docs/incidents.md)). The Caddyfile now drops the request from every log line. Following D-072, a check rather than a promise: `infra/demo/check_caddy_logs.sh` starts Caddy with no app behind it and fails if a path or address is logged. It failed on the old Caddyfile, passes on the new one, and runs in CI.
- **Limits:**
  - **Photos take 16 to 23 s,** and two at once share one small CPU. Tesseract's 30 s limit leaves little room for a big or busy photo.
  - **A photo's list is rougher without the model,** and no fair comparison of the two on this server was made.
  - **"After Ollama is stopped"** (D-071) doesn't apply: there is no Ollama here, and every photo already goes to the splitter, as the page says.
  - **A reboot** on 2026-12-31: `/health` answered 200 from outside 116 s after the command, with nothing done by hand. The phone check on mobile data is still to do.

## D-074 — On the demo's server without the model, find where a label's list ends before the splitter runs

- **Date / phase:** 2026-12-31 · after Phase 12 · **Accepted**
- **Why:** a user tried the live demo from a phone with a vitamin C serum box and reported that it "only read 7 ingredients". That count didn't reproduce: on the server the same photo gave 41 names, 30 recognised and 7 to confirm, so the 7 was most likely the names to confirm. But the answer had two real faults at the end of the list, both from the splitter (D-028), which the demo uses because its server has no model (D-073):
  - **"Ethyl Acetate. Citral" stayed one entry,** because the splitter cuts only at commas and semicolons.
  - **Linalool was glued to the footnotes, slogan and address after it,** because the splitter joins every line after "Ingredients:".
  - **Three ingredients were lost, and junk rows added.** Citral and Linalool are fragrance allergens named by EU law, which the rules flag for sensitive skin.
  - **How common:** in the 60 hand-checked photos, the splitter's last entry runs past 8 words in 29, and ". X" sits inside an entry in 8.
- **What changed:** `app/ingredients/list_end.py` tidies the OCR text before the splitter, in two steps:
  - **First, the text after the list is dropped.** Blocks are split at blank lines. The list runs up to the last block that reads like a list (two or more commas or semicolons, or an "Ingredients:" heading), and on through any block after a trailing comma.
  - **Then a full stop between two names becomes a comma.** Only after a word of four or more letters, or a closing bracket or quote, so "Vit. E" and "C.I. 77891" stay whole.
  - **In that order,** because commas made first would make a footer's sentences read like a list, and a list's closing full stop would join it to the footer.
  - **Only on the demo without the model:** `app/demo/check.py` calls it when `OCR_CLEANUP=splitter`. The splitter, the API and the model's input are unchanged.
  - **The count at the end of the strip leads with how many names were read:** "41 names read · 30 recognised · 7 to confirm · 4 not found" instead of "30 of 41 recognised · 7 to confirm", so the parts add up and "7" isn't taken for all that was read. Each part's words are joined by no-break spaces, so on a phone the line wraps only between parts. It was checked in a 390 px wide browser, before and after confirming a guess.
- **Measured** (`ml/evaluate.py --system splitter-tidied`, details in `ml/results/README.md`):
  - **Real photos:** ingredient F1 0.646 to 0.657, precision 0.959 to 0.958, recall 0.488 to 0.500.
  - **Paired bootstrap:** over the 60 photos, 10,000 resamples, the gap of 0.011 lies between 0.005 and 0.018, ahead in 9,999 resamples.
  - **Per photo:** 11 score higher and 1 lower. On the lower one the new step is right: it reads Triethanolamine, which the photo shows and its hand-checked answer leaves out. The answer isn't corrected, so every system in `ml/results/` is still scored against the same answers.
  - **Synthetic test:** 0.839 to 0.850, with exact lists up from 2.9% to 5.8%.
  - **Caveat:** the rules were chosen by looking at the 60 photos' mistakes, so the real-photo gain is optimistic. The synthetic test wasn't looked at while choosing them.
- **Rejected:**
  - **Stopping at the first blank line after the heading:** F1 0.631, lower than doing nothing, because Tesseract often breaks one list into several blocks, sometimes mid-name. Stopping at the first blank line anywhere: 0.508.
  - **Stopping at the first block without commas:** 0.649, and one photo worse, where a block inside the list had no commas.
  - **Changing the splitter itself:** the API uses it as the model's fallback, and its measured scores (README, D-034) would no longer describe it.
  - **A changed copy of the splitter for the demo:** D-071 reuses the app's code rather than copying it, and two splitters would drift apart. `list_end.py` only changes the text the splitter is given, and uses the splitter's own heading pattern.
  - **Fixing the matcher's guess on this label:** "Citrus Aurantium Dulcis (Orange) Peel Oil" is guessed as the seed oil, two letters off. CosIng gives the "(Orange)" form as another name for the fruit extract, for example, but not for the peel oil. The matcher tries a name without its bracket only when the bracket comes last, and here it sits mid-name. The matcher is shared with the app and a change needs its own evaluation. The page already shows the guess as one to confirm.
- **Limits:**
  - **A footer with two or more commas on one line,** such as an address, reads like a list and stays.
  - **With the model on,** its fallbacks (busy, or an invalid reply) still use the plain splitter. No demo server runs the model today.
  - **Still well behind the model:** 0.657 against the served model's 0.762 to 0.767 on the same photos.

## D-075 — The demo page shows what the app does that the demo doesn't, with the app's own video

- **Date / phase:** 2027-01-02 · after Phase 12 · **Accepted**
- **Why:** the owner asked for more emphasis on the parts of the app the demo leaves out. The page gave them one sentence near the bottom ("The app also plans weekly routines; that part isn't here"). Someone sent the link with a job application should see the planner, the calendar and the rest, not only the ingredient check.
- **What changed:**
  - **A section of its own,** "Not in this demo: the rest of DewBetter is a phone app", straight after the checker and its answer, on the same green band as the top of the page. It has the app's video, two screenshots (the proposed week and how it was planned), six short cards (the planner, wishes in your own words, Google Calendar, the shelf, the fine-tuned label reader, the MCP server), and a note with a link to the README's measurements. The note gives both halves: the agent's tools were reworked until it finished all 9 test weeks, up from 7 at best, and CI runs the real model on every change to it; on those weeks the rules planner still matched or beat it (D-055, D-066).
  - **Pointers to it:** "The full app" in the top bar, a line above the headline, and a note under every answer ("In the app, this label would also be checked against the products you have…").
  - **The label reader's card shows only when this server runs without the model,** since with the model the demo does use it.
  - **Every claim comes from the README and its measurements.** The screenshots and video are the README's own (`docs/media`), from the iOS simulator. The video's caption says the waits are sped up, as the README does.
- **The video is served by the demo itself:** `static/app-video.mp4` (5.2 MB, 54 s, H.264, no sound). It's the same file as `docs/media/demo.mp4`, so git stores it once. It loads only when played (`preload="none"`), with a still from the video until then. Starlette answers range requests, which iPhones need to play a video (a test checks for a 206). The page's policy gains `media-src 'self'`: still nothing from other sites.
- **Checked** in a 390 px and a 1280 px browser, light and dark: the video played, and the console showed no errors but the old missing favicon.
- **Rejected:**
  - **Linking to the video on GitHub:** its file page says the file is too big to show, and the raw link serves it as `application/octet-stream`, which browsers download instead of playing.
  - **YouTube or another video host:** another site on a page that now loads nothing from elsewhere, and a looser policy to allow its frame.
  - **Screenshots only:** they show the week and the trace, but not the flow from a scan to an approved week.
- **Limits:** the video and screenshots are from December 2026 and won't change when the app does. Each play sends 5.2 MB from the free server.
