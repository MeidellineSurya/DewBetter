#!/usr/bin/env bash
# Create the local dev role and databases for DewBetter in Postgres 17. Safe to run repeatedly.
#
# Prerequisites (native Apple Silicon Homebrew, see DECISION_LOG.md D-002 and D-004):
#   brew install postgresql@17
#   brew services start postgresql@17
#
# Creates:
#   role      dewbetter (password "dewbetter", dev only; may create roles, for one test)
#   database  dewbetter       used by the running API
#   database  dewbetter_test  used by database tests from Phase 2 on
set -euo pipefail

PG_BIN="${PG_BIN:-$(brew --prefix postgresql@17)/bin}"
PORT=5432

# If the Intel Homebrew at /usr/local comes first on PATH, `brew --prefix` points at a
# Postgres 17 that was never installed there. Fail with a clear message instead.
if [[ ! -x "$PG_BIN/psql" ]]; then
  echo "No Postgres 17 client at $PG_BIN." >&2
  echo "Make sure native Homebrew is first on PATH (eval \"\$(/opt/homebrew/bin/brew shellenv)\")," >&2
  echo "or run with PG_BIN=/opt/homebrew/opt/postgresql@17/bin $0" >&2
  exit 1
fi

# Admin connection goes over the local Unix socket as your macOS user,
# which Homebrew's initdb makes a superuser.
psql_admin() {
  "$PG_BIN/psql" -p "$PORT" -d postgres -v ON_ERROR_STOP=1 -tAq "$@"
}

if ! "$PG_BIN/pg_isready" -p "$PORT" -q; then
  echo "Postgres is not accepting connections on port $PORT." >&2
  echo "Start it with: brew services start postgresql@17" >&2
  exit 1
fi

# Guard against talking to the old Intel Postgres 14, which uses the same port.
server_major="$(psql_admin -c 'SHOW server_version_num' | cut -c1-2)"
if [[ "$server_major" != "17" ]]; then
  echo "Expected Postgres 17 on port $PORT, found major version $server_major." >&2
  echo "Stop the other server first, e.g.: /usr/local/bin/brew services stop postgresql@14" >&2
  exit 1
fi

if [[ -z "$(psql_admin -c "SELECT 1 FROM pg_roles WHERE rolname = 'dewbetter'")" ]]; then
  psql_admin -c "CREATE ROLE dewbetter LOGIN PASSWORD 'dewbetter'"
  echo "Created role dewbetter"
else
  echo "Role dewbetter already exists"
fi
# The public demo's read-only role test creates and drops a role (D-071).
psql_admin -c "ALTER ROLE dewbetter CREATEROLE"

for db in dewbetter dewbetter_test; do
  if [[ -z "$(psql_admin -c "SELECT 1 FROM pg_database WHERE datname = '$db'")" ]]; then
    psql_admin -c "CREATE DATABASE $db OWNER dewbetter"
    echo "Created database $db"
  else
    echo "Database $db already exists"
  fi
done
