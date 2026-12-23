# Security

What DewBetter protects, how, and what it doesn't do yet. Phase 11 ("security pass") checked every item here; the decisions behind them are DECISION_LOG.md D-057 to D-060, and D-064 for the MCP server. Each claim below has a test, named in brackets.

## What's stored, and how it's protected

| Data | Protection |
|---|---|
| Passwords | Hashed with argon2id, never stored or logged in plain form. Signing in to an unknown email takes as long as a wrong password, so timing doesn't reveal which accounts exist (D-018). |
| Access tokens | Signed JWTs (HS256, the algorithm pinned), valid 15 minutes (D-017). Outside development the API refuses to start without a random signing secret of at least 32 characters (`test_config.py`). |
| DewBetter refresh tokens | Only their SHA-256 hash is stored. Each works once and is replaced on use (D-017). |
| Google refresh and access tokens, and the sign-in's PKCE verifier | Encrypted with Fernet before they're stored (D-051). |
| Notes people write about themselves: why they avoid an ingredient, product notes, their own never-together notes, and the wishes they give the planner with what was read from them | Encrypted with Fernet (D-057, D-062). The API returns them as written (`test_encryption_at_rest.py`). |
| The planner's trace text | Encrypted with Fernet, because the wishes step quotes what the person wrote (D-065). The app still shows it as written (`test_wishes_are_read_applied_and_shown`). |
| Every encrypted column | The database refuses a value that isn't encrypted, so a script or query that forgot to encrypt fails instead of storing plain text (`test_the_database_refuses_plain_text_in_encrypted_columns`). |
| Everything else: skin profiles, products, scans, plans | Plain columns, because they're searched, matched and ordered. Protected by the disk's encryption: FileVault on a Mac (**currently off on the development Mac**: System Settings → Privacy & Security → FileVault), or a hosted Postgres's own encryption at rest. |
| On the phone | The refresh token is in the iOS Keychain (D-040). The offline copy of the person's data lives in the app's private folder, under iOS data protection: encrypted on the phone's storage, and readable only after the phone has been unlocked once since it started. |

**The encryption keys** are in `ENCRYPTION_KEYS`, outside the database and the code. `make encryption-key` makes one. A copy of the database without the keys shows no notes and no tokens.

To replace a key: put the new key first (`ENCRYPTION_KEYS=<new>,<old>`), restart the API, and run `make rotate-keys`. Then remove the old key (`test_rotating_moves_every_value_to_the_new_key`).

A note saved with a key that's no longer listed reads as "This can't be read" instead of failing the whole page.

## Limits on requests

**Rate limits** (D-058), refused with 429 and a `Retry-After` header (`test_security.py`, `test_rate_limit.py`):

| What | Limit |
|---|---|
| Any request from one address | 300 a minute (health and metrics aside) |
| Signing in | 20 a minute from an address, and 10 per 15 minutes per account, so guessing one password from many addresses is slow too |
| Creating accounts | 10 an hour from an address |
| Renewing a session | 60 a minute from an address |
| Photo scans / typed scans | 10 / 30 a minute per user |
| Planning a week | 10 an hour per user |
| Connecting Google / reading busy times | 10 an hour / 30 a minute per user |
| Exporting data / deleting the account | 5 an hour per user / per address |

The counts are kept in the API process, so they reset when it restarts, and several processes would each count on their own. That's enough for the single process DewBetter runs as. `RATE_LIMITS_ENABLED=false` turns the limits off for repeated end-to-end runs.

Behind a proxy, run uvicorn with `--proxy-headers --forwarded-allow-ips=<the proxy>`, or every request will look like it comes from the proxy.

**Request size limits:**
- **Bodies:** at most 256 KB, except the photo upload (10 MB). A body that says its length up front is refused before it's read. One sent in chunks is cut off as soon as it passes the limit, so an oversized body is never held in memory (`test_a_body_sent_in_chunks_is_cut_off_at_the_limit`).
- **Photos:** at most 50 megapixels, shrunk before OCR.
- **Lists of results:** capped, such as at most 100 scans.

## Input validation audit

Every request field was checked for a type and a maximum size. `tests/test_input_bounds.py` repeats the check against the API's own OpenAPI description on every test run, so a new field without a limit fails the tests. Removing a limit on purpose made it fail, as it should.

| Found | Fixed |
|---|---|
| Skin concerns: a list with no maximum length | At most 20 (repeats are dropped anyway) |
| Reordering a routine: a list of product IDs with no maximum | At most 200 |
| Time zones in three requests: text with no maximum length | At most 64 characters, and still checked against the list of real zones |
| No limit on request body size | The limits above |

Already in place, and confirmed:
- Every JSON body refuses fields it doesn't know.
- Text is trimmed and length-checked.
- Fixed choices are enums.
- IDs in paths are UUIDs.
- Dates are checked against what's allowed, such as a plan starting at most 54 days ahead.
- Another person's product, routine, scan or plan answers 404, never 403, so IDs don't reveal what exists (D-019).

## Logs

- **No secrets in the access log.** Uvicorn's access log records each request's path and query string. Google's sign-in callback carries a one-time code in its query string, so that query string is replaced with `[redacted]` (`test_google_sign_in_codes_are_kept_out_of_the_access_log`). The code was already single-use and useless without the PKCE verifier, but it shouldn't be in a log file.
- **No tokens or Google replies.** The API never logs them.
- **No hidden 500 details.** A 500 error tells the client nothing more than "Internal Server Error"; the traceback stays in the server log.
- **No API map in a deployment.** The interactive docs (`/docs`, `/redoc`, `/openapi.json`) are only served while developing (`test_the_api_docs_are_only_served_while_developing`).

## Your data

Both are under You → Your data in the app (D-060):
- **`GET /account/export`:** everything DewBetter holds about you, as one JSON file, readable without DewBetter:
  - the profile, products, routines, clashes and scans
  - plans, with their questions and the planner's trace
  - the calendar settings and the events sent to Google

  It never includes a password hash, a token, or other people's data (`test_account.py`).
- **`DELETE /account`:** asks for the password again. Google comes first: the DewBetter calendar is removed if you choose, and Google's access is ended. Then every row you own is deleted. If Google can't remove the calendar, nothing is deleted, so you can try again.

## The MCP server

Other agents, such as Claude Code or Claude Desktop, can call DewBetter's ingredient checks through a local MCP server (`backend/app/mcp_server/`, D-064). The risk is the agent itself: a model that may be wrong, or misled by text it read somewhere else. So the server is built to be safe whatever the agent asks.

- **What it can reach:** the ingredient tables and the cited rules, nothing else. No tool takes an account, an email or an ID, so it never queries people's profiles, products, scans, plans or tokens. It doesn't call Ollama or Google.
- **Read-only, enforced by Postgres:** the tools are annotated read-only, but annotations are hints a client may ignore. The server's connection sets `default_transaction_read_only=on`, so Postgres refuses any write from it (a test in `backend/tests/mcp_server/` tries an insert).
- **How it's reached:** over stdio, as a child process of the client on the same machine. It opens no network port, so nothing else can connect to it.
- **Bounded input:** the API's limits apply. A list is at most 10,000 characters, with at most 20 concerns and 100 names to avoid; an ingredient name is at most 200 characters. The SDK refuses anything larger before the tool runs. A test checks that every argument has a description and a limit.
- **Errors:** written by DewBetter, saying what to do next. They never repeat what the caller sent or an exception's text. An unexpected failure reaches the client only as "Error executing tool" and the tool's name; the traceback stays on the server's stderr.
- **Logs:** stderr only, one line per call: the tool, the outcome, the time and counts. Never the ingredient text, names or the profile that was passed in.
- **No secrets in `.mcp.json`:** it's committed. The server reads `DATABASE_URL` from `backend/.env`, like the API. Claude Code asks before starting a project's server for the first time.

## Scanners

Run with `make audit`. Results on 2026-12-23. A few advisories are accepted, each with its reason, where the code they affect never runs on people's data and no compatible fix exists yet. Each is removed as soon as a fix ships.

| Scanner | Result |
|---|---|
| pip-audit, all pinned Python packages | One advisory, accepted: CVE-2026-137940, a crash in Pillow's `ImageMath` divide and modulo on a crafted TIFF. DewBetter never calls `ImageMath`, and a test keeps it that way (`test_pillow_imagemath_is_never_used`). No fixed Pillow exists yet; 13.0.0 is the latest. CI skips only this ID. |
| npm audit, the app's packages | Checked by `mobile/scripts/audit.mjs`, which fails on any high or critical advisory not on its short list. The 2026-12-23 advisories:<br>- **Fixed with scoped `overrides` in `package.json`:** `css-select`, `css-what` and `domutils` under `react-native-svg` (its CSS parser, a separate entry the app doesn't import), and `minimatch` under Expo's build fingerprint tool.<br>- **Accepted:** `plist` (GHSA-rwwr-mcmf-whxp), used only by Expo's Xcode tooling on the Mac to read the project's own files. Its fix is ESM-only, and the package that loads it can't, which breaks `expo prebuild`.<br>- **Checked:** the app's JavaScript bundle is byte-identical before and after the overrides, so nothing on the phone changed. `expo prebuild` and Expo's fingerprint tool still run. |
| gitleaks, the whole git history | One finding, not a secret: the European Commission's public CosIng search key, which their website publishes in its own config. It's listed in `.gitleaksignore` with that reason. |

## Not done, and why

- **Rate limits are per process,** as above.
- **Creating an account says if the email is taken.** Hiding it means sending email instead of answering, which DewBetter has no free way to do. The rate limit slows anyone trying to find accounts this way.
- **No two-factor sign-in, no way to change the password, and no list of signed-in devices to sign out of.**
- **`/metrics` is open.** In a deployment, keep it on a private network or behind the proxy.
- **The development setup has no HTTPS.** It runs on this Mac only (`localhost`). A deployment needs HTTPS in front, and Google requires it for connecting on a real phone.
- **No security event log**, such as failed sign-ins over time, beyond the access log.
- **The MCP server's read-only setting is on its connection, not a separate database role.** Code in the server could turn it off; a caller can't, because no tool runs SQL it's sent. A role with only `SELECT` on the ingredient tables would be stronger, and is the next step if the server is ever run for other people.
- **The MCP server has no sign-in.** It holds no one's data and runs only as a local child process of its client. Serving it over HTTP would need OAuth first.
