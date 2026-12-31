# Incidents

What went wrong with the public demo (DECISION_LOG.md D-071, D-073), and what was done. Only what
really happened, with times in UTC. [hosting.md](hosting.md) says how to respond.

## 2026-12-30: Caddy logged visitors' addresses and paths

**What happened.** On the first deploy to the Oracle Micro, the app's container started at
13:54:24 and its server answered from 13:54:48. Caddy already had its certificate, so requests
that came in between got a 502. Caddy logged each one as an error with the request attached:
the visitor's address, port, path and three headers (`Accept-Encoding`, `Connection`,
`User-Agent`). That made 35 lines, from 13:54:34 to 13:54:45. Two were `GET /`, two
`/favicon.ico`, and the rest bots probing for secrets: `/.env`, `/.git/HEAD`, `/.ssh/id_rsa`,
`/backup.sql`, `/terraform.tfstate` and others. All were GETs. Caddy never logs a request's body,
so no photo, ingredient list or skin answer was in them.

**Why it mattered.** The demo promises that nothing a visitor sends is logged, and the docs said
Caddy logs no addresses or paths. That was true of the access log, which is off, but not of
Caddy's error lines, which it writes with or without an access log.

**How it was found.** Reading the server's logs after the deploy, looking for any line that held
a path or an address.

**What was done.**
- The Caddyfile drops the request from every log line, keeping what failed, its status and how
  long it took.
- `infra/demo/check_caddy_logs.sh` starts Caddy with no app behind it, sends a request, and fails
  if the path, an address or the headers reach the log. Run on the server, it failed on the old
  Caddyfile and passed on the new one. CI runs it on every pull request.
- docs/security.md and docs/hosting.md say what the logs hold.

**Deployed 2026-12-31 01:38.** Caddy's container was recreated with the new Caddyfile, which
discarded the 35 lines. A reboot at 01:43 made the same 502s while the app started: 6 error
lines, none with a request, address or path.
