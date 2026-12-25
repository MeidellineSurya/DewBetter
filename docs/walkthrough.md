# How DewBetter works

A guided tour for someone reviewing the project:
- what happens when a label is scanned, and when a week is planned
- what is decided by code and what by a model
- a five-minute demo
- the design questions people ask, with honest answers

Every claim points to its decision in `DECISION_LOG.md` (D-numbers) or to the measured results.

## The system

```mermaid
flowchart LR
    App["iPhone app<br/>Expo, React Native"] -->|HTTPS, JWT| API["FastAPI"]
    API --> DB[("Postgres 17")]
    API --> OCR["Tesseract<br/>(OCR)"]
    API --> Ollama["Ollama, on the same machine"]
    Ollama --- Clean["cleanup model<br/>Qwen2.5-0.5B, fine-tuned"]
    Ollama --- Plan["planning model<br/>qwen2.5:7b"]
    API -->|"busy times, after approval: events"| Google["Google Calendar"]
```

- **Everything runs free and locally.** Both models run in Ollama on the same Mac as the API; no paid API is called.
- **The app keeps a read-only copy for offline use** (D-041).
- **Other agents can use the ingredient checks** through a local MCP server (`backend/app/mcp_server/`, D-064). Claude Code or Claude Desktop can check a label or a pair of products, with the same flags and sources as the app. The server can't change anything: Postgres refuses writes from its connection, and no tool reads people's data.
- **Code layout:**
  - The backend is `backend/app/`: `api/` routes, `ingredients/` matching and flags, `ocr/`, `agent/` the planner, `calendar/` Google, `security/`, `mcp_server/` the MCP server.
  - The fine-tuning is in `ml/`.

## Following a photo scan

`POST /scans` (`backend/app/pipeline/`). On an M5, a whole scan takes 1.17 s typically (p50) and 3.80 s at p95, over 60 real label photos (D-038).

1. **Prepare the image** (37 ms p50): turn it upright from its EXIF tag and shrink it to at most 4,000 px (D-023).
2. **OCR** with Tesseract (256 ms p50). The photo is never stored, only its text (D-015).
3. **Clean up** with the fine-tuned model (843 ms p50): from the OCR text to a JSON list of ingredients.
   - Qwen2.5-0.5B was fine-tuned with QLoRA on a free Colab GPU. The training data was 4,643 examples made from 6,602 real ingredient lists from Open Beauty Facts, drawn as labels and read by the same Tesseract (D-032, D-033).
   - On 60 real photos checked by hand, it scores ingredient F1 0.752, against 0.646 for a rule-based splitter (D-035).
   - **Safeguards** (D-037):
     - Any entry that can't be read in the OCR text is dropped, because small models sometimes invent one.
     - If the model is down, slow or replies with something unusable, the splitter is used instead, so a scan never fails because of the model.
4. **Match each entry** to the EU's CosIng inventory, 30,382 ingredients (D-025, D-027): an exact name, then a known alias, then the closest spelling.
   - The closest spelling is found by character n-gram vectors with an edit-distance check. A neural sentence embedding was measured in the same place and lost: 44.5% against 90.6% right first time on misspelled names.
   - **The model never decides what an ingredient is** (D-031).
5. **Flags for this person** (D-029): rules from `rules.toml`, each with a cited source (AAD, FDA, EU regulation, a study), applied to the person's skin profile. Each flag says which of their answers it's shown because of. There is no score (D-048).

## Following "Plan my week"

`POST /plans`, then the planner runs in the background (`backend/app/agent/`, D-054).

1. **Gather the problem in code:** active routines and their rules, never-together pairs, each product's last use, and busy times read from Google through the Phase 9 tool.
   - **Wishes, if the person wrote any** (`wishes.py`, D-062). One model call lists them, each quoting the person's words. Code keeps a wish only if the quote is really in their text and its words name that product or day. Away days are then closed; light days, a product's morning or evening, and days to keep a product off become preferences.
2. **The model plans, a step at a time.** It calls one of nine tools at a time: read the routines, read busy times, get options for a product, schedule, unschedule, move a time, check the plan, ask the person, finish.
   - Every call is checked before it changes anything.
   - Every result says what is left to do, worked out by the checks.
3. **The checks are plain code** (`constraints.py`), tested without any model:
   - how often, and spacing (every N days counts from the last use)
   - morning or evening
   - clashes kept to separate days or sessions
   - busy times, sensible hours, and nothing in the past
4. **Ask instead of guessing.** When a rule can't be kept, the model calls `ask_person`.
   - The question's words and choices are written by code from the facts, never by the model, and every choice is tried on a copy of the plan first.
   - `finish` is refused while any problem is neither fixed nor asked about.
5. **The person reviews the whole week**, answers the questions and approves.
6. **Only then does Google get a copy,** written by plain code: exactly the sessions the person saw. The model has no tool that writes to Google.
7. **If the model fails** (Ollama down, or out of replies), a rules planner drives the same tools in a fixed order, and the plan says so.
8. **Every step is saved** (`plan_steps`): what the model said, each call with its arguments and its one-line reason, each result, and the person's answers. Read it in the app ("How this was planned"), at `GET /plans/{id}/trace`, or with `make plan-trace`.

## A five-minute demo

A one-minute recording of steps 2, 4 and 5 is in `docs/media/demo.mp4`.

1. **Account and profile (1 min).**
   - Create an account and answer the three skin questions: say sensitive skin and acne.
   - Add "Fragrance" to the avoid list with a reason.
   - Point out the lens: every scan is read through these answers.
2. **A scan (1 min).** Type or photograph a list that contains fragrance and glycolic acid.
   - Show the summary strip and a flag with its source and "shown because".
   - If there's a misreading, show "Read as GLYCERIN?" and confirm it with one tap.
3. **A clash (45 s).**
   - Save a retinol serum and the AHA toner as products. The toast names the new clash.
   - Open the product to show the cited reason, and DewBetter's own reading kept apart from the source's.
4. **Plan the week (1 min 15 s).**
   - Put both products in a routine, every other evening, and tap Plan my week.
   - Show the proposed week, with the pair kept apart and one question: two every-other-day products can't both have 4 turns in 7 days.
   - Answer it and approve. With Google connected, the week appears in a calendar called DewBetter.
5. **How it was planned (1 min).** Open the trace and walk through four steps:
   - the model reading the routines
   - `suggest_days` returning the only clash-free days
   - a refused call, if there is one, and the hint that fixed it
   - `ask_person`

   Then the line to close on: "the model chooses the order of work and when to ask; code decides what's allowed."

## Design questions, answered honestly

**Why fine-tune a 0.5B model instead of prompting a bigger one?**
- It runs locally, free, in under a second for most labels.
- On real photos it beats the rule-based splitter (F1 0.752 against 0.646).
- It's fine-tuned for one narrow job: reading a messy label into a list. It never judges what an ingredient is or whether it's safe.

**Why isn't the matching done by a language model?**
- The brief asked for deterministic matching: the same label gives the same flags every time.
- Every flag traces to a cited rule.
- A model judging ingredients could invent a risk or miss one, with no source to check.

**How do you know a plan is valid?**
- Code checks every change before it's made, and `finish` is refused while anything is left unresolved.
- Approval re-checks the whole week.
- The checks have their own tests, separate from the model, as the brief asked.

**Is the model actually better than the rules planner?**
- No, not on the 9 test weeks (D-055):
  - Both finished all 9.
  - The rules planner asked one question fewer, left out fewer turns, and is instant. The model took 14 seconds for a typical week.
  - On busy evenings the model tends to ask about leaving a product out, where the rules keep it in and offer a later time.
- **What the model does:** it chooses the order of work and when to ask. On weeks this small, a fixed order does as well.
- **Not one lucky run** (D-063): run again at temperature 0, every planner made the same choices. Sampled at 0.7 with five seeds, qwen2.5:7b finished 43 of 45 week-runs, failing only on the two busiest weeks.
- **Why keep it:** it's what the brief set out to explore, its trace shows real planning steps, and the measurement shows exactly what a small local model can be trusted with.
- **Where it does add something: wishes in the person's own words** (D-062). "I'm at a wedding all weekend, keep Friday light" becomes away Saturday and Sunday, and Friday light.
  - On the developer's 18 test sentences, qwen2.5:7b read all 18 exactly and invented no wish, because code checks each one against the person's words; the first version, without the checks, invented 62.
  - **On 10 sentences from other people, run once on frozen code, qwen2.5:7b read 2 exactly, and 13 wrong wishes got past the checks** (D-067). The checks stop words the person didn't write, not wrong readings of words they did: two beach days became away days, with no sunscreen on either.
  - **Two fixes followed** (D-068): a product isn't named by its day or time words, and an away day means no skincare at all. Two more were tried and dropped: each let in wrong wishes.
  - **On 20 sentences from 20 new people, run once on each reader, the fixed one read 10 exactly and the old one 8** (D-069). Two sentences in 20 could be chance, and wrong wishes past the checks went only from 22 to 21. On the 9 that hold a wish, each read 2 exactly, mostly because the day check drops a wish whose quoted words name no day. The fixes made the 3B models worse.
  - So the reading works on sentences like the ones it was built with, and not yet on how people really write. The fixes didn't change that measurably.
  - The model reads; code checks the reading and plans with it; the person sees it before approving.

**Where did the small models go wrong?**
- **Writing a tool call as text instead of making it.** These models either write or call in one reply.
- **Rewriting the same days in a loop,** when `schedule` replaced instead of adding.
- **Using a question to dodge work:** in the app, the 7B placed one turn of a serum, then asked about it, which would have let the person skip turns that fit. The checks now refuse that.
- **Llama 3.2 3B** finished 3 of 9 weeks; most of its calls had bad arguments.
- The tools were changed after measuring: hints in every result, lenient arguments, `schedule` adding. Those changes took qwen2.5:7b from 7 of 9 weeks to 9 of 9.

**Why a hand-written agent loop instead of LangGraph?**
- The loop is about 150 lines: send the conversation, run the call, record the step, repeat. Every line can be explained (D-009, D-054).
- LangGraph's main advantage is pausing mid-run for a person. Here the questions are part of the proposed week, so nothing needs to pause.

**Why does the model never write to Google?**
- A write to someone's real calendar shouldn't depend on a 7B model's choice of tool.
- The person approves the exact week, and plain code copies exactly that.

**How are Google tokens protected?**
- Only two permissions: busy times, and a calendar of DewBetter's own (D-051).
- The sign-in uses PKCE and a single-use state tied to the signed-in account.
- Tokens are encrypted with keys kept outside the database, and the database refuses unencrypted values in those columns (D-057).
- Disconnecting revokes the access.

**What would change for production?** (`docs/security.md`)
- Rate limits in a shared store instead of the API process.
- Planning in a job queue instead of the API process.
- HTTPS and a public address, which Google needs for sign-in on a real phone.
- A place to run Ollama, or the rule-based fallbacks, which are already built.
- The end-to-end flows in CI on a macOS runner.

**What did testing catch?** A few that changed the design:
- **The offline cache was shown to the next person to sign in on the same phone.** It's now cleared whenever a session starts or ends (D-040).
- **The question loophole above.**
- **A test that removed a schema limit on purpose:** it showed the input audit test really catches a missing limit (D-059).
- **The trial runs of the CI commands here,** before the first push: two `ml/` tests crashed instead of skipping without the training libraries (D-061).
- **The wishes evaluation:** the first reply shape had the 7B model inventing 62 wishes, so the shape changed and code now checks every wish against the person's words (D-062).
- **Recording the demo** (D-063):
  - **Fixed:** the model copied the prompt's list of dates into what it couldn't understand, and the review showed those dates as the person's words. Now only text the person wrote is shown back.
  - **Logged, not fixed:** when two clashing products can't both get every turn, the tools offer the second all of its turns or none, so a free evening can stay empty. It's the first fix after v1.0.

## Where to read more

- **README:** setup, the API, and the measured results.
- **`DECISION_LOG.md`:** every decision, with the alternatives rejected and why.
- **`docs/schema.md`:** the 21 tables and the rules the database enforces.
- **`docs/security.md`:** what's protected and how, the limits, and the audit.
- **`docs/benchmarks/`:** scan latency on the M5, the planner evaluation with full traces (once, and sampled over five seeds), how each model reads wishes, and the AI quality gate's runs in CI.
- **Tests:**
  - backend: 715 tests, 2 of which need the cleanup model
  - app: 46 tests
  - `ml/`: 28 tests
  - 7 end-to-end flows in `mobile/e2e/`
  - CI runs everything except the end-to-end flows and the model-dependent tests on every push, and the AI quality gate runs the real model when the AI's code changes
