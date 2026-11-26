# Common commands. Each target is a plain shell line or two, so you can also run them by hand.

.PHONY: db-setup backend-install backend-dev backend-test backend-coverage backend-lint migrate load-ingredients evaluate-matching ml-install ml-test ml-data ml-bundle ml-label ml-export benchmark mobile-start mobile-check e2e e2e-offline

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

# Start the Expo dev server. Press i for the iOS simulator, or scan the QR code with Expo Go.
mobile-start:
	cd mobile && npx expo start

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
