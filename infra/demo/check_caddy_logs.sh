#!/usr/bin/env bash
# Checks that Caddy, run with the demo's Caddyfile, logs nothing about a visitor: no address, no
# path, no headers, even for a request that fails (DECISION_LOG.md D-071, D-073). Runs in CI, and
# on the Mac with Docker Desktop:
#
#   infra/demo/check_caddy_logs.sh [Caddyfile; default infra/demo/Caddyfile]
#
# Caddy starts with no app behind it, so the request fails with a 502: the case that logged
# visitors' addresses and paths on the server on 2026-12-30, before the Caddyfile dropped them.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
caddyfile="$(cd "$(dirname "${1:-$here/Caddyfile}")" && pwd)/$(basename "${1:-$here/Caddyfile}")"
name="caddy-log-check-$$"
path="/only-this-check-sends-this-path-$$"
visitor=203.0.113.7 # an address kept for documentation (RFC 5737), sent as X-Forwarded-For
trap 'docker rm --force "$name" >/dev/null 2>&1 || true' EXIT

docker run --detach --name "$name" --publish 127.0.0.1:18080:8080 \
  --env DEMO_SITE=http://:8080 \
  --volume "$caddyfile:/etc/caddy/Caddyfile:ro" \
  caddy:2 >/dev/null

# Until Caddy answers: 000 while it starts, then 502, as there's no app behind it.
code=000
for _ in $(seq 1 30); do
  code=$(curl --silent --output /dev/null --write-out '%{http_code}' \
    --header "X-Forwarded-For: $visitor" "http://127.0.0.1:18080$path" || true)
  [[ "$code" == 502 ]] && break
  sleep 1
done
sleep 1 # let the log line reach Docker
logs=$(docker logs "$name" 2>&1)

if [[ "$code" != 502 ]] || ! grep -q '"logger":"http.log.error"' <<<"$logs"; then
  echo "Caddy logged no failed request (last answer: $code), so nothing was checked. Its log:" >&2
  echo "$logs" >&2
  exit 1
fi
if grep -E -q -- "$path|$visitor|remote_ip|client_ip|\"headers\"" <<<"$logs"; then
  echo "Caddy logged a visitor's address, path or headers, which the demo promises it never" >&2
  echo "does (D-071, D-073). Keep 'request delete' in the log filter at the top of the" >&2
  echo "Caddyfile. The line:" >&2
  grep -E -- "$path|$visitor|remote_ip|client_ip" <<<"$logs" >&2
  exit 1
fi
echo "Caddy logged the failed request without the visitor's address, path or headers."
