"""Never-together marks between a user's products (DECISION_LOG.md D-013, D-029).

Derived marks (source = ingredient_rule) are stored so the scheduler and the app can read
them cheaply, which means they must be recomputed whenever the inputs change: a product's
ingredient list, a product being deleted (handled by the foreign key cascade), or the
ingredient rules being reloaded. recompute_derived_conflicts() does it for one user.
"""

import uuid
from collections import defaultdict

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models import IngredientInteraction, Product, ProductConflict, ProductIngredient
from app.models.choices import ConflictSource
from app.models.common import ordered_pair


def interactions_involving(db: Session, ingredient_ids: set[uuid.UUID]) -> list:
    """Every interaction with at least one side in ingredient_ids."""
    if not ingredient_ids:
        return []
    return list(
        db.scalars(
            select(IngredientInteraction).where(
                or_(
                    IngredientInteraction.ingredient_a_id.in_(ingredient_ids),
                    IngredientInteraction.ingredient_b_id.in_(ingredient_ids),
                )
            )
        )
    )


def products_by_ingredient(db: Session, user_id: uuid.UUID) -> dict[uuid.UUID, set[uuid.UUID]]:
    """For each matched ingredient, which of this user's products contain it."""
    rows = db.execute(
        select(ProductIngredient.ingredient_id, ProductIngredient.product_id)
        .join(Product, Product.id == ProductIngredient.product_id)
        .where(Product.user_id == user_id, ProductIngredient.ingredient_id.is_not(None))
    )
    products: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for ingredient_id, product_id in rows:
        products[ingredient_id].add(product_id)
    return products


def recompute_derived_conflicts(db: Session, user_id: uuid.UUID) -> None:
    """Make this user's derived marks match their products and the ingredient rules.

    One mark per pair of products per interaction. Compares what should exist with what
    does, then inserts and deletes the difference, so unchanged marks keep their IDs and
    creation times. User-declared marks are never touched. Doesn't commit.
    """
    containing = products_by_ingredient(db, user_id)
    wanted: set[tuple[uuid.UUID, uuid.UUID, uuid.UUID]] = set()
    for interaction in interactions_involving(db, set(containing)):
        for first in containing.get(interaction.ingredient_a_id, ()):
            for second in containing.get(interaction.ingredient_b_id, ()):
                # One product holding both ingredients is a combined formula, not two
                # products to keep apart; the analysis reports it separately.
                if first != second:
                    wanted.add((*ordered_pair(first, second), interaction.id))

    existing = {
        (row.product_a_id, row.product_b_id, row.interaction_id): row.id
        for row in db.execute(
            select(
                ProductConflict.id,
                ProductConflict.product_a_id,
                ProductConflict.product_b_id,
                ProductConflict.interaction_id,
            ).where(
                ProductConflict.user_id == user_id,
                ProductConflict.source == ConflictSource.INGREDIENT_RULE,
            )
        )
    }

    stale = [conflict_id for key, conflict_id in existing.items() if key not in wanted]
    if stale:
        db.execute(delete(ProductConflict).where(ProductConflict.id.in_(stale)))
    db.add_all(
        ProductConflict(
            user_id=user_id,
            product_a_id=a,
            product_b_id=b,
            interaction_id=interaction_id,
            source=ConflictSource.INGREDIENT_RULE,
        )
        for a, b, interaction_id in sorted(wanted - existing.keys())
    )
    db.flush()
