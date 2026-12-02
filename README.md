# DewBetter

A mobile app that reads a skincare product's ingredient label, flags ingredients that are risky for *your* skin profile, and schedules your routine into Google Calendar with an agent that reasons over spacing and interaction rules. For example: retinol every other night, never on the same day as an exfoliant, vitamin C mornings only.

Everything runs on free tools: local Postgres, a local LLM via Ollama, free-tier GPUs for fine-tuning, and Google's free Calendar API quota. No paid API keys.

## Status

Built in phases. Each phase is reviewed before the next starts.

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo scaffold, health check, latency metrics, decision log | Done |
| 2 | Database schema | Done |
| 3 | Auth + profile, product and routine CRUD | Done |
| 4 | OCR pipeline (Tesseract) | Done |
| 5 | Ingredient database + deterministic matching | Done |
| 6 | OCR-cleanup model fine-tuning (QLoRA) | Done |
| 7 | Full scan pipeline + latency benchmarks | Done |
| 8 | Mobile UI | Done. The live-viewfinder stretch goal isn't built yet |
| 9 | Google Calendar OAuth + read/write tools | Built; live check with a real account pending |
| 10 | Agentic routine scheduler | Not started |
| 11 | Security pass | Not started |
| 12 | CI | Not started |

**Performance:** measured on an Apple M5 with 16 GB, scanning 60 real label photos one at a time with the model already in memory (`docs/benchmarks/`):

| Stage | p50 | p95 |
|---|---|---|
| Image preparation | 37 ms | 116 ms |
| OCR (Tesseract) | 256 ms | 746 ms |
| OCR cleanup model (Ollama) | 843 ms | 4,286 ms |
| Ingredient matching and flags | 32 ms | 81 ms |
| **Whole photo scan** | **1.17 s** | **3.80 s** |

The cleanup model is the bottleneck. Its slowest scans are repetition loops that end in a fallback to the rule-based splitter. The first scan after the model unloads adds about 0.3 s of loading. These are measurements on one machine, not guarantees.

## Repository layout

```
backend/   FastAPI API, SQLAlchemy + Alembic, latency metrics. The Phase 10 agent will live here too.
           app/ingredients/ is the matching engine; data/cosing/ holds the ingredient data snapshot.
mobile/    Expo (React Native, TypeScript) app
ml/        OCR-cleanup model: training data, QLoRA script, Colab notebook, evaluation. Own environment.
infra/     Local setup scripts
docs/      Design docs: schema.md for the database, matching-evaluation.md for the matcher.
DECISION_LOG.md   Every architecture decision, with the alternatives rejected and why
```

## Prerequisites (macOS, Apple Silicon)

- Native Homebrew at `/opt/homebrew` (see `DECISION_LOG.md` D-002)
- Python 3.12
- Postgres 17: `brew install postgresql@17 && brew services start postgresql@17`
- Tesseract 5: `brew install tesseract`. If it isn't on your PATH, set `TESSERACT_CMD` in `backend/.env`. Tests that need it are skipped, with a reason, when it's missing.
- Node 24 via fnm, pinned in `.node-version` (see the setup below)
- Xcode with an iOS simulator, or the Expo Go app on a phone

### fnm setup

```bash
brew install fnm
fnm install          # run in the repo root; installs the version in .node-version
fnm default system   # other projects keep using your global Node
```

Add to `~/.zshrc`:

```bash
eval "$(fnm env --use-on-cd --version-file-strategy=recursive --shell zsh)"
autoload -U add-zsh-hook && _fnm_rehash() { rehash } && add-zsh-hook chpwd _fnm_rehash
```

`recursive` makes subfolders like `mobile/` find the root `.node-version`, and switches back to the default when you leave the repo. The rehash hook stops zsh from reusing a cached path to the old `node` after fnm switches versions.

## Quickstart

```bash
make db-setup          # create the dewbetter role and databases
make backend-install   # create backend/.venv and install pinned dependencies
make migrate           # apply database migrations
make load-ingredients  # load the 30,382 CosIng ingredients and the cited rules (a few seconds)
brew install ollama && brew services start ollama   # serves the OCR cleanup model (see ml/README.md step 7)
make backend-dev       # API on http://localhost:8000, interactive docs at /docs
make backend-test
make backend-coverage  # same tests, plus a line-coverage report for app/
```

The schema and API tests need Postgres running. They wipe and rebuild `dewbetter_test` on every run and refuse to touch any database whose name doesn't end in `_test`. Point them elsewhere with `TEST_DATABASE_URL`.

Outside development, the API refuses to start without a real signing secret:

```bash
APP_ENV=production JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" ...
```

Rerun `make load-ingredients` after editing `backend/app/ingredients/rules.toml`. `make evaluate-matching` measures the matcher's accuracy; the method and results are in `docs/matching-evaluation.md`.

After changing a model, generate and review a migration:

```bash
cd backend && .venv/bin/alembic revision --autogenerate -m "describe the change"
```

```bash
cd mobile && npm install
make mobile-ios        # build DewBetter as its own app in the iOS simulator (needs Xcode)
make mobile-start      # or run it inside Expo Go: press i for the iOS simulator
make mobile-check      # typecheck, lint and unit tests
make e2e               # tap through the app in the simulator (mobile/e2e/README.md)
```

On a physical phone, `localhost` means the phone itself. Point the app at your Mac instead:

```bash
EXPO_PUBLIC_API_URL=http://<your-mac-LAN-IP>:8000 npx expo start
```

and run the API with `--host 0.0.0.0`.

## Mobile app

Expo (React Native, TypeScript), run in Expo Go during development. Its look comes from the "DewBetter App Design" canvas: an ivory ground, a fern accent, Instrument Serif headings, Figtree text and DM Mono for ingredient names, with every value in `mobile/src/theme.ts` (`DECISION_LOG.md` D-046).

- **Tabs:** Today, Shelf, Routines and You. The raised button in the middle opens the scan sheet from anywhere (D-047).
- **Onboarding:** create an account (a live counter for the 12-character password), answer three skin questions, list anything you avoid with a reason, and see the "lens" every scan is read through.
- **Scan:** take a photo, choose one, or type the list. A photo shows a breathing dew drop while it's read (1 to 4 seconds; there is no fake progress bar).
- **Results:** no score (D-048).
  - A summary strip comes first: "1 to avoid · 2 cautions", the clash by product name, and how much was recognised.
  - Then the flags for your profile, each expanding to its explanation, what triggered it, its sources (AAD, FDA, EU…), and which of your answers it was shown because of.
  - Then clashes with your shelf, and the full list. A misread ingredient ("Read as GLYCERIN?") is confirmed with one tap.
- **Ingredient detail:** tap a recognised ingredient for its DewBetter group and sources, CosIng's functions in CosIng's own words, where it sits on the label, and the flags and never-together rules it's part of.
- **Shelf:** products as cards with clash counts and filters. A new product gets a toast that names what it clashes with. Never-together marks show DewBetter's own reading in a separate dashed note.
- **Routines:** each product has a time of day and a frequency, in an order you can change. A week strip shows whether clashing products can alternate.
- **Today:** this morning's or tonight's routine products, clashes worth a look, and recent scans. Choosing which days is the planner's job (Phase 10).
- **Google Calendar:** connect, set your usual times, reconnect or disconnect, under You. Nothing is written to it until the Phase 10 planner.
- **Offline:** every screen keeps its last copy in SQLite and shows it, with its age, when the API can't be reached. Changes need the API (D-041).

The sign-in refresh token is kept in the iOS Keychain (D-040). What the design shows that isn't built yet, and why, is in D-049. Five Maestro flows in `mobile/e2e/` cover onboarding, a real photo scan, products and routines, offline mode, and Google Calendar against a pretend Google.

## Google Calendar

Optional, and off until it is set up. DewBetter asks for two permissions: when you're busy (time ranges, nothing else), and a calendar of its own to write to. Google tokens are encrypted in the database (D-051).

1. In the [Google Cloud console](https://console.cloud.google.com/), make a project, turn on the **Google Calendar API**, and set up **Google Auth Platform**: audience **External**, yourself as a **test user**, and the scopes `.../auth/calendar.freebusy` and `.../auth/calendar.app.created`.
2. Create a client of type **Web application** with the redirect URI `http://localhost:8000/calendar/google/callback`.
3. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `backend/.env`, and run `make calendar-key`.
4. Restart the API, then connect in the app: You → Google Calendar. This works in the iOS simulator; a physical phone needs a public HTTPS address, because Google refuses local network addresses.

To try it without a Google account, run `make fake-google` and `make backend-fake-google` instead. `backend/scripts/try_calendar.py` checks the tools against a connected account.

## API so far

Interactive docs with request and response schemas are at `/docs` while the API runs. To call protected endpoints there, register or log in, then paste the `access_token` into "Authorize".

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness: the process is up. Never touches the database. |
| `GET /health/ready` | Readiness: runs `SELECT 1`. Returns 503 if the database is unreachable. |
| `GET /metrics` | Prometheus text format: per-stage and per-route latency histograms, stage error counts. |
| `GET /metrics/latency` | JSON p50/p95 per pipeline stage over the last 1000 samples. |
| `POST /auth/register` | Create an account. Returns an access and refresh token pair. |
| `POST /auth/login` | Exchange email and password for a token pair. |
| `POST /auth/refresh` | Exchange a refresh token for a new pair. Each refresh token works once. |
| `POST /auth/logout` | Revoke a refresh token. |
| `GET /auth/me` | The signed-in user. |
| `GET`, `PUT /profile` | Read, or create and replace, the skin profile. |
| `GET`, `POST /products` | List or add products. |
| `GET`, `PATCH`, `DELETE /products/{id}` | Read, partly update, or delete one product. Saving an ingredient list matches each entry to the ingredient database. |
| `GET /products/{id}/analysis` | Personalized flags for the product, and never-together findings within it and against your other products. |
| `GET`, `POST /routines` | List or add routines. |
| `GET`, `PATCH`, `DELETE /routines/{id}` | Read, rename or deactivate, or delete one routine. |
| `PUT`, `DELETE /routines/{id}/products/{product_id}` | Add a product to a routine with its schedule rule, change the rule, or remove it. A new product goes last. |
| `PUT /routines/{id}/order` | Set the order products are applied in. Must list every product in the routine once. |
| `POST /scans` | Upload a label photo, as multipart field `image`. Runs OCR, saves the raw text, and returns it with its analysis: matches, personalized flags, never-together findings. |
| `POST /scans/text` | The same for a typed or pasted ingredient list. |
| `GET /scans`, `GET /scans/{id}` | Your recent scans, newest first; or one scan, analysed again against your current profile and products. |
| `GET`, `POST /conflicts` | Never-together marks between your products: derived from ingredient rules, or declared by you. |
| `GET /calendar`, `PUT /calendar/preferences` | Google connection status and usual times; change the usual times. |
| `POST /calendar/google/start`, `POST …/complete`, `POST …/disconnect` | Connect Google Calendar (D-051), and end the connection, optionally removing the DewBetter calendar. |
| `GET /calendar/google/callback` | Where Google sends the browser. Only passes the answer on to the app. |
| `GET /calendar/busy` | When your main Google calendar is busy: time ranges only, at most 31 days. |
| `GET /ingredients/{id}` | One ingredient: other names with their sources, CosIng functions, DewBetter groups with sources, and the flags (for your profile) and never-together rules it's part of. |
| `DELETE /conflicts/{id}` | Remove a mark you declared. Derived marks change with the products' ingredients. |

Every endpoint except health, metrics, the first four auth routes and Google's callback needs `Authorization: Bearer <access_token>`.

## OCR-cleanup model

Photo scans go OCR, then the cleanup model, then matching. The model runs in Ollama, a separate local program, so the API never loads it. If Ollama is down, slow, or replies with something unusable, the scan falls back to the rule-based splitter and still succeeds. Each scan records which was used (`cleanup_method`). Set `OCR_CLEANUP=splitter` to run without Ollama.


`ml/` fine-tunes Qwen2.5-0.5B-Instruct with QLoRA to turn noisy OCR text into a JSON ingredient list; the deterministic matcher still decides what each entry is. Training data comes from real Open Beauty Facts ingredient lists (ODbL), rendered and read by Tesseract, and training runs on a free Colab or Kaggle GPU. On 60 real label photos with hand-checked answers, the fine-tuned model scores ingredient F1 0.752, against 0.646 for the rule-based splitter. These are accuracy figures only; latency is measured in Phase 7. Details are in `ml/README.md` and `ml/results/README.md`.

## Ingredient data and rules

Ingredient names come from the European Commission's CosIng database, © European Union, reused under CC BY 4.0; see `backend/data/cosing/README.md` for attribution and changes. Every never-together rule and personalized flag cites its source (AAD, FDA, EU Regulation 2023/1545, a peer-reviewed study) in `backend/app/ingredients/rules.toml`. The flags are information, not medical advice, and say only what their sources say.
