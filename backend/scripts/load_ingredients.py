"""Load the CosIng snapshot and app/ingredients/rules.toml into the database (D-025, D-026).

Run from backend/:  .venv/bin/python scripts/load_ingredients.py
Uses DATABASE_URL, like the API. Safe to run again: rows are updated in place, so IDs and
users' saved matches survive. Run it after editing rules.toml or taking a new snapshot.

In one transaction, so a failure leaves the database as it was:
1. upsert the ingredients and their never-together pairs (app/ingredients/importer.py)
2. re-match every saved ingredient list and avoided ingredient, since aliases or names may
   have changed, and recompute every user's derived product conflicts
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.ingredients.analysis import rematch_everything  # noqa: E402
from app.ingredients.importer import load  # noqa: E402
from app.ingredients.rules import get_rules  # noqa: E402


def main() -> None:
    started = time.perf_counter()
    with SessionLocal() as db:
        report = load(db, get_rules())
        lines, avoided = rematch_everything(db)
        db.commit()

    print(f"CosIng ingredients: {report.cosing_rows}")
    print(f"  merged duplicate INCI names: {len(report.merged_duplicate_names)}")
    print(f"Curated ingredients: {report.curated_rows}")
    print(
        "Ingredients tagged per group: "
        + ", ".join(f"{group} {count}" for group, count in report.tagged.items())
    )
    for line in report.allergens_matched_by_cas:
        print(f"  allergen found by CAS number: {line}")
    for line in report.unmatched_allergens:
        print(f"  WARNING allergen not found, so not tagged: {line}")
    print(
        f"Interaction pairs: {report.interaction_pairs} "
        f"({report.removed_interaction_pairs} stale pairs removed)"
    )
    print(f"Re-matched {lines} product ingredient lines and {avoided} avoided ingredients")
    print(f"Done in {time.perf_counter() - started:.1f} s")


if __name__ == "__main__":
    main()
