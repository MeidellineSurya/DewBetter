"""A small, real ingredient database for tests.

Tests can't load all 30,000 CosIng rows into every rolled-back transaction, and must not
invent ingredients either. So this module copies a few dozen real rows, unchanged, out of the
committed CosIng snapshot into a temporary snapshot of the same format, plus the Annex III
entries for a few fragrance allergens. Loading that through the real importer gives tests the
real names, aliases, CAS numbers and rules.toml groups.
"""

import csv
import gzip
import io
from pathlib import Path

from app.ingredients.importer import ANNEX_III_SNAPSHOT, INVENTORY_SNAPSHOT

SAMPLE_INCI_NAMES = {
    # everyday ingredients
    "AQUA",
    "WATER",
    "GLYCERIN",
    "NIACINAMIDE",
    "BUTYLENE GLYCOL",
    "SODIUM HYALURONATE",
    "DIMETHICONE",
    "PHENOXYETHANOL",
    "METHYLPARABEN",
    "ETHYLPARABEN",
    "SQUALANE",
    "TOCOPHEROL",
    "SODIUM CHLORIDE",
    "SODIUM CHLORITE",
    "ALCOHOL DENAT.",
    # every member of a rules.toml group that CosIng lists (the loader insists on them)
    "RETINOL",
    "RETINOIC ACID",
    "TAZAROTENE",
    "GLYCOLIC ACID",
    "LACTIC ACID",
    "HYDROXYCAPRYLIC ACID",
    "HYDROXYCAPRIC ACID",
    "SALICYLIC ACID",
    "BENZOYL PEROXIDE",
    "PARFUM",
    "AROMA",
    # near misses the rules deliberately leave out
    "RETINAL",
    "RETINYL PALMITATE",
    "CITRIC ACID",
    "MANDELIC ACID",
    "ASCORBIC ACID",
    # fragrance allergens: three found by name, one only by CAS number
    "LINALOOL",
    "LIMONENE",
    "BENZYL ALCOHOL",
    "EUGENYL ACETATE",
    # names that test aliases and slashes
    "SALIX ALBA BARK EXTRACT",  # INCI USA name SALIX ALBA (WILLOW) BARK EXTRACT
    "CI 77891",
    "TITANIUM DIOXIDE",  # CI 77891's USA name is another ingredient's INCI name
    "LACTOBACILLUS",
    "LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRATE",  # listed twice
}
# Annex III entries to copy: 45 benzyl alcohol, 84 linalool, 88 limonene, 368 eugenyl
# acetate (named only by its chemical name), and 2a thioglycolic acid, which is restricted
# but not a fragrance allergen, so it must not be tagged.
SAMPLE_ANNEX_REFERENCES = {"45", "84", "88", "368", "2a"}


def write_sample_snapshot(directory: Path) -> tuple[Path, Path]:
    """Write the sample inventory and Annex III files; return their paths."""
    with gzip.open(INVENTORY_SNAPSHOT, "rt", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = [row for row in reader if row["inci_name"] in SAMPLE_INCI_NAMES]
        fields = reader.fieldnames
    inventory = directory / "ingredients_sample.csv.gz"
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    inventory.write_bytes(gzip.compress(buffer.getvalue().encode("utf-8")))

    text = gzip.decompress(ANNEX_III_SNAPSHOT.read_bytes()).decode("utf-8-sig")
    annex_rows = list(csv.reader(io.StringIO(text)))
    header = next(i for i, row in enumerate(annex_rows) if row and row[0] == "Reference Number")
    kept = annex_rows[: header + 1] + [
        row for row in annex_rows[header + 1 :] if row and row[0] in SAMPLE_ANNEX_REFERENCES
    ]
    annex = directory / "annex_iii_sample.csv.gz"
    buffer = io.StringIO()
    csv.writer(buffer).writerows(kept)
    annex.write_bytes(gzip.compress(buffer.getvalue().encode("utf-8")))
    return inventory, annex
