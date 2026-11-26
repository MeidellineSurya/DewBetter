# End-to-end tests

[Maestro](https://maestro.dev) flows that tap through the real app in the iOS simulator, against the real API. Why Maestro, and what the flows have caught so far: `DECISION_LOG.md` D-044.

| Flow | What it checks |
|---|---|
| `01-onboarding-and-typed-scan.yaml` | Create an account, set up a skin profile, scan a typed list (with a misspelling and a junk line), read the flags, save it as a product |
| `02-photo-scan.yaml` | Pick a real label photo; upload, OCR, cleanup model and matching; the scan appears under Recent scans |
| `03-products-and-routine.yaml` | A new account starts empty; two products get a never-together mark; a routine gets an every-other-evening rule |
| `04-offline.yaml` | With the API stopped: still signed in, cached products, product page and routines shown with an offline notice; a scan fails with a clear message |

`subflows/` holds the steps the flows share: sign up a fresh user, add a product, dismiss iOS's "Save Password?" sheet.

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

Screenshots of every checked screen, and the screen at any failure, are saved under `~/.maestro/tests/`. Pass `--test-output-dir <dir>` to `maestro test` to put them somewhere else.

## Notes

- **The app URL.** The flows open `${EXPO_URL}`, by default `exp://127.0.0.1:8081?__expo_disable_fab=1`. The query flag is the one the Expo CLI adds when it opens the simulator. It hides Expo Go's floating tools button, which otherwise covers the top-right corner of the app.
- **Test accounts.** Each flow registers a new random account in the development database. They're ordinary users and can be deleted.
- **Selectors.** Elements are found by `testID`, or by the text VoiceOver reads. A list row reads as one element, for example "AHA toner, 2 ingredients, 1 clash"; a tab reads "Products, tab, 2 of 5". When a flow can't find something, `maestro hierarchy` prints what it can see.
- **The keyboard.** Single-line fields close the keyboard on Return (`pressKey: Enter`). Multiline fields need a swipe; tapping any button also closes it.
