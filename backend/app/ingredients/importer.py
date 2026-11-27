"""Loading the CosIng snapshot and rules.toml into the database (DECISION_LOG.md D-025, D-026).

Run through scripts/load_ingredients.py. Safe to run again at any time: ingredients are
updated in place (matched by CosIng ID, or by name for curated rows), so their IDs, and
every product's links to them, survive a reload.

Steps:
1. read the inventory snapshot and the Annex III export          read_inventory, read_annex_iii
2. work out every ingredient's aliases and group tags             plan_ingredients
3. write the ingredients, then the never-together pairs           load
4. re-match every saved ingredient list and recompute conflicts   load (via the caller's hooks)
"""

import csv
import gzip
import io
import re
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import product as cartesian
from pathlib import Path

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ingredients.names import normalize_name
from app.ingredients.rules import Rules
from app.models import Ingredient, IngredientInteraction
from app.models.choices import IngredientSource
from app.models.common import ordered_pair

SNAPSHOT_DIR = Path(__file__).resolve().parents[2] / "data" / "cosing"
INVENTORY_SNAPSHOT = SNAPSHOT_DIR / "ingredients_2026-11-05.csv.gz"
ANNEX_III_SNAPSHOT = SNAPSHOT_DIR / "annex_iii_2026-11-05.csv.gz"

ANNEX_III_GROUP = "eu_fragrance_allergen"
# Annex III entries carrying this condition are the fragrance allergens labels must name:
# "...must be indicated in the list of ingredients ... when its concentration exceeds
# 0,001 % in leave-on products and 0,01 % in rinse-off products".
_LABEL_LISTING_THRESHOLD = re.compile(r"0[.,]001\s*%")
# INN names carry a status suffix, sometimes with a mismatched bracket: "retinol [INN:BAN]".
_INN_SUFFIX = re.compile(r"\s*\[.*$")


class LoadError(ValueError):
    """The snapshot and rules.toml don't fit together, e.g. a group member is missing."""


@dataclass
class CosingEntry:
    cosing_id: int
    inci_name: str
    aliases: list[str]
    functions: list[str]
    cas_no: str | None
    description: str | None


@dataclass
class AnnexAllergen:
    reference: str  # Annex III entry number, e.g. "71" for eugenol
    names: list[str]
    cas_numbers: list[str]


@dataclass
class PlannedIngredient:
    """One row as it will be written."""

    source: IngredientSource
    inci_name: str
    cosing_id: int | None = None
    aliases: set[str] = field(default_factory=set)
    functions: list[str] = field(default_factory=list)
    tags: set[str] = field(default_factory=set)
    cas_no: str | None = None
    description: str | None = None
    citation: str | None = None


@dataclass
class LoadReport:
    cosing_rows: int = 0
    merged_duplicate_names: list[str] = field(default_factory=list)
    curated_rows: int = 0
    tagged: dict[str, int] = field(default_factory=dict)
    # Annex III allergen entries whose names matched nothing, found by CAS number instead.
    allergens_matched_by_cas: list[str] = field(default_factory=list)
    # Entries that matched no ingredient by name or CAS number, so aren't tagged.
    unmatched_allergens: list[str] = field(default_factory=list)
    interaction_pairs: int = 0
    removed_interaction_pairs: int = 0


# --- 1. reading the snapshots ------------------------------------------------------------------


def _split(value: str, separator: str) -> list[str]:
    return [part.strip() for part in value.split(separator) if part.strip()]


def read_inventory(path: Path = INVENTORY_SNAPSHOT) -> tuple[list[CosingEntry], list[str]]:
    """The CosIng inventory, one entry per INCI name, plus the names that had to be merged.

    CosIng lists 12 INCI names twice under different substance IDs (all of them rare peptides
    and ferments). The database has one row per name, so those are merged: the lowest ID is
    kept, and their aliases and functions are combined.
    """
    by_name: dict[str, CosingEntry] = {}
    merged: list[str] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            name = row["inci_name"]
            aliases = _split(row["inci_usa_name"], ";")
            if row["inn_name"]:
                aliases.append(_INN_SUFFIX.sub("", row["inn_name"]))
            entry = CosingEntry(
                cosing_id=int(row["cosing_id"]),
                inci_name=name,
                aliases=[a for a in aliases if normalize_name(a) != normalize_name(name)],
                functions=list(dict.fromkeys(_split(row["functions"], "|"))),
                cas_no=row["cas_no"] or None,
                description=row["description"] or None,
            )
            existing = by_name.get(name)
            if existing is None:
                by_name[name] = entry
                continue
            merged.append(name)
            keep, other = sorted((existing, entry), key=lambda e: e.cosing_id)
            keep.aliases = list(dict.fromkeys(keep.aliases + other.aliases))
            keep.functions = list(dict.fromkeys(keep.functions + other.functions))
            keep.cas_no = keep.cas_no or other.cas_no
            keep.description = keep.description or other.description
            by_name[name] = keep
    return list(by_name.values()), sorted(set(merged))


def _cas_numbers(value: str) -> list[str]:
    # One cell may hold several, e.g. "8028-48-6 / 97766-30-8".
    return re.findall(r"\d{2,7}-\d{2}-\d", value)


def read_annex_iii(path: Path = ANNEX_III_SNAPSHOT) -> list[AnnexAllergen]:
    """The fragrance allergens from the official Annex III export.

    The export starts with a few title lines; the real header row begins "Reference Number".
    An entry can name several ingredients, separated by ";" (or "," in one entry).
    """
    text = gzip.decompress(path.read_bytes()).decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    header_index = next(i for i, row in enumerate(rows) if row and row[0] == "Reference Number")
    header = rows[header_index]
    allergens = []
    for values in rows[header_index + 1 :]:
        if len(values) < len(header):
            continue
        entry = dict(zip(header, values, strict=True))
        conditions = entry["Other"] + " " + entry["Wording of conditions of use and warnings"]
        if not _LABEL_LISTING_THRESHOLD.search(conditions):
            continue
        names = []
        for part in _split(entry["Name of Common Ingredients Glossary"], ";"):
            # "Narcissus Jonquilla Extract, Narcissus Tazetta Extract" is two names, but
            # "Phenol, 2-methoxy-4-(2-propenyl)-, acetate" is one: only split on a comma
            # when every piece looks like a whole ingredient name, i.e. has a space in it.
            pieces = _split(part, ",")
            names += pieces if all(" " in p for p in pieces) else [part]
        allergens.append(
            AnnexAllergen(
                reference=entry["Reference Number"],
                names=[n for n in names if n != "-"],
                cas_numbers=_cas_numbers(entry["CAS Number"]),
            )
        )
    return allergens


# --- 2. planning the rows ----------------------------------------------------------------------


def plan_ingredients(
    inventory: list[CosingEntry], allergens: list[AnnexAllergen], rules: Rules, report: LoadReport
) -> dict[str, PlannedIngredient]:
    """Every row to write, keyed by INCI name, with aliases and tags filled in."""
    planned: dict[str, PlannedIngredient] = {}
    for entry in inventory:
        planned[entry.inci_name] = PlannedIngredient(
            source=IngredientSource.COSING,
            inci_name=entry.inci_name,
            cosing_id=entry.cosing_id,
            aliases=set(entry.aliases),
            functions=entry.functions,
            cas_no=entry.cas_no,
            description=entry.description,
        )
    report.cosing_rows = len(planned)

    for curated in rules.curated_ingredients:
        if curated.inci_name in planned:
            raise LoadError(
                f"CosIng now lists {curated.inci_name}; remove it from curated_ingredients"
            )
        planned[curated.inci_name] = PlannedIngredient(
            source=IngredientSource.CURATED,
            inci_name=curated.inci_name,
            cas_no=curated.cas_no,
            description=curated.description,
            citation=rules.citation(curated.sources),
        )
        report.curated_rows += 1

    for curated in rules.curated_aliases:
        if curated.inci_name not in planned:
            raise LoadError(f"curated_aliases: no ingredient named {curated.inci_name}")
        planned[curated.inci_name].aliases.update(curated.aliases)

    for group in rules.groups.values():
        if group.from_annex_iii:
            members = _annex_members(allergens, planned, report)
        else:
            missing = sorted(group.members - planned.keys())
            if missing:
                raise LoadError(f"groups.{group.name}: not in the database: {missing}")
            members = group.members
        for name in members:
            planned[name].tags.add(group.name)
        report.tagged[group.name] = len(members)
    return planned


def _annex_members(
    allergens: list[AnnexAllergen], planned: dict[str, PlannedIngredient], report: LoadReport
) -> set[str]:
    """INCI names of the Annex III fragrance allergens: by name first, then by CAS number.

    No fuzzy matching here: this is reference data, so every link must be exact. Names that
    match neither way are reported, not guessed.
    """
    by_name = {normalize_name(name): name for name in planned}
    by_cas: dict[str, set[str]] = defaultdict(set)
    for name, row in planned.items():
        for cas in _cas_numbers(row.cas_no or ""):
            by_cas[cas].add(name)

    members: set[str] = set()
    for allergen in allergens:
        label = f"Annex III/{allergen.reference}: {'; '.join(allergen.names) or '(no name)'}"
        found = {by_name[n] for n in map(normalize_name, allergen.names) if n in by_name}
        if not found:
            found = set().union(*(by_cas.get(cas, set()) for cas in allergen.cas_numbers))
            if found:
                report.allergens_matched_by_cas.append(f"{label} -> {', '.join(sorted(found))}")
        if found:
            members |= found
        else:
            report.unmatched_allergens.append(label)
    return members


# --- 3. writing --------------------------------------------------------------------------------

_BATCH = 2000


def _upsert(db: Session, rows: list[dict], conflict_column: str) -> None:
    for start in range(0, len(rows), _BATCH):
        statement = insert(Ingredient).values(rows[start : start + _BATCH])
        excluded = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=[conflict_column],
            set_={
                "inci_name": excluded.inci_name,
                "aliases": excluded.aliases,
                "functions": excluded.functions,
                "tags": excluded.tags,
                "cas_no": excluded.cas_no,
                "description": excluded.description,
                "citation": excluded.citation,
                # Set by hand: ON CONFLICT updates don't trigger the model's onupdate.
                "updated_at": func.now(),
            },
        )
        db.execute(statement)


def _row(plan: PlannedIngredient) -> dict:
    return {
        "source": plan.source,
        "cosing_id": plan.cosing_id,
        "inci_name": plan.inci_name,
        "aliases": sorted(plan.aliases),
        "functions": plan.functions,
        "tags": sorted(plan.tags),
        "cas_no": plan.cas_no,
        "description": plan.description,
        "citation": plan.citation,
    }


def _write_interactions(
    db: Session, rules: Rules, planned: dict[str, PlannedIngredient], report: LoadReport
) -> None:
    """One row per ingredient pair per rule. Pairs no rule produces any more are deleted,
    which also deletes the product conflicts derived from them (foreign key cascade)."""
    ids = dict(db.execute(select(Ingredient.inci_name, Ingredient.id)).all())
    members: dict[str, set[str]] = defaultdict(set)
    for name, plan in planned.items():
        for tag in plan.tags:
            members[tag].add(name)

    wanted: dict[tuple, dict] = {}
    for rule in rules.interactions:
        for first, second in cartesian(
            sorted(members[rule.groups[0]]), sorted(members[rule.groups[1]])
        ):
            if first == second:
                continue  # an ingredient in both groups doesn't clash with itself
            pair = ordered_pair(ids[first], ids[second])
            if pair in wanted:
                raise LoadError(f"Two interaction rules both cover {first} and {second}")
            wanted[pair] = {
                "ingredient_a_id": pair[0],
                "ingredient_b_id": pair[1],
                "kind": rule.kind,
                "reason": rule.reason,
                "interpretation": rule.interpretation,
                "source": rules.citation(rule.sources),
            }

    if wanted:
        statement = insert(IngredientInteraction).values(list(wanted.values()))
        statement = statement.on_conflict_do_update(
            index_elements=["ingredient_a_id", "ingredient_b_id"],
            set_={
                "kind": statement.excluded.kind,
                "reason": statement.excluded.reason,
                "interpretation": statement.excluded.interpretation,
                "source": statement.excluded.source,
                "updated_at": func.now(),
            },
        )
        db.execute(statement)

    pair_columns = tuple_(
        IngredientInteraction.ingredient_a_id, IngredientInteraction.ingredient_b_id
    )
    stale = delete(IngredientInteraction)
    if wanted:
        stale = stale.where(pair_columns.not_in(list(wanted)))
    report.removed_interaction_pairs = db.execute(stale).rowcount
    report.interaction_pairs = len(wanted)


def load(
    db: Session,
    rules: Rules,
    inventory_path: Path = INVENTORY_SNAPSHOT,
    annex_path: Path = ANNEX_III_SNAPSHOT,
) -> LoadReport:
    """Write the ingredient database and its interactions. Doesn't commit."""
    report = LoadReport()
    inventory, report.merged_duplicate_names = read_inventory(inventory_path)
    planned = plan_ingredients(inventory, read_annex_iii(annex_path), rules, report)

    rows = [_row(plan) for plan in planned.values()]
    _upsert(db, [r for r in rows if r["source"] == IngredientSource.COSING], "cosing_id")
    _upsert(db, [r for r in rows if r["source"] == IngredientSource.CURATED], "inci_name")
    _write_interactions(db, rules, planned, report)
    return report
