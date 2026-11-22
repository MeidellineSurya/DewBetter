"""Paths and shared helpers for the ml/ scripts.

The scripts reuse the backend's OCR, splitter and matcher code, so the data and the
evaluation go through exactly what the API runs. The dependency only points one way:
ml/ imports backend/, never the reverse (DECISION_LOG.md D-001).
"""

import csv
import gzip
import json
import sys
import uuid
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ML_DIR.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DATA_DIR = ML_DIR / "data"
RAW_DIR = DATA_DIR / "raw"  # downloads, not committed
GENERATED_DIR = DATA_DIR / "generated"  # training data, not committed (regenerable)
REAL_DIR = DATA_DIR / "real"  # the hand-corrected real-photo evaluation set
RESULTS_DIR = ML_DIR / "results"  # evaluation reports, committed

from app.ingredients.importer import (  # noqa: E402
    LoadReport,
    plan_ingredients,
    read_annex_iii,
    read_inventory,
)
from app.ingredients.matcher import IndexedIngredient, IngredientMatcher  # noqa: E402
from app.ingredients.rules import get_rules  # noqa: E402


@lru_cache
def cosing_matcher() -> IngredientMatcher:
    """The API's matcher, built straight from the CosIng snapshot without a database."""
    planned = plan_ingredients(read_inventory()[0], read_annex_iii(), get_rules(), LoadReport())
    return IngredientMatcher(
        [
            IndexedIngredient(uuid.uuid5(uuid.NAMESPACE_OID, name), name, tuple(sorted(p.aliases)))
            for name, p in planned.items()
        ],
        fuzzy_threshold=0.75,
    )


def read_obf_products(path: Path) -> Iterator[dict[str, str]]:
    """Rows of the Open Beauty Facts CSV export: tab-separated, unquoted, UTF-8."""
    csv.field_size_limit(10**8)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        yield from csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE)


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]
