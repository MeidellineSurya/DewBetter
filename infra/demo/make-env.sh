#!/usr/bin/env bash
# Writes infra/demo/.env on the server (DECISION_LOG.md D-071). Run it yourself over SSH, so the
# secrets go from your keyboard straight into a file only your account can read, and nowhere
# else. Press Enter at a password prompt to have the server make a random one instead.
set -euo pipefail
cd "$(dirname "$0")"

if [[ -e .env ]]; then
  echo "infra/demo/.env already exists. Change it with: nano infra/demo/.env" >&2
  exit 1
fi

read -r -p "The demo's domain name, such as demo.example.com: " site
if [[ -z "$site" ]]; then
  echo "A domain name is needed, for the HTTPS certificate." >&2
  exit 1
fi

password() {
  local typed
  read -r -s -p "$1 (letters and digits only; Enter makes a random one): " typed
  echo >&2
  if [[ -z "$typed" ]]; then
    typed=$(openssl rand -hex 24)
  fi
  # It goes into a database URL, where other characters would need escaping.
  if [[ ! "$typed" =~ ^[A-Za-z0-9]{16,}$ ]]; then
    echo "Use at least 16 letters and digits." >&2
    exit 1
  fi
  printf '%s' "$typed"
}

owner=$(password "Password for the Postgres owner")
reader=$(password "Password for the app's read-only role")

# The model needs about 4 GB of memory; the free 1 GB Micro runs without it (D-073).
memory_mb=$(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo)
read -r -p "Run the label-reading model? This server has $memory_mb MB; it needs about 4 GB. [y/N] " with_model

umask 077
{
  echo "DEMO_SITE=$site"
  echo "POSTGRES_PASSWORD=$owner"
  echo "READER_PASSWORD=$reader"
  if [[ "$with_model" == [yY]* ]]; then
    echo "COMPOSE_FILE=compose.yaml:compose.model.yaml"
  fi
} >.env
echo "Wrote infra/demo/.env, readable only by $(whoami)."
