# End-to-end tests

[Maestro](https://maestro.dev) flows that tap through the real app in the iOS simulator, against the real API. Why Maestro, and what the flows have caught so far: `DECISION_LOG.md` D-044.

| Flow | What it checks |
|---|---|
| `01-onboarding-and-typed-scan.yaml` | Welcome → account (live password counter) → skin questions → avoid list with a reason → the scan sheet opens → a typed list (a misspelling, fragrance, an acid, a junk line) → the summary strip and flags, one flag expanded with its source → confirm "Read as GLYCERIN?" with one tap → save to the shelf without the junk line |
| `02-photo-scan.yaml` | Pick a real label photo; the dew reader, then the results (upload, OCR, cleanup model, matching); the scan appears under Recent scans on Today |
| `03-products-and-routine.yaml` | A new account starts empty; two products added through Scan → Type → Save; the toast names the new clash; the product page shows it with its source; a routine with both every other evening, where the week strip says they fit |
| `04-offline.yaml` | With the API stopped: still signed in; the shelf, a product page and routines from the cache, with the offline banner; typing a list says you're offline |
| `05-google-calendar.yaml` | Against a pretend Google on this Mac: say no, allow only one permission, connect, change a usual time, have Google end access, see the reconnect card, reconnect, disconnect |
| `06-plan-my-week.yaml` | Two clashing products, both every other evening, in a routine; Plan my week proposes 7 evenings with the clash kept apart and one question (a turn that can't fit); answer it, approve, read the trace, and see tonight's session on Today. No Google Calendar involved |
| `07-your-data.yaml` | Download a copy of your data (the share sheet opens with the file), then delete the account: a wrong password is refused, the right one ends on the welcome screen |

`subflows/` holds the steps the flows share: sign up a fresh user (skipping the profile questions), add a product through the scan sheet, dismiss iOS's "Save Password?" sheet.

## One-time setup

1. **Maestro CLI.** Follow the install steps at [docs.maestro.dev](https://docs.maestro.dev/getting-started/installing-maestro). It needs Java 17 or newer; set `JAVA_HOME` if `java -version` shows an older one. To turn off its usage analytics, set `MAESTRO_CLI_NO_ANALYTICS=1` (the Makefile does).
2. **Expo Go in a booted iOS simulator.** `make mobile-start`, then press `i`, installs and opens it.
3. **The test photo,** for flow 02:

   ```bash
   mobile/e2e/add-test-photo.sh
   ```

   It adds one Open Beauty Facts ingredient photo (CC BY-SA, from the Phase 6 evaluation set) to the booted simulator. Flow 02 picks the newest photo in the library, so run this again if you add other photos later.

## Running

Start the API (`make backend-dev`), Ollama, and the Expo dev server (`make mobile-start`). Then, from the repo root:

```bash
make e2e            # flows 01 to 03, about 2.5 minutes
```

Then stop the API and run the offline flow, which reuses the account flow 03 created:

```bash
make e2e-offline    # flow 04
```

The calendar flow never touches the real Google. It needs the pretend one, and the API pointed at it, in two terminals:

```bash
make fake-google
make backend-fake-google   # instead of make backend-dev
make e2e-calendar          # flow 05
```

The planning flow needs the API with the rules planner, so the week is the same on every run (the model itself is measured by `make evaluate-planner`):

```bash
PLANNER=rules make backend-dev   # instead of make backend-dev
make e2e-plan                    # flow 06, about a minute
```

The data flow deletes the account it creates, so it runs on its own:

```bash
make e2e-data                    # flow 07, about 40 seconds
```

Running the flows many times in an hour from one Mac hits the API's rate limits (creating accounts, deleting them). Start the API with `RATE_LIMITS_ENABLED=false` for repeated runs.

Screenshots of every checked screen, and the screen at any failure, are saved under `~/.maestro/tests/`. Pass `--test-output-dir <dir>` to `maestro test` to put them somewhere else.

## Notes

- **The app URL.** The flows open `${EXPO_URL}`, by default `exp://127.0.0.1:8081?__expo_disable_fab=1`. The query flag is the one the Expo CLI adds when it opens the simulator. It hides Expo Go's floating tools button, which otherwise covers the top-right corner of the app.
- **Test accounts.** Each flow registers a new random account in the development database. They're ordinary users and can be deleted.
- **Selectors.** Elements are found by `testID`, or by the text VoiceOver reads. Tabs have `tab-today`, `tab-shelf`, `tab-scan`, `tab-routines` and `tab-you`. A card or row that is one button reads as one element: a shelf card reads "AHA toner, 2 ingredients, 1 clash" (plus ", new" just after saving), a flag card "Caution: Exfoliating acid: …", an unrecognised ingredient "Made in France: not recognized". When a flow can't find something, `maestro hierarchy` prints what it can see.
- **The keyboard.** Single-line fields close the keyboard on Return (`pressKey: Enter`). Tapping any button also closes it.
- **The first screenshot.** Expo Go fades its own loading overlay out over the app's first screen, so flow 01 waits for animations to end before its welcome screenshot.
