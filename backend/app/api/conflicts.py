"""Never-together marks between the current user's products (DECISION_LOG.md D-013, D-030).

Two kinds, listed together:
- ingredient_rule: derived from the products' ingredients and the cited rules. Kept up to
  date automatically, so they can't be created or deleted here: change the products'
  ingredient lists instead.
- user: declared by the user for any reason, e.g. "these two sting together".
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased, selectinload

from app.api.errors import conflict, not_found, violated_constraint
from app.api.products import get_owned_product
from app.auth.dependencies import CurrentUser, DbSession
from app.models import IngredientInteraction, Product, ProductConflict
from app.models.choices import ConflictSource, InteractionKind
from app.models.common import ordered_pair
from app.schemas.analysis import ProductRefOut
from app.schemas.conflict import ConflictIn, ConflictOut

router = APIRouter(prefix="/conflicts", tags=["conflicts"])

# The scheduler (Phase 10) needs a kind for every mark. A user saying "never together" is
# read as the stricter of the two scheduling kinds: not on the same day.
USER_DECLARED_KIND = InteractionKind.AVOID_SAME_DAY

_UNIQUE_PAIR = "uq_product_conflicts_product_a_id_product_b_id_interaction_id"


def _to_out(row: ProductConflict, a: Product, b: Product) -> ConflictOut:
    interaction = row.interaction
    return ConflictOut(
        id=row.id,
        source=row.source,
        products=[ProductRefOut(id=a.id, name=a.name), ProductRefOut(id=b.id, name=b.name)],
        kind=interaction.kind if interaction else USER_DECLARED_KIND,
        reason=interaction.reason if interaction else None,
        interpretation=interaction.interpretation if interaction else None,
        source_citation=interaction.source if interaction else None,
        ingredients=(
            [interaction.ingredient_a.inci_name, interaction.ingredient_b.inci_name]
            if interaction
            else None
        ),
        note=row.note,
        created_at=row.created_at,
    )


@router.get("")
def list_conflicts(
    user: CurrentUser,
    db: DbSession,
    product_id: Annotated[uuid.UUID | None, Query(description="Only marks involving it")] = None,
) -> list[ConflictOut]:
    product_a, product_b = aliased(Product), aliased(Product)
    query = (
        select(ProductConflict, product_a, product_b)
        .join(product_a, product_a.id == ProductConflict.product_a_id)
        .join(product_b, product_b.id == ProductConflict.product_b_id)
        .where(ProductConflict.user_id == user.id)
        .options(
            selectinload(ProductConflict.interaction).selectinload(
                IngredientInteraction.ingredient_a
            ),
            selectinload(ProductConflict.interaction).selectinload(
                IngredientInteraction.ingredient_b
            ),
        )
        .order_by(product_a.name, product_b.name, ProductConflict.source, ProductConflict.id)
    )
    if product_id is not None:
        query = query.where(
            or_(
                ProductConflict.product_a_id == product_id,
                ProductConflict.product_b_id == product_id,
            )
        )
    return [_to_out(row, a, b) for row, a, b in db.execute(query)]


@router.post("", status_code=status.HTTP_201_CREATED)
def declare_conflict(body: ConflictIn, user: CurrentUser, db: DbSession) -> ConflictOut:
    """404 if either product isn't yours; 409 if you've already declared this pair."""
    first = get_owned_product(db, user, body.product_ids[0])
    second = get_owned_product(db, user, body.product_ids[1])
    a_id, b_id = ordered_pair(first.id, second.id)
    row = ProductConflict(
        user_id=user.id,
        product_a_id=a_id,
        product_b_id=b_id,
        source=ConflictSource.USER,
        note=body.note,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if violated_constraint(error) == _UNIQUE_PAIR:
            raise conflict("You've already marked these two products") from None
        raise
    db.refresh(row)
    a, b = (first, second) if first.id == a_id else (second, first)
    return _to_out(row, a, b)


@router.delete("/{conflict_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conflict(conflict_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Only user-declared marks can be deleted (409 for derived ones)."""
    row = db.scalar(
        select(ProductConflict).where(
            ProductConflict.id == conflict_id, ProductConflict.user_id == user.id
        )
    )
    if row is None:
        raise not_found("Conflict")
    if row.source != ConflictSource.USER:
        raise conflict(
            "This mark comes from the products' ingredients and an ingredient rule; "
            "it goes away if either product's ingredient list changes so they no longer clash"
        )
    db.delete(row)
    db.commit()
