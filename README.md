# DewBetter

[![CI](https://github.com/MeidellineSurya/DewBetter/actions/workflows/ci.yml/badge.svg)](https://github.com/MeidellineSurya/DewBetter/actions/workflows/ci.yml)

**Photograph a skincare label: DewBetter tells you which ingredients are wrong for your skin, with the source for each. Then it plans your week of routines around your calendar and what you tell it in your own words.**

<p>
  <img src="docs/media/flag.png" width="250" alt="Scan results for a label photo: fragrance flagged for sensitive skin, with its sources">
  <img src="docs/media/week.png" width="250" alt="A proposed week planned around &quot;I'm away Sunday. Keep Wednesday light.&quot;">
  <img src="docs/media/trace.png" width="250" alt="How the week was planned: the model's reading of the wishes, then each tool call">
</p>

▶ **[Watch the demo](docs/media/demo.mp4)** (about a minute): a label photo scanned and flagged, a week planned around "I'm away Sunday. Keep Wednesday light.", approved, and every step of how it was planned. Waits are sped up: planning took 24 s on the M5. It was recorded in the iOS simulator, which has no camera, so the label photo was imported into its photo library. The photo is from Open Beauty Facts (CC BY-SA).

## Does the AI earn its place?

Local models do three jobs here, and each was measured against something simpler:

- **Planning the week: mostly not.**
  - A ReAct agent (qwen2.5:7b, nine tools, a loop of about 150 lines) was measured against a plain rules planner on 9 test weeks. The rules matched or beat it on every week, and they're instant.
  - Run again at the app's settings, every plan came out the same. Sampled five times per week, the 7B finished 43 of 45 runs.
  - Code checks every rule, so the agent's plans are valid only because nothing else gets through. Details: [Routine planner](#routine-planner).
- **Reading what people write: only partly.**
  - "I'm away Sunday, keep Wednesday light" becomes wishes the planner keeps. One model call reads them, and code keeps a wish only if it traces back to the person's words.
  - On the developer's 18 test sentences, the first version invented 62 wishes. The final one reads all 18 exactly and invents none.
  - **On 10 sentences from other people, run once on frozen code, it read 2 exactly, and 13 wrong wishes got past the checks** (D-067). For example, it read two beach days as away days, which would drop the sunscreen the person asked for. The checks stop words the person didn't write, not wrong readings of words they did.
  - **Two fixes followed, then 20 sentences from 20 new people, run once on each reader: the fixed one read 10 exactly, the old one 8** (D-068, D-069). Two sentences in 20 could be chance, and wrong wishes past the checks went only from 22 to 21. On the 9 sentences that hold a wish, each read 2 exactly. Most missed wishes were dropped by the day check, because the words quoted for them named no day.
- **Cleaning up OCR text: yes.** A 0.5B model fine-tuned with QLoRA turns Tesseract's output into an ingredient list. On 60 real label photos checked by hand, it scores F1 0.752, against 0.646 for the rule-based splitter. A whole scan takes 1.17 s at p50 on an M5.

Anything that decides what's safe or allowed is plain code: ingredient matching, the flags and their sources, the planner's rules, and what's written to Google Calendar. Nothing reaches your calendar until you approve the week.

Whenever the planner or wish reader changes, CI runs the real model on both test sets and fails the change if it does worse than before ([AI quality gate](#ai-quality-gate)).

Everything runs on free tools: local Postgres, a local LLM via Ollama, free-tier GPUs for fine-tuning, and Google's free Calendar API quota. No paid API keys.

## Status

Built in phases. Each phase is reviewed before the next starts.

| Phase | Scope | Status |
|---|---|---|
| 1 | Repo scaffold, health check, latency metrics, decision log | Done |
| 2 | Database schema | Done |
| 3 | Auth + profile, product and routine CRUD | Done |
| 4 | OCR pipeline (Tesseract) | Done |
| 5 | Ingredient database + deterministic matching | Done |
| 6 | OCR-cleanup model fine-tuning (QLoRA) | Done |
| 7 | Full scan pipeline + latency benchmarks | Done |
| 8 | Mobile UI | Done. The live-viewfinder stretch goal isn't built yet |
| 9 | Google Calendar OAuth + read/write tools | Done. Checked with a real account |
| 10 | Agentic routine scheduler | Done |
| 11 | Security pass | Done |
| 12 | CI | Done |

**Performance:** measured on an Apple M5 with 16 GB, scanning 60 real label photos one at a time with the model already in memory (`docs/benchmarks/`):

| Stage | p50 | p95 |
|---|---|---|
| Image preparation | 37 ms | 116 ms |
| OCR (Tesseract) | 256 ms | 746 ms |
| OCR cleanup model (Ollama) | 843 ms | 4,286 ms |
| Ingredient matching and flags | 32 ms | 81 ms |
| **Whole photo scan** | **1.17 s** | **3.80 s** |

The cleanup model is the bottleneck. Its slowest scans are repetition loops that end in a fallback to the rule-based splitter. The first scan after the model unloads adds about 0.3 s of loading. These are measurements on one machine, not guarantees.

## Repository layout

```
backend/   FastAPI API, SQLAlchemy + Alembic, latency metrics. app/ingredients/ is the matching engine;
           data/cosing/ holds the ingredient data snapshot; app/agent/ is the routine planner;
           app/mcp_server/ is the read-only MCP server; app/demo/ is the public demo's web page;
           evals/ is the AI quality gate and its test sets.
mobile/    Expo (React Native, TypeScript) app
ml/        OCR-cleanup model: training data, QLoRA script, Colab notebook, evaluation. Own environment.
infra/     Local setup scripts; demo/ is the public demo's Docker Compose setup and deploy scripts
docs/      Design docs: walkthrough.md for a guided tour and demo, schema.md for the database,
           matching-evaluation.md for the matcher, security.md for what's protected and how,
           hosting.md for running the public demo.
DECISION_LOG.md   Every architecture decision, with the alternatives rejected and why
```

## Prerequisites (macOS, Apple Silicon)

- Native Homebrew at `/opt/homebrew` (see `DECISION_LOG.md` D-002)
- Python 3.12
- Postgres 17: `brew install postgresql@17 && brew services start postgresql@17`
- Tesseract 5: `brew install tesseract`. If it isn't on your PATH, set `TESSERACT_CMD` in `backend/.env`. Tests that need it are skipped, with a reason, when it's missing.
- Node 24 via fnm, pinned in `.node-version` (see the setup below)
- Xcode with an iOS simulator, or the Expo Go app on a phone

### fnm setup

```bash
brew install fnm
fnm install          # run in the repo root; installs the version in .node-version
fnm default system   # other projects keep using your global Node
```

Add to `~/.zshrc`:

```bash
eval "$(fnm env --use-on-cd --version-file-strategy=recursive --shell zsh)"
autoload -U add-zsh-hook && _fnm_rehash() { rehash } && add-zsh-hook chpwd _fnm_rehash
```

`recursive` makes subfolders like `mobile/` find the root `.node-version`, and switches back to the default when you leave the repo. The rehash hook stops zsh from reusing a cached path to the old `node` after fnm switches versions.

## Quickstart

```bash
make db-setup          # create the dewbetter role and databases
make backend-install   # create backend/.venv and install pinned dependencies
make encryption-key    # a key in backend/.env that encrypts notes and Google tokens (keep a copy)
make migrate           # apply database migrations
make load-ingredients  # load the 30,382 CosIng ingredients and the cited rules (a few seconds)
brew install ollama && brew services start ollama   # serves the OCR cleanup model (see ml/README.md step 7)
make backend-dev       # API on http://localhost:8000, interactive docs at /docs
make backend-test
make backend-coverage  # same tests, plus a line-coverage report for app/
```

The schema and API tests need Postgres running. They wipe and rebuild `dewbetter_test` on every run and refuse to touch any database whose name doesn't end in `_test`. Point them elsewhere with `TEST_DATABASE_URL`.

Outside development, the API refuses to start without a real signing secret:

```bash
APP_ENV=production JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" ...
```

Rerun `make load-ingredients` after editing `backend/app/ingredients/rules.toml`. `make evaluate-matching` measures the matcher's accuracy; the method and results are in `docs/matching-evaluation.md`.

After changing a model, generate and review a migration:

```bash
cd backend && .venv/bin/alembic revision --autogenerate -m "describe the change"
```

```bash
cd mobile && npm install
make mobile-ios        # build DewBetter as its own app in the iOS simulator (needs Xcode)
make mobile-start      # or run it inside Expo Go: press i for the iOS simulator
make mobile-check      # typecheck, lint and unit tests
make e2e               # tap through the app in the simulator (mobile/e2e/README.md)
```

On a physical phone, `localhost` means the phone itself. Point the app at your Mac instead:

```bash
EXPO_PUBLIC_API_URL=http://<your-mac-LAN-IP>:8000 npx expo start
```

and run the API with `--host 0.0.0.0`.

## Mobile app

Expo (React Native, TypeScript), run in Expo Go during development. Its look comes from the "DewBetter App Design" canvas: an ivory ground, a fern accent, Instrument Serif headings, Figtree text and DM Mono for ingredient names, with every value in `mobile/src/theme.ts` (`DECISION_LOG.md` D-046).

- **Tabs:** Today, Shelf, Routines and You. The raised button in the middle opens the scan sheet from anywhere (D-047).
- **Onboarding:** create an account (a live counter for the 12-character password), answer three skin questions, list anything you avoid with a reason, and see the "lens" every scan is read through.
- **Scan:** take a photo, choose one, or type the list. A photo shows a breathing dew drop while it's read (1 to 4 seconds; there is no fake progress bar).
- **Results:** no score (D-048).
  - A summary strip comes first: "1 to avoid · 2 cautions", the clash by product name, and how much was recognised.
  - Then the flags for your profile, each expanding to its explanation, what triggered it, its sources (AAD, FDA, EU…), and which of your answers it was shown because of.
  - Then clashes with your shelf, and the full list. A misread ingredient ("Read as GLYCERIN?") is confirmed with one tap.
- **Ingredient detail:** tap a recognised ingredient for its DewBetter group and sources, CosIng's functions in CosIng's own words, where it sits on the label, and the flags and never-together rules it's part of.
- **Shelf:** products as cards with clash counts and filters. A new product gets a toast that names what it clashes with. Never-together marks show DewBetter's own reading in a separate dashed note.
- **Routines:** each product has a time of day and a frequency, in an order you can change. A week strip shows whether clashing products can alternate.
- **Plan my week:** the planner proposes 7 days, day by day, with your busy times and any questions. You answer, approve, and can read how it was planned, step by step (see Routine planner below).
- **Today:** this morning's or tonight's session from your plan, at its planned time (or, before you plan, the routines' products), clashes worth a look, and recent scans.
- **Google Calendar:** connect, set your usual times, reconnect or disconnect, under You. Nothing is written to it until you approve a week.
- **Offline:** every screen keeps its last copy in SQLite and shows it, with its age, when the API can't be reached. Changes need the API (D-041).
- **Your data:** download a copy of everything as one file, or delete the account, under You.

The sign-in refresh token is kept in the iOS Keychain (D-040). What the design shows that isn't built yet, and why, is in D-049. Seven Maestro flows in `mobile/e2e/` cover onboarding, a real photo scan, products and routines, offline mode, Google Calendar against a pretend Google, planning a week, and downloading and deleting your data.

## Google Calendar

Optional, and off until it is set up. DewBetter asks for two permissions: when you're busy (time ranges, nothing else), and a calendar of its own to write to. Google tokens are encrypted in the database (D-051).

1. In the [Google Cloud console](https://console.cloud.google.com/), make a project, turn on the **Google Calendar API**, and set up **Google Auth Platform**: audience **External**, yourself as a **test user**, and the scopes `.../auth/calendar.freebusy` and `.../auth/calendar.app.created`.
2. Create a client of type **Web application** with the redirect URI `http://localhost:8000/calendar/google/callback`.
3. Put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `backend/.env`. The quickstart's `make encryption-key` already made the key that encrypts Google's tokens.
4. Restart the API, then connect in the app: You → Google Calendar. This works in the iOS simulator; a physical phone needs a public HTTPS address, because Google refuses local network addresses.

Approving a week copies its sessions to a calendar called DewBetter; nothing else in your Google account is changed.

To try it without a Google account, run `make fake-google` and `make backend-fake-google` instead. `backend/scripts/try_calendar.py` checks the tools against a connected account.

## Routine planner

**Plan my week** proposes the next 7 days: which products go on which mornings and evenings. It keeps each product's frequency, spacing and time of day, keeps never-together products apart, and plans around your busy times.

It is a ReAct-style agent with tool use, constraint checking and human-in-the-loop escalation (`backend/app/agent/`, DECISION_LOG.md D-054):

1. **The loop.** A local model in Ollama (qwen2.5:7b) is given nine tools and replies with one tool call at a time. The API runs the call and sends back the result. This repeats until the model calls `finish`, for at most 40 replies. The loop is about 150 lines of our own code, with no framework.
2. **The tools** read your routines and busy times, suggest the ways a product fits the week, schedule and unschedule products, move a session's time, check the plan, ask you a question, and finish.
3. **The checks are plain code, not the model.** Every change is checked before it's made: how often, spacing, morning or evening, clashes, busy times, sensible hours. So the plan never breaks a rule, whatever the model calls. `finish` is refused while any problem is neither fixed nor asked about.
4. **Asking instead of guessing.** When a rule can't be kept, for example an evening that's busy from 19:00 to midnight, the model calls `ask_person`. The question's words and choices come from the checks, so they state your calendar correctly, and each choice is tested before it's offered. The questions appear with the proposed week; you answer, then approve.
5. **Nothing reaches Google until you approve.** Then plain code copies exactly the sessions you saw. The model has no tool that writes to Google.
6. **If the model fails** (Ollama is down, or it runs out of replies), a rules planner makes the week with the same tools, and the plan says "Planned without the assistant". Set `PLANNER=rules` to use it always.

**The trace.** Every step is saved as it happens: each model reply with its time and token counts, each tool call with its arguments, the model's one-line reason and the result, any reminders, and your answers. Read it in the app ("How this was planned"), at `GET /plans/{id}/trace`, or with `make plan-trace`.

**Measured, not assumed** (`make evaluate-planner`, DECISION_LOG.md D-055). Each planner got the same 9 test weeks on the M5. Each week was built to test one thing: a clash, a busy evening, history, or a week that can't fit.

| Planner | Weeks finished | Questions | Turns left out | Model replies | Refused calls | Time, all 9 weeks |
|---|---|---|---|---|---|---|
| Rules planner | 9 of 9 | 5 | 8 | none | 0 | 0.4 s |
| **qwen2.5:7b** (the default) | **9 of 9** | 6 | 12 | 90 | 2 | 195 s: 14 s a week typically, 61 s at most |
| qwen2.5:3b | 8 of 9 | 7 | 14 | 124 | 0 | 146 s |
| llama3.2:3b | 3 of 9 | 1 | 7 | 143 | 72 | 131 s |

"Turns left out" counts the turns a plan's questions ask you to give up, in the weeks it finished. Seven of the rules planner's eight come from one week, where two daily products can't share a day; no plan can avoid those.

What this shows, honestly:

- **The rules planner is as good or better on these weeks,** and instant. The model's plans are valid only because the checks make anything else impossible.
- **The model's choices are sensible but not better.** It tends to ask about leaving a product out of a busy evening, where the rules planner keeps the product in and offers a later time.
- **It got here only after the tools were changed for it.** Every result now says what to do next, and arguments are read leniently. Before those changes, the same models finished 7 of 9 weeks at best, and a loophole let one ask a question instead of placing turns that fit. The checks now refuse that, and a test covers it.
- **Smaller models do worse.** qwen2.5:3b is faster but loops more; llama3.2:3b mostly sends calls that are refused.
- **It isn't the luck of one run** (D-063):
  - Run again at temperature 0, as the app runs, every planner made exactly the same choices on every week.
  - Sampled at temperature 0.7 with five seeds, qwen2.5:7b finished 43 of the 45 week-runs. Both failures ran out of replies on the two busiest weeks, where the app would fall back to the rules planner.
  - qwen2.5:3b finished 40 of 45, and llama3.2:3b 4 of 45.
- **A gap the demo recording found** (D-063): when two clashing products can't both get every turn, the tools offer the second product all of its turns or none. So a free evening can stay empty while the question offers only skipping the product. The gap is in the code, not the model, and it's the first fix after v1.0.

The agent is real and inspectable, but on weeks this size its value is in its trace and in showing what a small local model can and can't be trusted with.

**Wishes in your own words** (DECISION_LOG.md D-062) give the model a job the rules can't do. Before planning, you can write what to plan around: "I'm away Thursday to Saturday. Keep weekends light. Vitamin C in the mornings."

- **One call reads it.** The model lists each wish as one of four kinds (away days, light days, a product in the mornings or evenings, days to keep a product off), quoting the words it came from.
- **Code checks every wish.** It keeps one only if the quote is really in your text and its words name that product or day. Anything else is shown back as "couldn't use", never guessed.
- **Away days get no sessions.** The rest are preferences: the planner may not finish while one it could keep isn't kept. One the rules don't allow, like a toner due on Mondays, is explained instead.
- **You see what was understood before approving.** Without the model, the wishes are shown as not used.

Measured on the developer's 18 sentences, holding 27 wishes, for the reader as first shipped (v1) and after the fixes below (v2):

| Model | Sentences read exactly, v1 → v2 | Wishes missed | Wishes invented | Stopped by the checks |
|---|---|---|---|---|
| **qwen2.5:7b** | **18 → 18 of 18** | 0 → 0 | 0 → 0 | 4 → 5 |
| qwen2.5:3b | 15 → 14 of 18 | 4 → 6 | 0 → 3 | 9 → 7 |
| llama3.2:3b | 14 → 13 of 18 | 11 → 11 | 0 → 0 | 27 → 21 |

"Invented 0" for the 7B holds because of the checks. The first version, without them, had it inventing 62 wishes, for example away days for "no fragrance please". `make evaluate-wishes` runs these 18 and the first 10 from other people, below.

**Then 10 people who aren't developers wrote one sentence each,** for the same week and products. Each sentence's expected reading was written down before any model read it, and the test ran once on the reader as tagged (`--cases`, D-063, D-067):

| Model | Sentences read exactly | Wishes missed | Wishes invented, past the checks | Stopped by the checks |
|---|---|---|---|---|
| **qwen2.5:7b** | **2 of 10** | 8 of 20 | 13 | 12 |
| qwen2.5:3b | 3 of 10 | 13 of 20 | 21 | 14 |
| llama3.2:3b | 2 of 10 | 17 of 20 | 11 | 35 |

- **The checks catch made-up words, not wrong readings.** They confirm that a wish quotes the person and names a day or a product. They can't tell whether the kind or the days are right:
  - "going to the beach on tuesday and saturday… pls make sure i dont forget sunscreen" became two away days, with no sessions at all on those days.
  - "move my night serum to tuesday thursday saturday" kept the serum off exactly those days.
- **The product check was too loose:** "saturday and sunday night" named Night serum, through the word "night".
- **People asked for what the four kinds can't hold,** most often reminders (4 of 10) and moving a product to other days (3 of 10).
- **For the 7B, sentence by sentence:** four came out right or would give the same plan, four were clearly wrong, one took the other reading of a judgment call in the key, and one was partly wrong. D-067 lists every judgment call, so anyone can score them another way.

**Then two fixes** (D-068), chosen before the next sentences were read:

- **A product isn't named by its day or time words,** so "sunday night" no longer names Night serum.
- **The prompt says an away day means no skincare at all:** if the person will still use some products that day, it isn't away.
- On the first 10, the 7B went from 2 to 3 read exactly and from 13 to 9 invented. That's no longer a fair test, because the fixes were measured on them.
- **Two more fixes were tried and dropped.** A looser day check let "away next week" become away days, because "Monday" was in the same sentence. A kind for "a product only on some days" turned "make sure sunscreen is included" on Sunday into sunscreen only on Sunday.

**Then 20 more people wrote one sentence each** (D-069). None of them wrote or saw the first 10. The expected readings were committed before any model read the sentences, and each reader ran once:

| Model | v1: read exactly | v2: read exactly | Wishes missed (of 33), v1 → v2 | Invented, past the checks | Stopped by the checks |
|---|---|---|---|---|---|
| **qwen2.5:7b** | 8 of 20 | **10 of 20** | 29 → 29 | 22 → 21 | 25 → 26 |
| qwen2.5:3b | 9 of 20 | 5 of 20 | 31 → 32 | 10 → 40 | 31 → 20 |
| llama3.2:3b | 8 of 20 | 7 of 20 | 32 → 32 | 16 → 21 | 96 → 86 |

- **Two sentences in 20 is too few to call v2 better; it's no worse.** v1 read an overnight flight as away Thursday, and "make sure i dont forget sunscreen" on Sunday as sunscreen kept off Sunday. v2 read nothing in both, which is right. But v2 read a wedding on Saturday as an away day, which v1 didn't, so invented wishes went only from 22 to 21. On the 9 sentences that hold a wish, each reader read 2 exactly.
- **The day check now causes most misses: 21 of the 29.** In "wanna take it easy this week. can we pause aha and maybe vitamin c too?", the words quoted for the wish name no day, so the check drops it. Loosening the check lets back in the invented days it exists to stop.
- **Activities on named days are still read as away days,** like swimming on Monday, Wednesday and Friday evenings. Those days would get no sessions.
- **The fixes hurt the smaller models,** qwen2.5:3b most (10 → 40 invented). The app uses qwen2.5:7b.
- **The two rounds' exact rates can't be compared.** 11 of these 20 sentences ask for nothing the app can act on, where reading nothing is right, against 3 of the first 10. The fair comparison is v1 against v2 on the same 20.
- 9 of the 20 could be read two ways. D-069 lists the reading chosen for each.
- **These 20 are now seen too,** so measuring the next fixes needs new sentences from new people again.

## MCP server

Other agents can use DewBetter's ingredient checks through a small [MCP](https://modelcontextprotocol.io) server (`backend/app/mcp_server/`, DECISION_LOG.md D-064). Claude Code or Claude Desktop can then check a label in a conversation, with the same matching, flags and sources as the app. It needs no account: the skin profile is passed in each call, not read from anyone's data.

| | Name | What it answers |
|---|---|---|
| Tool | `check_ingredients` | Which entries in a list are recognised, the flags for a skin profile (sensitive, skin type, concerns, ingredients to avoid), and never-together pairs inside the list |
| Tool | `check_pair` | Never-together pairs between two products' lists |
| Tool | `lookup_ingredient` | One ingredient: other names, CosIng functions, DewBetter groups, flags for the profile given, and never-together rules |
| Resource | `dewbetter://rules` | Every group, flag and never-together rule, with its sources, as JSON |
| Prompt | `review_label` | Asks Claude to check the list you paste next and explain each finding with its source |

Every finding comes with its sources. As in the app, it's information, not medical advice.

**Why it can't change anything:**
- The tools only read the ingredient data and rules. There's no tool for accounts, saved products, plans or the calendar, and none calls a model.
- Each tool is annotated read-only, but annotations are only hints to the client. So the server's own database connection is opened read-only (`default_transaction_read_only=on`), and Postgres refuses any write from it. A test checks that an insert is refused.
- Inputs have the API's limits, and errors never pass on an exception's text. More in `docs/security.md`.

**Running it.** It needs Postgres, migrated, with `make load-ingredients` done. It doesn't need Ollama. A client starts it over stdio. `make mcp-server` starts it by hand; it then waits for a client on stdin and logs to stderr.

**Claude Code.** `.mcp.json` in the repo root registers it, with paths relative to the repo. It holds no secrets: the server reads `DATABASE_URL` from `backend/.env`, like the API.
1. Start Claude Code in the repo root. The first time, it asks whether to use the project's `dewbetter` server. Approve it.
2. `/mcp` shows whether it's connected, with its tools. `claude mcp get dewbetter` shows the configuration.
3. If you declined, `claude mcp reset-project-choices` makes it ask again.

If it can't start the server, add it with absolute paths instead:

```bash
claude mcp add --scope local dewbetter -- /path/to/DewBetter/backend/.venv/bin/python /path/to/DewBetter/backend/scripts/mcp_server.py
```

**Claude Desktop.** Add this to `~/Library/Application Support/Claude/claude_desktop_config.json`, with your own path to the repo, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "dewbetter": {
      "command": "/path/to/DewBetter/backend/.venv/bin/python",
      "args": ["/path/to/DewBetter/backend/scripts/mcp_server.py"]
    }
  }
}
```

**MCP Inspector.** `make mcp-inspect` opens the server in the Inspector, the MCP project's web page for calling a server's tools by hand. It needs Node, and `npx` downloads the Inspector the first time. It isn't part of the tests or CI: `backend/tests/mcp_server/` talks to the server through the SDK's own in-process client.

## Public demo

A small web page with the ingredient check that anyone can use without an account (`backend/app/demo/`, DECISION_LOG.md D-071). Check the sample label, a photo of a label, or a pasted ingredient list, optionally for a skin profile. The answer shows each flag with its message, why it's shown and links to its sources, and every name in label order. A name matched by spelling alone is shown as "Read as X?" for you to confirm. It isn't online yet: the Oracle Cloud Always Free server it's built for is waiting on free capacity.

**How it's built.** A separate small FastAPI app that reuses the scan's image preparation, Tesseract OCR and cleanup model, and the MCP server's checks. The matching, rules and planner aren't copied. When the model is slow, busy or down, the rule-based splitter reads the label, and the page says which one did. Docker Compose runs it with Postgres 17, Ollama and Caddy for HTTPS (`infra/demo/`).

**Why it's safe to leave open.** It has no accounts and keeps nothing a visitor sends. Its database role can only read the two ingredient tables, and its code can import only the ingredient check, the photo reading and the limits. Requests are rate-limited per visitor and overall, and the model reads one photo at a time. Details: `docs/security.md`.

**Running it.** `docs/hosting.md` covers deploying, updating, logs, rolling back and trying it on the Mac. Times measured so far are from Docker on the Mac, CPU only: 1.8 to 7.2 s for a photo the model read, and about 7 ms for a pasted list. The server's own numbers come once it's running.

## Security

What's protected, how, and what isn't done yet is in `docs/security.md`. In short:
- **Hashed or encrypted at rest.** Passwords are hashed with argon2id and DewBetter's refresh tokens with SHA-256. Google's tokens, the notes people write about themselves, and their wishes for the planner, with the trace that quotes them, are encrypted with keys kept outside the database, and the database refuses unencrypted values in those columns.
- **Rate-limited and size-capped.** Requests are rate-limited, per account for signing in, and request bodies have a maximum size.
- **Bounded input.** A test checks that every field a request can send has a maximum size.
- **Your data.** You can download it all, or delete the account (the password is asked again).
- **Read-only to other agents.** The MCP server's database connection refuses writes, and its tools never read people's data (D-064).
- **A public demo that holds nothing.** No accounts, nothing stored or logged, and a database role that can only read the ingredient tables (D-071).
- **Audited.** `make audit` checks the packages for known vulnerabilities and the git history for secrets.

## CI

GitHub Actions runs `.github/workflows/ci.yml` on every push to `main` and every pull request, in four parallel jobs (DECISION_LOG.md D-061):

- **Backend:** lint, the tests against Postgres 17 with Tesseract, a check that the migrations match the models, and pip-audit.
- **ml:** lint and tests.
- **App:** typecheck, lint, tests, a full iOS bundle as a build check, and npm audit.
- **Secrets:** gitleaks over the whole history.

Every action is pinned to a commit, and the workflow can only read the repository. The end-to-end flows and the tests that need Ollama's models run on the Mac only; those tests skip themselves elsewhere. The model's own evaluations run in CI in a second workflow, the AI quality gate below.

## AI quality gate

The tests above use a scripted fake model, so they can't tell when a prompt gets worse. `.github/workflows/ai-quality.yml` runs the real one (`backend/evals/`, DECISION_LOG.md D-066).

Whenever a pull request or a push to `main` changes the AI's code (`backend/app/agent/`, `backend/evals/`, the settings or the packages), GitHub runs qwen2.5:7b in Ollama on its CPU runners. It runs both test sets and compares the result with `backend/evals/baseline.json`:

| Test set | The gate fails if | Baseline |
|---|---|---|
| Wishes: 28 sentences, the developer's 18 and the first 10 from other people | any wish is invented on the developer's 18, more are invented across all 28, more than 1 fewer sentence is read exactly, or the app's checks stop more than 6 extra readings | 21 of 28 exact, 17 invented (none on the developer's 18), 15 stopped |
| Planner: the 9 test weeks | fewer weeks finish, or, on the weeks finished in both, the plans ask more questions or leave out more than 1 extra turn | 9 of 9 finished, 7 questions, 13 turns left out |

- **It caught 7 of 10 deliberately broken prompts.** `backend/evals/mutants.py` breaks the prompts on purpose, in memory: it removes a step, blanks the tool descriptions, or tells the reader to guess.
  - **Caught:** all 4 breaks of the wish reader, and the 3 planner breaks that lost a week.
  - **Missed:** two breaks removed the planner's steps and changed no more than an empty line did, because on these weeks the tools' `next` lists carry the plan. One break's effect depended on the processor.
- **The tolerance is measured, not chosen.** 7 harmless edits (the controls) change only whitespace. The most any of them moved a number became that number's tolerance, so those 7 pass by design:
  - planner: 1 turn left out
  - wishes: 1 fewer sentence read exactly and 6 more readings stopped, all from changes on the 10 sentences other people wrote. On the developer's 18, whitespace changed nothing.
- **On 3 more harmless edits, kept out of setting the tolerance, it failed 2** (D-070). Each added one space to the planner's prompt, and the planner used up its 40 replies on the six-product week without finishing it. Unchanged code finishes it in 21. The week really didn't finish, but the change that caused it means nothing, so the planner part of the gate can fail a harmless change. Allowing an unfinished week would let 2 of its 3 catches through, so the tolerance stayed. The wish reader's edit passed.
- **Every runner uses the same CPU code.** GitHub's runners mix processors with and without AVX-512, and Ollama loads a different build of llama.cpp for each. The two builds gave different plans on unchanged code. Every job now runs the AVX2 build and checks that it did. After that, unchanged code gave the same result in 10 runs on 4 processor models.
- **The baseline is recorded on GitHub's runners, not the Mac.** On CPU the planner asks 7 questions and leaves out 13 turns; on the M5 it asks 6 and leaves out 12. On the first 10 wish sentences from other people, the reader invents 17 wishes on CPU and 9 on the M5.
- **Why invented wishes have two rules:** "none, ever" can't pass on the sentences other people wrote, where the reader still invents, so a gate with that rule would always fail and be ignored. It still holds on the developer's 18.
- **It takes** 12 to 14 minutes for the 28 wish sentences and 27 to 53 for the planner, run in parallel.
- **Why "stopped by the checks" is a rule:** the first mutant run on the Mac missed a prompt that told the model to guess wishes. The model guessed 7, and the app's checks stopped them all, so the person's result looked perfect. The model was still worse, and the gate now says so.
- **Run it by hand:**
  - with Ollama running: `make ai-gate`, and `make ai-mutants` to break the prompts
  - from GitHub's Actions tab: record a new baseline (`write_baseline`), run each test set 3 times (`noise`), or run the broken prompts (`mutants`)
  - to judge a mutants run's downloaded reports again, for example after changing a tolerance: `cd backend && .venv/bin/python -m evals.mutants --tally <folder>`
- **When a change makes the AI better,** record a new baseline from the Actions tab and commit it, so the gain can't quietly be lost later.

**Limits.** The test sets are small and mostly written by the developer, and so are the broken prompts. The planner's weeks rarely need the prompt's steps, so removing a step can go unnoticed. Its busiest week can fail on one extra space, so the planner part can fail a harmless change. The gate detects the AI getting worse than its baseline. It doesn't show that the baseline is good. Details and results: DECISION_LOG.md D-066 and D-070, and `docs/benchmarks/ai-gate-2026-12-24.json` and `ai-gate-2026-12-25.json`.

## API so far

Interactive docs with request and response schemas are at `/docs` while the API runs. To call protected endpoints there, register or log in, then paste the `access_token` into "Authorize".

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness: the process is up. Never touches the database. |
| `GET /health/ready` | Readiness: runs `SELECT 1`. Returns 503 if the database is unreachable. |
| `GET /metrics` | Prometheus text format: per-stage and per-route latency histograms, stage error counts. |
| `GET /metrics/latency` | JSON p50/p95 per pipeline stage over the last 1000 samples. |
| `POST /auth/register` | Create an account. Returns an access and refresh token pair. |
| `POST /auth/login` | Exchange email and password for a token pair. |
| `POST /auth/refresh` | Exchange a refresh token for a new pair. Each refresh token works once. |
| `POST /auth/logout` | Revoke a refresh token. |
| `GET /auth/me` | The signed-in user. |
| `GET`, `PUT /profile` | Read, or create and replace, the skin profile. |
| `GET`, `POST /products` | List or add products. |
| `GET`, `PATCH`, `DELETE /products/{id}` | Read, partly update, or delete one product. Saving an ingredient list matches each entry to the ingredient database. |
| `GET /products/{id}/analysis` | Personalized flags for the product, and never-together findings within it and against your other products. |
| `GET`, `POST /routines` | List or add routines. |
| `GET`, `PATCH`, `DELETE /routines/{id}` | Read, rename or deactivate, or delete one routine. |
| `PUT`, `DELETE /routines/{id}/products/{product_id}` | Add a product to a routine with its schedule rule, change the rule, or remove it. A new product goes last. |
| `PUT /routines/{id}/order` | Set the order products are applied in. Must list every product in the routine once. |
| `POST /scans` | Upload a label photo, as multipart field `image`. Runs OCR, saves the raw text, and returns it with its analysis: matches, personalized flags, never-together findings. |
| `POST /scans/text` | The same for a typed or pasted ingredient list. |
| `GET /scans`, `GET /scans/{id}` | Your recent scans, newest first; or one scan, analysed again against your current profile and products. |
| `GET`, `POST /conflicts` | Never-together marks between your products: derived from ingredient rules, or declared by you. |
| `GET /calendar`, `PUT /calendar/preferences` | Google connection status and usual times; change the usual times. |
| `POST /calendar/google/start`, `POST …/complete`, `POST …/disconnect` | Connect Google Calendar (D-051), and end the connection, optionally removing the DewBetter calendar. |
| `GET /calendar/google/callback` | Where Google sends the browser. Only passes the answer on to the app. |
| `GET /calendar/busy` | When your main Google calendar is busy: time ranges only, at most 31 days. |
| `GET /ingredients/{id}` | One ingredient: other names with their sources, CosIng functions, DewBetter groups with sources, and the flags (for your profile) and never-together rules it's part of. |
| `DELETE /conflicts/{id}` | Remove a mark you declared. Derived marks change with the products' ingredients. |
| `POST /plans` | Start a draft for 7 days from a date (today by default), with any wishes in your own words. Answers 202 at once; the planner runs in the background. |
| `GET /plans/{id}`, `GET /plans/current` | A plan: its days, sessions, busy times and questions, and the planner's progress while drafting. Or the approved plan in force today. |
| `POST /plans/{id}/answers` | Answer one of the plan's questions. |
| `POST /plans/{id}/approve`, `POST /plans/{id}/copy` | Approve the week; it's copied to Google Calendar in the background if connected. Copy again after a failure. |
| `GET /plans/{id}/trace` | Every step of how the plan was made. |
| `GET /account/export` | Everything DewBetter holds about you, as one JSON file. |
| `DELETE /account` | Delete the account and everything in it. Needs the password, and handles Google first. |

Every endpoint except health, metrics, the first four auth routes and Google's callback needs `Authorization: Bearer <access_token>`.

## OCR-cleanup model

Photo scans go OCR, then the cleanup model, then matching. The model runs in Ollama, a separate local program, so the API never loads it. If Ollama is down, slow, or replies with something unusable, the scan falls back to the rule-based splitter and still succeeds. Each scan records which was used (`cleanup_method`). Set `OCR_CLEANUP=splitter` to run without Ollama.


`ml/` fine-tunes Qwen2.5-0.5B-Instruct with QLoRA to turn noisy OCR text into a JSON ingredient list; the deterministic matcher still decides what each entry is. Training data comes from real Open Beauty Facts ingredient lists (ODbL), rendered and read by Tesseract, and training runs on a free Colab or Kaggle GPU. On 60 real label photos with hand-checked answers, the fine-tuned model scores ingredient F1 0.752, against 0.646 for the rule-based splitter. These are accuracy figures only; latency is measured in Phase 7. Details are in `ml/README.md` and `ml/results/README.md`.

## Ingredient data and rules

Ingredient names come from the European Commission's CosIng database, © European Union, reused under CC BY 4.0; see `backend/data/cosing/README.md` for attribution and changes. Every never-together rule and personalized flag cites its source (AAD, FDA, EU Regulation 2023/1545, a peer-reviewed study) in `backend/app/ingredients/rules.toml`. The flags are information, not medical advice, and say only what their sources say.
