# CosIng snapshot

The ingredient database behind DewBetter's matching (DECISION_LOG.md D-025).

## Source and licence

**Source:** European Commission, CosIng, the EU database of cosmetic ingredients:
<https://ec.europa.eu/growth/tools-databases/cosing/>

**Licence:** Creative Commons Attribution 4.0 International (CC BY 4.0). The European
Commission's reuse policy (Commission Decision 2011/833/EU) and its website legal notice
allow reuse of its content with acknowledgement of the source and an indication of changes.

> Contains data from the European Commission's CosIng database, © European Union,
> reused under CC BY 4.0. Changes are listed below.

CosIng's own disclaimer applies: it is an information tool, not a legal reference, and an
ingredient's presence in it doesn't mean it is safe or permitted in every product.

## Files

| File | Contents | Fetched |
|---|---|---|
| `ingredients_2026-11-05.csv.gz` | Every **Active** entry of the CosIng Inventory of Ingredients: 30,396 rows | 2026-11-05 |
| `annex_iii_2026-11-05.csv.gz` | The official Annex III export (substances allowed only with restrictions), byte for byte | 2026-11-05 (CosIng's "last update" date: 2026-10-13) |

Both were fetched by `backend/scripts/fetch_cosing.py`, which says exactly how.

## Changes from the source

In the inventory file:
- Only entries with status Active are included (inactive and withdrawn ones are left out).
- Only these fields are kept, renamed: `cosing_id` (CosIng substance ID), `inci_name`,
  `inci_usa_name`, `common_glossary_name`, `inn_name`, `ph_eur_name`, `functions`, `cas_no`,
  `ec_no`, `description`.
- Fields that CosIng returns as lists are joined with `|`. Empty values and `-` placeholders
  are dropped.

When loaded into the database (`backend/scripts/load_ingredients.py`):
- The 12 INCI names that CosIng lists twice, under different substance IDs, are merged into
  one row each, keeping the lowest ID.
- INCI USA names and INN names become aliases; Ph. Eur. (Latin) names are not used.
- A few curated additions are made, each with its own citation, in
  `backend/app/ingredients/rules.toml`: two prescription retinoids CosIng doesn't list
  (adapalene, trifarotene) and label names it lacks (FRAGRANCE for PARFUM, FLAVOR for AROMA,
  TRETINOIN for RETINOIC ACID).
- From Annex III, only the 81 fragrance allergens that labels must name (above 0.001% in
  leave-on and 0.01% in rinse-off products) are used, to tag the matching ingredients.

## Refreshing

```bash
cd backend
.venv/bin/python scripts/fetch_cosing.py      # writes new files named with today's date
# point INVENTORY_SNAPSHOT and ANNEX_III_SNAPSHOT in app/ingredients/importer.py at them
.venv/bin/python scripts/load_ingredients.py  # updates rows in place; IDs survive
```

The loader stops with an error if a `rules.toml` group member is no longer in CosIng, and it
reports any Annex III allergen it can't find by name or CAS number.
