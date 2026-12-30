#!/usr/bin/env bash
# Builds and starts the public demo on this machine, or updates it after a git pull
# (DECISION_LOG.md D-071, D-073). Safe to rerun. docs/hosting.md is the runbook.
#
# Needs, in infra/demo/:
#   .env     DEMO_SITE, POSTGRES_PASSWORD and READER_PASSWORD (letters and digits only), and
#            COMPOSE_FILE=compose.yaml:compose.model.yaml only on a server with room for the model
#   model/   only with the model: dewbetter-cleanup-q8_0.gguf and Modelfile.q8_0, from the Mac
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -e .env ]]; then
  echo "Missing infra/demo/.env. docs/hosting.md says how to make it." >&2
  exit 1
fi

# .env's COMPOSE_FILE decides: with compose.model.yaml, Ollama is one of the services.
services=$(docker compose config --services) # stops here if .env or the compose files are wrong
if grep -qx ollama <<<"$services"; then
  model=yes
  for needed in model/dewbetter-cleanup-q8_0.gguf model/Modelfile.q8_0; do
    if [[ ! -e "$needed" ]]; then
      echo "Missing infra/demo/$needed. docs/hosting.md says how to copy it." >&2
      exit 1
    fi
  done
else
  model=no
fi
echo "With the model: $model"

echo "1/4 Building the app image"
docker compose build app

echo "2/4 Migrations, the CosIng snapshot and rules.toml, and the read-only role"
docker compose up --detach --wait postgres
docker compose run --rm setup

if [[ "$model" == yes ]]; then
  echo "   Loading the cleanup model into Ollama"
  docker compose up --detach --wait ollama
  docker compose exec -T ollama ollama create dewbetter-cleanup:q8_0 -f /model/Modelfile.q8_0
fi

echo "3/4 Starting everything, then waiting for the app's health check"
docker compose up --detach --wait

echo "4/4 Checking a real list through the database"
docker compose exec -T app python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
echo "The demo is up."
