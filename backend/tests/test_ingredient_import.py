"""Loading the real CosIng sample and rules.toml into the test database."""

import copy
import tomllib
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingredients.analysis import rematch_everything
from app.ingredients.importer import LoadError, LoadReport, load
from app.ingredients.rules import RULES_PATH, get_rules, parse_rules
from app.models import Ingredient, IngredientInteraction, ProductConflict, ProductIngredient
from app.models.choices import IngredientSource, InteractionKind
from tests.schema.helpers import assert_rejected, make_product, make_user


def by_name(db: Session, inci_name: str) -> Ingredient:
    return db.scalar(select(Ingredient).where(Ingredient.inci_name == inci_name))


def pair_kinds(db: Session) -> dict[frozenset[str], str]:
    rows = db.scalars(select(IngredientInteraction))
    names = dict(db.execute(select(Ingredient.id, Ingredient.inci_name)).all())
    return {frozenset({names[r.ingredient_a_id], names[r.ingredient_b_id]}): r.kind for r in rows}


def test_cosing_rows_are_copied_with_their_id_functions_and_aliases(
    db: Session, ingredient_db: LoadReport
) -> None:
    glycerin = by_name(db, "GLYCERIN")

    assert glycerin.source == IngredientSource.COSING
    assert glycerin.cosing_id == 34040
    assert "HUMECTANT" in glycerin.functions
    assert glycerin.aliases == ["glycerol"]  # its INN
    assert glycerin.citation is None


def test_a_name_listed_twice_in_cosing_becomes_one_row(
    db: Session, ingredient_db: LoadReport
) -> None:
    name = "LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRATE"

    assert ingredient_db.merged_duplicate_names == [name]
    assert db.scalar(select(func.count()).where(Ingredient.inci_name == name)) == 1


def test_curated_rows_and_aliases_carry_citations(db: Session, ingredient_db: LoadReport) -> None:
    adapalene = by_name(db, "ADAPALENE")

    assert adapalene.source == IngredientSource.CURATED
    assert adapalene.cosing_id is None
    assert "pubchem.ncbi.nlm.nih.gov/compound/60164" in adapalene.citation
    assert "TRETINOIN" in by_name(db, "RETINOIC ACID").aliases
    assert "FRAGRANCE" in by_name(db, "PARFUM").aliases


def test_group_tags(db: Session, ingredient_db: LoadReport) -> None:
    assert by_name(db, "RETINOL").tags == ["retinoid"]
    assert by_name(db, "RETINOIC ACID").tags == ["retinoid", "tretinoin"]
    assert by_name(db, "SALICYLIC ACID").tags == ["exfoliating_acid"]
    for left_out in ("RETINAL", "RETINYL PALMITATE", "CITRIC ACID", "MANDELIC ACID"):
        assert by_name(db, left_out).tags == [], left_out


def test_fragrance_allergens_are_tagged_from_annex_iii(
    db: Session, ingredient_db: LoadReport
) -> None:
    for name in ("LINALOOL", "LIMONENE", "BENZYL ALCOHOL"):
        assert by_name(db, name).tags == ["eu_fragrance_allergen"], name
    # Annex III names this one only by its chemical name; its CAS number finds it.
    assert by_name(db, "EUGENYL ACETATE").tags == ["eu_fragrance_allergen"]
    assert ingredient_db.allergens_matched_by_cas == [
        "Annex III/368: Phenol, 2-methoxy- 4-(2-propenyl)-, acetate -> EUGENYL ACETATE"
    ]
    assert ingredient_db.unmatched_allergens == []


def test_each_rule_becomes_one_row_per_ingredient_pair(
    db: Session, ingredient_db: LoadReport
) -> None:
    kinds = pair_kinds(db)

    # 5 retinoids x 5 acids + benzoyl peroxide x 5 acids + tretinoin x benzoyl peroxide.
    assert ingredient_db.interaction_pairs == 31 == len(kinds)
    assert kinds[frozenset({"RETINOL", "GLYCOLIC ACID"})] == InteractionKind.AVOID_SAME_DAY
    assert kinds[frozenset({"ADAPALENE", "SALICYLIC ACID"})] == InteractionKind.AVOID_SAME_DAY
    assert kinds[frozenset({"BENZOYL PEROXIDE", "LACTIC ACID"})] == InteractionKind.AVOID_SAME_DAY
    assert (
        kinds[frozenset({"RETINOIC ACID", "BENZOYL PEROXIDE"})]
        == InteractionKind.AVOID_SAME_SESSION
    )
    # Not in any source: no rule.
    assert frozenset({"ADAPALENE", "BENZOYL PEROXIDE"}) not in kinds
    assert frozenset({"RETINOL", "BENZOYL PEROXIDE"}) not in kinds
    assert frozenset({"ASCORBIC ACID", "NIACINAMIDE"}) not in kinds


def test_an_interaction_row_explains_itself_and_cites_its_source(
    db: Session, ingredient_db: LoadReport
) -> None:
    retinol, glycolic = by_name(db, "RETINOL"), by_name(db, "GLYCOLIC ACID")
    row = db.scalar(
        select(IngredientInteraction).where(
            IngredientInteraction.ingredient_a_id.in_([retinol.id, glycolic.id]),
            IngredientInteraction.ingredient_b_id.in_([retinol.id, glycolic.id]),
        )
    )

    assert "American Academy of Dermatology" in row.reason
    # DewBetter's own reading is kept apart from what the source says.
    assert "conservative reading" not in row.reason
    assert "conservative reading" in row.interpretation
    assert "aad.org" in row.source


def test_loading_again_changes_nothing_and_keeps_ids(
    db: Session, ingredient_db: LoadReport, cosing_sample: tuple[Path, Path]
) -> None:
    ids_before = dict(db.execute(select(Ingredient.inci_name, Ingredient.id)).all())
    pairs_before = pair_kinds(db)

    report = load(db, get_rules(), *cosing_sample)

    assert dict(db.execute(select(Ingredient.inci_name, Ingredient.id)).all()) == ids_before
    assert pair_kinds(db) == pairs_before
    assert report.removed_interaction_pairs == 0


def test_a_rule_removed_from_the_file_is_removed_from_the_database(
    db: Session, ingredient_db: LoadReport, cosing_sample: tuple[Path, Path]
) -> None:
    with RULES_PATH.open("rb") as file:
        raw = tomllib.load(file)
    trimmed = copy.deepcopy(raw)
    trimmed["interactions"] = [
        i for i in raw["interactions"] if i["groups"] != ["tretinoin", "benzoyl_peroxide"]
    ]

    report = load(db, parse_rules(trimmed), *cosing_sample)

    assert report.removed_interaction_pairs == 1
    assert frozenset({"RETINOIC ACID", "BENZOYL PEROXIDE"}) not in pair_kinds(db)


def test_a_group_member_missing_from_cosing_stops_the_load(
    db: Session, cosing_sample: tuple[Path, Path]
) -> None:
    with RULES_PATH.open("rb") as file:
        raw = tomllib.load(file)
    raw["groups"]["retinoid"]["members"].append("RETINOLL")  # a typo

    with pytest.raises(LoadError, match="RETINOLL"):
        load(db, parse_rules(raw), *cosing_sample)


# --- the new constraints ---------------------------------------------------------------------


def test_a_cosing_row_needs_its_cosing_id(db: Session) -> None:
    assert_rejected(
        db,
        "ck_ingredients_cosing_id_matches_source",
        Ingredient(inci_name="X", source=IngredientSource.COSING),
    )


def test_a_curated_row_needs_a_citation(db: Session) -> None:
    assert_rejected(
        db,
        "ck_ingredients_curated_has_citation",
        Ingredient(inci_name="X", source=IngredientSource.CURATED),
    )


def test_source_must_be_known(db: Session) -> None:
    assert_rejected(
        db,
        "ck_ingredients_source_valid",
        Ingredient(inci_name="X", source="a blog", citation="somewhere"),
    )


def test_a_reload_rematches_saved_lists_and_derives_their_conflicts(
    db: Session, cosing_sample: tuple[Path, Path]
) -> None:
    # Saved before the ingredient database exists, so nothing can match yet.
    user = make_user(db)
    serum, toner = make_product(db, user, "Serum"), make_product(db, user, "Toner")
    db.add_all(
        [
            ProductIngredient(product_id=serum.id, position=1, raw_name="Retinol"),
            ProductIngredient(product_id=toner.id, position=1, raw_name="Glycolic Acid"),
        ]
    )
    db.flush()

    load(db, get_rules(), *cosing_sample)
    lines, _ = rematch_everything(db)

    assert lines == 2
    matched = db.scalars(select(ProductIngredient.match_method)).all()
    assert matched == ["exact", "exact"]
    [mark] = db.scalars(select(ProductConflict)).all()
    assert {mark.product_a_id, mark.product_b_id} == {serum.id, toner.id}
