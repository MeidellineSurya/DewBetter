from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.choices import InteractionKind
from app.models.common import TimestampMixin, one_of, uuid_primary_key


class Ingredient(TimestampMixin, Base):
    """The curated ingredient database, shared by all users.

    Phase 5 loads it from a real, cited source and adds the columns that source supports.
    """

    __tablename__ = "ingredients"

    id: Mapped[uuid.UUID] = uuid_primary_key()
    # INCI is the standardized ingredient naming system used on cosmetic labels.
    inci_name: Mapped[str] = mapped_column(String(255), unique=True)
    common_name: Mapped[str | None] = mapped_column(String(255))


class IngredientInteraction(TimestampMixin, Base):
    """A never-together rule between two ingredients.

    This is the source of truth for conflicts. Product-level marks are derived from it
    (see ProductConflict and DECISION_LOG.md D-013).
    """

    __tablename__ = "ingredient_interactions"
    __table_args__ = (
        UniqueConstraint("ingredient_a_id", "ingredient_b_id"),
        # Each pair is stored once, smallest ID first. Build pairs with common.ordered_pair().
        CheckConstraint("ingredient_a_id < ingredient_b_id", name="pair_ordered"),
        CheckConstraint(one_of("kind", InteractionKind), name="kind_valid"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    ingredient_a_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="CASCADE")
    )
    ingredient_b_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingredients.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    # Plain-language explanation shown to the user.
    reason: Mapped[str] = mapped_column(Text)
    # Citation for the rule. Required, so no rule can exist without a real source.
    source: Mapped[str] = mapped_column(Text)

    ingredient_a: Mapped[Ingredient] = relationship(foreign_keys=[ingredient_a_id])
    ingredient_b: Mapped[Ingredient] = relationship(foreign_keys=[ingredient_b_id])
