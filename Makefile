# Common commands. Each target is a plain shell line or two, so you can also run them by hand.

.PHONY: db-setup backend-install backend-dev backend-test backend-coverage backend-lint migrate load-ingredients evaluate-matching ml-install ml-test ml-data ml-bundle ml-label ml-export benchmark encryption-key rotate-keys audit fake-google backend-fake-google evaluate-planner evaluate-wishes ai-gate ai-mutants plan-trace mcp-server mcp-inspect mobile-start mobile-ios mobile-check e2e e2e-offline e2e-calendar e2e-plan e2e-data

# Create the dewbetter role and databases in local Postgres 17.
db-setup:
	infra/setup_local_db.sh

# Create the backend virtualenv and install pinned runtime + dev dependencies.
backend-install:
	python3.12 -m venv backend/.venv
	backend/.venv/bin/pip install -r backend/requirements-dev.txt

# Run the API with auto-reload on http://localhost:8000 (docs at /docs).
backend-dev:
	cd backend && .venv/bin/uvicorn app.main:app --reload

backend-test:
	cd backend && .venv/bin/pytest -q

# Same tests, plus which lines of app/ they never ran.
backend-coverage:
	cd backend && .venv/bin/pytest -q --cov=app --cov-report=term-missing

backend-lint:
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .

# Apply all Alembic migrations to the database in DATABASE_URL.
migrate:
	cd backend && .venv/bin/alembic upgrade head

# Load the CosIng snapshot and app/ingredients/rules.toml into DATABASE_URL. Safe to rerun.
load-ingredients:
	cd backend && .venv/bin/python scripts/load_ingredients.py

# Measure the ingredient matcher's accuracy (docs/matching-evaluation.md).
evaluate-matching:
	cd backend && .venv/bin/python scripts/evaluate_matching.py

# The ml/ environment (about 1.4 GB: torch, transformers, peft, trl). See ml/README.md.
ml-install:
	python3.12 -m venv ml/.venv
	ml/.venv/bin/pip install -r ml/requirements.txt

ml-test:
	cd ml && .venv/bin/pytest -q && .venv/bin/ruff check . && .venv/bin/ruff format --check .

# Training data from the Open Beauty Facts export in ml/data/raw/ (about 6 minutes).
ml-data:
	cd ml && .venv/bin/python prepare_data.py

# The zip to upload to the Colab training notebook.
ml-bundle:
	cd ml && .venv/bin/python make_colab_bundle.py

# The page for checking the real-photo labels: http://127.0.0.1:8765
ml-label:
	cd ml && .venv/bin/python label_tool.py

# Export the trained adapter to Ollama (ml/README.md step 7).
ml-export:
	cd ml && .venv/bin/python export_model.py

# Benchmark photo scans stage by stage on this machine (docs/benchmarks/). Needs Postgres and Ollama.
benchmark:
	cd backend && .venv/bin/python scripts/benchmark_scans.py

# Add a random key to backend/.env for encrypting Google tokens and people's notes, if there is
# none yet (DECISION_LOG.md D-057). Keep a copy of the file somewhere safe.
encryption-key:
	cd backend && .venv/bin/python scripts/make_encryption_key.py

# After putting a new key first in ENCRYPTION_KEYS: re-encrypt everything with it (D-057).
rotate-keys:
	cd backend && .venv/bin/python scripts/rotate_encryption_keys.py

# Known vulnerabilities in the pinned packages, and secrets in the git history (D-059).
# The few advisories accepted, with reasons, are in docs/security.md ("Scanners").
# gitleaks comes from Homebrew: brew install gitleaks
audit:
	cd backend && .venv/bin/pip-audit -r requirements.txt -r requirements-dev.txt --ignore-vuln CVE-2026-137940
	cd mobile && node scripts/audit.mjs
	gitleaks git --no-banner --redact .

# A pretend Google on http://localhost:9009 for trying the calendar screens, and the API using it.
fake-google:
	cd backend && .venv/bin/python scripts/fake_google.py

FAKE_GOOGLE = http://localhost:9009
backend-fake-google:
	cd backend && GOOGLE_CLIENT_ID=fake-client-id GOOGLE_CLIENT_SECRET=fake-client-secret GOOGLE_AUTH_URL=$(FAKE_GOOGLE)/auth GOOGLE_TOKEN_URL=$(FAKE_GOOGLE)/token GOOGLE_REVOKE_URL=$(FAKE_GOOGLE)/revoke GOOGLE_CALENDAR_API_URL=$(FAKE_GOOGLE)/calendar/v3 .venv/bin/uvicorn app.main:app --port 8000

# Measure the planning models against the rules planner on the same weeks (docs/benchmarks/).
# Needs Ollama with the models pulled; uses the GPU for about 10 minutes.
evaluate-planner:
	cd backend && .venv/bin/python scripts/evaluate_planner.py

# How well each model reads wishes in people's own words (D-062). About 3 minutes of GPU.
evaluate-wishes:
	cd backend && .venv/bin/python scripts/evaluate_wishes.py

# The AI quality gate (D-066): the shipped model on both test sets, against evals/baseline.json,
# as the AI quality workflow runs it. Needs Ollama with the planning model; about 5 minutes here.
ai-gate:
	cd backend && .venv/bin/python -m evals.gate --suite wishes && .venv/bin/python -m evals.gate --suite planner

# Break the prompts on purpose and count how many breaks the gate catches (evals/mutants.py).
# About 30 minutes here; reports go to backend/evals/out/.
ai-mutants:
	cd backend && .venv/bin/python -m evals.mutants --suite wishes && .venv/bin/python -m evals.mutants --suite planner

# How the newest plan was made, step by step. PLAN=<id> for another one.
plan-trace:
	cd backend && .venv/bin/python scripts/show_plan_trace.py $(PLAN)

# The read-only MCP server over stdio (README "MCP server", D-064), started exactly as .mcp.json
# starts it. A client such as Claude Code normally starts it; run by hand, it waits on stdin.
# Needs Postgres with make load-ingredients done.
mcp-server:
	backend/.venv/bin/python backend/scripts/mcp_server.py

# Call the MCP server's tools by hand in the MCP Inspector, a local web page. Needs Node; npx
# downloads the Inspector the first time. Not part of the tests or CI.
mcp-inspect:
	npx @modelcontextprotocol/inspector backend/.venv/bin/python backend/scripts/mcp_server.py

# Start the Expo dev server. Press i for the iOS simulator, or scan the QR code with Expo Go.
mobile-start:
	cd mobile && npx expo start

# Build DewBetter as its own app in the iOS simulator (no Expo Go), then start Metro. Needs Xcode.
# The first build takes several minutes; later ones reuse it.
mobile-ios:
	cd mobile && npx expo run:ios

# Typecheck, lint and unit-test the app.
mobile-check:
	cd mobile && npx tsc --noEmit && npx expo lint && npx jest

# End-to-end flows in the iOS simulator (mobile/e2e/README.md). Need the API, Ollama, the
# Expo dev server and Maestro. Run e2e-offline straight after e2e, with the API stopped.
MAESTRO ?= $(HOME)/.maestro/bin/maestro
EXPO_URL ?= exp://127.0.0.1:8081?__expo_disable_fab=1

e2e:
	cd mobile && MAESTRO_CLI_NO_ANALYTICS=1 $(MAESTRO) test -e EXPO_URL='$(EXPO_URL)' e2e/01-onboarding-and-typed-scan.yaml e2e/02-photo-scan.yaml e2e/03-products-and-routine.yaml

e2e-offline:
	cd mobile && MAESTRO_CLI_NO_ANALYTICS=1 $(MAESTRO) test -e EXPO_URL='$(EXPO_URL)' e2e/04-offline.yaml

# Flow 05, Google Calendar. Needs make fake-google and make backend-fake-google running.
e2e-calendar:
	cd mobile && MAESTRO_CLI_NO_ANALYTICS=1 $(MAESTRO) test -e EXPO_URL='$(EXPO_URL)' e2e/05-google-calendar.yaml

# Flow 06, planning a week. Run the API with the rules planner, so the week is the same every
# time: PLANNER=rules make backend-dev
e2e-plan:
	cd mobile && MAESTRO_CLI_NO_ANALYTICS=1 $(MAESTRO) test -e EXPO_URL='$(EXPO_URL)' e2e/06-plan-my-week.yaml

# Flow 07, downloading and deleting your data. It deletes the account it creates.
e2e-data:
	cd mobile && MAESTRO_CLI_NO_ANALYTICS=1 $(MAESTRO) test -e EXPO_URL='$(EXPO_URL)' e2e/07-your-data.yaml
