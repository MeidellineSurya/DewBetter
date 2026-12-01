# Database schema

Sixteen tables in Postgres 17, created by the Alembic migrations in `backend/alembic/versions/`. Models live in `backend/app/models/`. The decisions behind the design are in `DECISION_LOG.md`, entries D-010 to D-016, plus D-017 for refresh tokens D-025 to D-029 for the ingredient database and matching, and D-051 to D-052 for Google Calendar.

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

## Not in the schema yet

| Missing | Arrives in |
|---|---|
| Agent runs and reasoning traces | Phase 10 |

The matcher's character n-gram vectors are not stored in the database. They are built in memory from the ingredient names in under half a second, and rebuilt whenever the table changes (DECISION_LOG.md D-027).
