import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AvoidedIngredient,
    IngredientInteraction,
    Product,
    ProductConflict,
    ProductIngredient,
    SkinProfile,
)
from app.models.common import ordered_pair
from tests.schema.helpers import (
    assert_rejected,
    count,
    make_ingredient,
    make_interaction,
    make_product,
    make_user,
)

# --- ordered pairs ---------------------------------------------------------------------------


def test_ordered_pair_puts_the_smaller_id_first() -> None:
    low = uuid.UUID(int=1)
    high = uuid.UUID(int=2)

    assert ordered_pair(high, low) == (low, high)
    assert ordered_pair(low, high) == (low, high)


def test_ordered_pair_rejects_the_same_id_twice() -> None:
    same = uuid.uuid4()

    with pytest.raises(ValueError):
        ordered_pair(same, same)


# --- ingredient interactions -----------------------------------------------------------------


def test_interaction_must_be_stored_smallest_id_first(db: Session) -> None:
    retinol = make_ingredient(db, "Retinol")
    glycolic = make_ingredient(db, "Glycolic Acid")
    low, high = ordered_pair(retinol.id, glycolic.id)

    backwards = IngredientInteraction(
        ingredient_a_id=high,
        ingredient_b_id=low,
        kind="avoid_same_day",
        reason="Test rule.",
        source="Test fixture.",
    )

    assert_rejected(db, "ck_ingredient_interactions_pair_ordered", backwards)


def test_python_and_postgres_agree_on_uuid_order(db: Session) -> None:
    # make_interaction orders the pair in Python; Postgres accepting it proves both sides
    # sort UUIDs the same way.
    for _ in range(20):
        make_interaction(
            db, make_ingredient(db, str(uuid.uuid4())), make_ingredient(db, str(uuid.uuid4()))
        )

    assert count(db, IngredientInteraction) == 20


def test_each_ingredient_pair_has_at_most_one_interaction(db: Session) -> None:
    retinol = make_ingredient(db, "Retinol")
    glycolic = make_ingredient(db, "Glycolic Acid")
    first = make_interaction(db, retinol, glycolic)

    duplicate = IngredientInteraction(
        ingredient_a_id=first.ingredient_a_id,
        ingredient_b_id=first.ingredient_b_id,
        kind="avoid_same_session",
        reason="Test rule.",
        source="Test fixture.",
    )

    assert_rejected(db, "uq_ingredient_interactions_ingredient_a_id_ingredient_b_id", duplicate)


def test_interaction_requires_a_source_citation(db: Session) -> None:
    low, high = ordered_pair(
        make_ingredient(db, "Retinol").id, make_ingredient(db, "Glycolic Acid").id
    )
    db.add(
        IngredientInteraction(
            ingredient_a_id=low, ingredient_b_id=high, kind="avoid_same_day", reason="Test rule."
        )
    )

    with pytest.raises(IntegrityError) as info:
        db.flush()

    assert info.value.orig.sqlstate == "23502"  # not_null_violation
    assert info.value.orig.diag.column_name == "source"


# --- product ingredients ---------------------------------------------------------------------


def test_unmatched_ingredients_keep_their_raw_name_and_label_order(db: Session) -> None:
    product = make_product(db, make_user(db))
    db.add_all(
        [
            ProductIngredient(product_id=product.id, position=2, raw_name="Mystery Extract"),
            ProductIngredient(product_id=product.id, position=1, raw_name="Water"),
        ]
    )
    db.flush()
    db.expire_all()

    ingredients = db.get(Product, product.id).ingredients

    assert [i.raw_name for i in ingredients] == ["Water", "Mystery Extract"]
    assert all(i.ingredient_id is None for i in ingredients)


def test_ingredient_positions_are_unique_per_product(db: Session) -> None:
    product = make_product(db, make_user(db))
    db.add(ProductIngredient(product_id=product.id, position=1, raw_name="Water"))
    db.flush()

    assert_rejected(
        db,
        "uq_product_ingredients_product_id_position",
        ProductIngredient(product_id=product.id, position=1, raw_name="Glycerin"),
    )


def test_deleting_a_curated_ingredient_keeps_the_products_raw_name(db: Session) -> None:
    retinol = make_ingredient(db, "Retinol")
    line = ProductIngredient(
        product_id=make_product(db, make_user(db)).id,
        position=1,
        raw_name="retinol",
        ingredient_id=retinol.id,
        match_method="exact",
        match_score=1.0,
    )
    db.add(line)
    db.flush()

    db.delete(retinol)
    db.flush()
    db.refresh(line)

    assert line.ingredient_id is None
    assert line.raw_name == "retinol"


# --- product conflicts -----------------------------------------------------------------------


def _conflict(user_id, first: Product, second: Product, **fields) -> ProductConflict:
    a_id, b_id = ordered_pair(first.id, second.id)
    return ProductConflict(user_id=user_id, product_a_id=a_id, product_b_id=b_id, **fields)


@pytest.fixture
def two_products(db: Session) -> tuple:
    user = make_user(db)
    return user, make_product(db, user, "Retinol serum"), make_product(db, user, "AHA toner")


def test_derived_conflict_must_name_its_ingredient_rule(db: Session, two_products) -> None:
    user, serum, toner = two_products

    assert_rejected(
        db,
        "ck_product_conflicts_interaction_matches_source",
        _conflict(user.id, serum, toner, source="ingredient_rule"),
    )


def test_user_declared_conflict_must_not_name_a_rule(db: Session, two_products) -> None:
    user, serum, toner = two_products
    rule = make_interaction(
        db, make_ingredient(db, "Retinol"), make_ingredient(db, "Glycolic Acid")
    )

    assert_rejected(
        db,
        "ck_product_conflicts_interaction_matches_source",
        _conflict(user.id, serum, toner, source="user", interaction_id=rule.id),
    )


def test_a_pair_can_be_marked_once_per_rule_plus_once_by_the_user(
    db: Session, two_products
) -> None:
    user, serum, toner = two_products
    retinol = make_ingredient(db, "Retinol")
    first_rule = make_interaction(db, retinol, make_ingredient(db, "Glycolic Acid"))
    second_rule = make_interaction(db, retinol, make_ingredient(db, "Salicylic Acid"))
    db.add_all(
        [
            _conflict(
                user.id, serum, toner, source="ingredient_rule", interaction_id=first_rule.id
            ),
            _conflict(
                user.id, serum, toner, source="ingredient_rule", interaction_id=second_rule.id
            ),
            _conflict(user.id, serum, toner, source="user"),
        ]
    )
    db.flush()

    unique = "uq_product_conflicts_product_a_id_product_b_id_interaction_id"
    assert_rejected(
        db,
        unique,
        _conflict(user.id, serum, toner, source="ingredient_rule", interaction_id=first_rule.id),
    )
    # NULLS NOT DISTINCT: a second user-declared row for the same pair is a duplicate too.
    assert_rejected(db, unique, _conflict(user.id, serum, toner, source="user"))


def test_conflict_cannot_link_another_users_product(db: Session) -> None:
    alice = make_user(db, "alice@example.com")
    alices_product = make_product(db, alice)
    bobs_product = make_product(db, make_user(db, "bob@example.com"))
    conflict = _conflict(alice.id, alices_product, bobs_product, source="user")
    bobs_side = "a" if conflict.product_a_id == bobs_product.id else "b"

    assert_rejected(db, f"fk_product_conflicts_product_{bobs_side}_id_products", conflict)


def test_deleting_an_ingredient_rule_removes_only_marks_derived_from_it(
    db: Session, two_products
) -> None:
    user, serum, toner = two_products
    rule = make_interaction(
        db, make_ingredient(db, "Retinol"), make_ingredient(db, "Glycolic Acid")
    )
    db.add_all(
        [
            _conflict(user.id, serum, toner, source="ingredient_rule", interaction_id=rule.id),
            _conflict(user.id, serum, toner, source="user"),
        ]
    )
    db.flush()

    db.delete(rule)
    db.flush()

    remaining = db.query(ProductConflict).all()
    assert [c.source for c in remaining] == ["user"]


# --- match columns (Phase 5) -----------------------------------------------------------------


def _line(db: Session, **fields) -> ProductIngredient:
    product = make_product(db, make_user(db))
    return ProductIngredient(product_id=product.id, position=1, raw_name="Retinol", **fields)


def test_a_matched_line_must_record_how_it_was_matched(db: Session) -> None:
    retinol = make_ingredient(db, "Retinol")

    assert_rejected(
        db, "ck_product_ingredients_match_recorded", _line(db, ingredient_id=retinol.id)
    )


def test_match_method_must_be_known(db: Session) -> None:
    retinol = make_ingredient(db, "Retinol")
    line = _line(db, ingredient_id=retinol.id, match_method="guess", match_score=1.0)

    assert_rejected(db, "ck_product_ingredients_match_method_valid", line)


@pytest.mark.parametrize("score", [0.0, 1.5, -0.2])
def test_match_score_is_above_0_and_at_most_1(db: Session, score: float) -> None:
    retinol = make_ingredient(db, "Retinol")
    line = _line(db, ingredient_id=retinol.id, match_method="fuzzy", match_score=score)

    assert_rejected(db, "ck_product_ingredients_match_score_range", line)


def test_avoided_ingredients_have_the_same_match_checks(db: Session) -> None:
    profile = SkinProfile(user_id=make_user(db).id)
    db.add(profile)
    db.flush()
    retinol = make_ingredient(db, "Retinol")

    assert_rejected(
        db,
        "ck_avoided_ingredients_match_recorded",
        AvoidedIngredient(skin_profile_id=profile.id, raw_name="Retinol", ingredient_id=retinol.id),
    )
