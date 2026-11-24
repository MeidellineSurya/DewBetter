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
| 7 | Full scan pipeline + latency benchmarks | Not started |
| 8 | Mobile UI | Not started |
| 9 | Google Calendar OAuth + read/write tools | Not started |
| 10 | Agentic routine scheduler | Not started |
| 11 | Security pass | Not started |
| 12 | CI | Not started |

**Performance:** not measured yet. Per-stage p50/p95 latency will be benchmarked on real hardware in Phase 7 and reported here only after measurement.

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
make mobile-start      # press i for the iOS simulator
```

On a physical phone, `localhost` means the phone itself. Point the app at your Mac instead:

```bash
EXPO_PUBLIC_API_URL=http://<your-mac-LAN-IP>:8000 npx expo start
```

and run the API with `--host 0.0.0.0`.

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
| `PUT`, `DELETE /routines/{id}/products/{product_id}` | Add a product to a routine with its schedule rule, change the rule, or remove it. |
| `POST /scans` | Upload a label photo, as multipart field `image`. Runs OCR, saves the raw text, and returns it with its analysis: matches, personalized flags, never-together findings. |
| `POST /scans/text` | The same for a typed or pasted ingredient list. |
| `GET /scans`, `GET /scans/{id}` | Your recent scans, newest first; or one scan, analysed again against your current profile and products. |
| `GET`, `POST /conflicts` | Never-together marks between your products: derived from ingredient rules, or declared by you. |
| `DELETE /conflicts/{id}` | Remove a mark you declared. Derived marks change with the products' ingredients. |

Every endpoint except health, metrics and the first four auth routes needs `Authorization: Bearer <access_token>`.

## OCR-cleanup model

`ml/` fine-tunes Qwen2.5-0.5B-Instruct with QLoRA to turn noisy OCR text into a JSON ingredient list; the deterministic matcher still decides what each entry is. Training data comes from real Open Beauty Facts ingredient lists (ODbL), rendered and read by Tesseract, and training runs on a free Colab or Kaggle GPU. On 60 real label photos with hand-checked answers, the fine-tuned model scores ingredient F1 0.752, against 0.646 for the rule-based splitter. These are accuracy figures only; latency is measured in Phase 7. Details are in `ml/README.md` and `ml/results/README.md`.

## Ingredient data and rules

Ingredient names come from the European Commission's CosIng database, © European Union, reused under CC BY 4.0; see `backend/data/cosing/README.md` for attribution and changes. Every never-together rule and personalized flag cites its source (AAD, FDA, EU Regulation 2023/1545, a peer-reviewed study) in `backend/app/ingredients/rules.toml`. The flags are information, not medical advice, and say only what their sources say.
