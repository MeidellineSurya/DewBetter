"""Small factories and assertions shared by the schema tests."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Ingredient,
    IngredientInteraction,
    Product,
    ProductScheduleRule,
    Routine,
    User,
)
from app.models.choices import FrequencyKind, IngredientSource, InteractionKind, TimeOfDay
from app.models.common import ordered_pair


def assert_rejected(db: Session, constraint: str, *rows: object) -> None:
    """Add rows, flush, and assert Postgres rejects them because of the named constraint.

    Runs inside a savepoint, so the session stays usable afterwards. Checking the exact
    constraint name proves the right rule fired, not just that something failed.
    """
    savepoint = db.begin_nested()
    db.add_all(rows)
    with pytest.raises(IntegrityError) as info:
        db.flush()
    savepoint.rollback()
    assert info.value.orig.diag.constraint_name == constraint


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model))


def make_user(db: Session, email: str = "user@example.com") -> User:
    user = User(email=email, password_hash="not-a-real-hash")
    db.add(user)
    db.flush()
    return user


def make_product(db: Session, user: User, name: str = "Moisturizer") -> Product:
    product = Product(user_id=user.id, name=name)
    db.add(product)
    db.flush()
    return product


def make_routine(db: Session, user: User, name: str = "Evening") -> Routine:
    routine = Routine(user_id=user.id, name=name)
    db.add(routine)
    db.flush()
    return routine


def new_rule(user: User, routine: Routine, product: Product, **overrides) -> ProductScheduleRule:
    """An unsaved rule, used every evening unless overridden."""
    fields = {"time_of_day": TimeOfDay.PM, "frequency_kind": FrequencyKind.DAILY} | overrides
    return ProductScheduleRule(
        user_id=user.id, routine_id=routine.id, product_id=product.id, **fields
    )


def make_ingredient(db: Session, inci_name: str) -> Ingredient:
    """A curated test ingredient. Tests needing real CosIng data use tests/ingredients.py."""
    ingredient = Ingredient(
        inci_name=inci_name, source=IngredientSource.CURATED, citation="Test fixture."
    )
    db.add(ingredient)
    db.flush()
    return ingredient


def make_interaction(db: Session, first: Ingredient, second: Ingredient) -> IngredientInteraction:
    a_id, b_id = ordered_pair(first.id, second.id)
    interaction = IngredientInteraction(
        ingredient_a_id=a_id,
        ingredient_b_id=b_id,
        kind=InteractionKind.AVOID_SAME_DAY,
        reason="Test rule.",
        source="Test fixture, not a real citation.",
    )
    db.add(interaction)
    db.flush()
    return interaction
