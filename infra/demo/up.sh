#!/usr/bin/env bash
# Builds and starts the public demo on this machine, or updates it after a git pull
# (DECISION_LOG.md D-071). Safe to rerun. docs/hosting.md is the runbook.
#
# Needs, in infra/demo/:
#   .env     DEMO_SITE, POSTGRES_PASSWORD and READER_PASSWORD (letters and digits only)
#   model/   dewbetter-cleanup-q8_0.gguf and Modelfile.q8_0, copied from the Mac
set -euo pipefail
cd "$(dirname "$0")"

for needed in .env model/dewbetter-cleanup-q8_0.gguf model/Modelfile.q8_0; do
  if [[ ! -e "$needed" ]]; then
    echo "Missing infra/demo/$needed. docs/hosting.md says how to make it." >&2
    exit 1
  fi
done

echo "1/5 Building the app image"
docker compose build app

echo "2/5 Starting Postgres and Ollama"
docker compose up --detach --wait postgres ollama

echo "3/5 Migrations, the CosIng snapshot and rules.toml, and the read-only role"
docker compose run --rm setup

echo "4/5 Loading the cleanup model into Ollama"
docker compose exec -T ollama ollama create dewbetter-cleanup:q8_0 -f /model/Modelfile.q8_0

echo "5/5 Starting everything, then waiting for the app's health check"
docker compose up --detach --wait

docker compose exec -T app python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
echo "The demo is up."
