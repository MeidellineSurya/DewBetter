# Security

What DewBetter protects, how, and what it doesn't do yet. Phase 11 ("security pass") checked every item here; the decisions behind them are DECISION_LOG.md D-057 to D-060. Each claim below has a test, named in brackets.

## What's stored, and how it's protected

| Data | Protection |
|---|---|
| Passwords | Hashed with argon2id, never stored or logged in plain form. Signing in to an unknown email takes as long as a wrong password, so timing doesn't reveal which accounts exist (D-018). |
| Access tokens | Signed JWTs (HS256, the algorithm pinned), valid 15 minutes (D-017). Outside development the API refuses to start without a random signing secret of at least 32 characters (`test_config.py`). |
| DewBetter refresh tokens | Only their SHA-256 hash is stored. Each works once and is replaced on use (D-017). |
| Google refresh and access tokens, and the sign-in's PKCE verifier | Encrypted with Fernet before they're stored (D-051). |
| Notes people write about themselves: why they avoid an ingredient, product notes, their own never-together notes, and the wishes they give the planner with what was read from them | Encrypted with Fernet (D-057, D-062). The API returns them as written (`test_encryption_at_rest.py`). |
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

## Scanners

Run with `make audit`. Results on 2026-12-06:

| Scanner | Result |
|---|---|
| pip-audit, all pinned Python packages | No known vulnerabilities |
| npm audit, the app's packages | Six found. Three were fixed by updating within their allowed versions, all in development tools: `ws` (the dev server), `cross-spawn` (a Windows-only bug) and `terser` (the bundler). Three moderate ones remain, in `minimatch` inside Expo's build fingerprint tool; the only fix offered is downgrading to Expo SDK 52, so they're accepted until an Expo update. None of the six is in code that ships in the app. |
| gitleaks, the whole git history | One finding, not a secret: the European Commission's public CosIng search key, which their website publishes in its own config. It's listed in `.gitleaksignore` with that reason. |

## Not done, and why

- **Rate limits are per process,** as above.
- **Creating an account says if the email is taken.** Hiding it means sending email instead of answering, which DewBetter has no free way to do. The rate limit slows anyone trying to find accounts this way.
- **No two-factor sign-in, no way to change the password, and no list of signed-in devices to sign out of.**
- **`/metrics` is open.** In a deployment, keep it on a private network or behind the proxy.
- **The development setup has no HTTPS.** It runs on this Mac only (`localhost`). A deployment needs HTTPS in front, and Google requires it for connecting on a real phone.
- **No security event log**, such as failed sign-ins over time, beyond the access log.
