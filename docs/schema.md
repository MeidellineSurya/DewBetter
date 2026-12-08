# Database schema

Twenty-one tables in Postgres 17, created by the Alembic migrations in `backend/alembic/versions/`. Models live in `backend/app/models/`. The decisions behind the design are in `DECISION_LOG.md`, entries D-010 to D-016, plus D-017 for refresh tokens D-025 to D-029 for the ingredient database and matching, D-051 to D-052 for Google Calendar, and D-054, D-056 and D-062 for plans.

## Relationships

```mermaid
erDiagram
    users ||--o| skin_profiles : has
    skin_profiles ||--o{ avoided_ingredients : lists
    users ||--o{ routines : owns
    users ||--o{ products : owns
    routines ||--o{ product_schedule_rules : contains
    products ||--o{ product_schedule_rules : "scheduled by"
    products ||--o{ product_ingredients : "made of"
    ingredients |o--o{ product_ingredients : "matched to"
    ingredients |o--o{ avoided_ingredients : "matched to"
    ingredients ||--o{ ingredient_interactions : "pair a and b"
    ingredient_interactions |o--o{ product_conflicts : derives
    products ||--o{ product_conflicts : "pair a and b"
    users ||--o{ scans : submits
    products |o--o{ scans : "saved as"
    users ||--o{ calendar_sync_log : logs
    users ||--o{ refresh_tokens : "signed in with"
    product_schedule_rules |o--o{ calendar_sync_log : wrote
    users ||--o| google_connections : "connected to"
    users ||--o{ google_connect_attempts : "connecting"
    users ||--o| calendar_preferences : "usual times"
    users ||--o{ plans : "plans a week"
    plans ||--o{ plan_sessions : "mornings and evenings"
    plan_sessions ||--o{ plan_uses : "products in order"
    product_schedule_rules |o--o{ plan_uses : "placed by"
    plans ||--o{ plan_questions : asks
    plans ||--o{ plan_steps : "traced by"
```

## Tables

| Table | Owned by | Purpose |
|---|---|---|
| `users` | | Account. Email stored lowercase. |
| `skin_profiles` | user, exactly one | Skin type, sensitivity, concerns. Drives personalized flags. |
| `avoided_ingredients` | skin profile | Ingredients the user reacts to, as typed, plus the matched ingredient and how it was matched. |
| `routines` | user, any number | Named set of products. Active routines are scheduled together. |
| `products` | user | Private, editable product. Needn't be a known brand. |
| `product_ingredients` | product | Ingredient list in label order. Keeps the raw name even when unmatched; a matched line records the method (exact, alias, fuzzy) and score. |
| `product_schedule_rules` | user | A product's place in a routine: time of day, frequency, and `position` in the routine's application order. |
| `ingredients` | shared | 30,382 ingredients from the EU CosIng inventory, plus a few curated rows that cite their source. Holds aliases, CosIng functions, CAS number, and group tags from `rules.toml`. Loaded by `scripts/load_ingredients.py`. |
| `ingredient_interactions` | shared | Never-together rules between two ingredients, each with a citation. The source's `reason` and DewBetter's `interpretation` (where the rule goes further than the source) are stored apart. Generated from the group rules in `rules.toml`: 31 pairs. |
| `product_conflicts` | user | Never-together marks between two products, derived or user-declared. |
| `scans` | user | Submitted ingredient text, from OCR or typed, with the ingredient list taken from it and how: by the cleanup model, by the splitter, or by the splitter as a fallback. Photos are never stored. |
| `calendar_sync_log` | user | Append-only record of every event sent to Google Calendar. |
| `google_connections` | user, at most one | The Google connection: status, both tokens encrypted, granted permissions, and the DewBetter calendar's ID. Has a refresh token exactly while connected. |
| `google_connect_attempts` | user | Sign-ins with Google in progress: a hash of `state`, the PKCE verifier encrypted. Deleted once used. |
| `calendar_preferences` | user, at most one | Usual morning and evening times, and the time zone they are in. |
| `refresh_tokens` | user | SHA-256 hashes of issued refresh tokens, each usable once. |
| `plans` | user | A week's plan: 7 days from `first_day`, its status (drafting, review, approved, discarded, failed), who planned it (the assistant or the rules), the usual times and zone it used, the busy times read from Google and the turns the person agreed to skip (both JSON), the person's wishes as written and as read (both encrypted, D-062), and whether it's in Google Calendar. The latest approved plan covering a day is the schedule for that day. |
| `plan_sessions` | plan | One morning or evening: its start time, who set it (usual, planner, person), and its Google event while it has one. |
| `plan_uses` | plan session | One product in a session, in application order, with its rule and copies of the product and routine names. |
| `plan_questions` | plan | A question for the person: what it's about, the choices (JSON, with the edits each makes), and the answer. |
| `plan_steps` | plan | The planner's trace, append-only: notes, model replies with timing and tokens, tool calls with arguments and results, reminders, and the person's answers. |

Deleting a user deletes every row they own. The shared ingredient tables are untouched.

## How routine rules map to the schema

| Rule | Where it lives |
|---|---|
| Retinol every other night | `product_schedule_rules`: `time_of_day = pm`, `frequency_kind = every_n_days`, `every_n_days = 2` |
| Vitamin C mornings only | `product_schedule_rules`: `time_of_day = am` |
| Exfoliant on Mondays and Thursdays | `product_schedule_rules`: `frequency_kind = weekdays`, `weekdays = {0, 3}` (0 is Monday) |
| Never retinol on the same day as an exfoliant | `ingredient_interactions` row between the two ingredients with `kind = avoid_same_day`. Any two of the user's products containing them get a derived `product_conflicts` row. |
| "I never use these two together" | `product_conflicts` row with `source = user` |

## Rules the database enforces

These are constraints in Postgres, not just API validation, and each one has a test in `backend/tests/schema/`.

- **Fixed choices:** skin type, concerns, time of day, frequency kind, interaction kind, scan input method, and calendar action and status are each limited to known values.
- **Frequency shape:** each frequency kind requires its own field and forbids the others. For example, "every N days" needs N of at least 2 and no weekday list.
- **One of each:** one skin profile per user, one rule per product per routine, one interaction per ingredient pair, and unique routine names per user.
- **Same owner:** every link between two user-owned rows must stay within one user. A schedule rule, conflict, scan or calendar entry can't point at another user's product, routine or rule. Composite foreign keys enforce this.
- **Pairs stored once:** interaction and conflict pairs are stored smallest ID first. Use `ordered_pair()` in `app/models/common.py`.
- **Conflict provenance:** a derived conflict must name its ingredient rule, and a user-declared one must not. Each pair allows one user-declared row and one derived row per rule.
- **Citations required:** every ingredient interaction must have a source, and so must every curated ingredient. A CosIng ingredient must carry its CosIng ID.
- **Match records:** a matched product or avoided ingredient records how it was matched (`exact`, `alias` or `fuzzy`) and a score above 0 and at most 1.
- **Cleanup recorded:** a scan's cleaned ingredient list always comes with the method that made it, and the reverse.
- **Failures explained:** a failed calendar write must record an error message.
- **Encrypted at rest:** avoided-ingredient reasons, product notes, never-together notes, a plan's wishes and their reading, Google's tokens and the PKCE verifier must hold an encrypted value (they start `gAAAAA`, as every Fernet value does) or nothing. The API encrypts them; the check catches any path that forgets (D-057).
- **Plans:** an approved plan has an approval time and nothing else does; a plan out of drafting says who planned it; a question is answered with a time of answering or not at all; one session per morning or evening of a plan.

The matcher's character n-gram vectors are not stored in the database. They are built in memory from the ingredient names in under half a second, and rebuilt whenever the table changes (DECISION_LOG.md D-027).
