from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.choices import ConflictSource
from app.models.common import TimestampMixin, match_constraints, one_of, uuid_primary_key
from app.security.crypto import EncryptedText, encrypted_check

if TYPE_CHECKING:
    from app.models.ingredient import Ingredient, IngredientInteraction
    from app.models.user import User


class Product(TimestampMixin, Base):
    """A product in one user's collection. Private and freely editable: it doesn't have to
    be a known brand, and two users' copies of the same product are separate rows."""

    __tablename__ = "products"
    __table_args__ = (
        # Target for the composite foreign keys that keep links within one user (D-014).
        UniqueConstraint("id", "user_id"),
        CheckConstraint(encrypted_check("notes"), name="notes_encrypted"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    brand: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(EncryptedText)  # encrypted at rest (D-057)

    user: Mapped[User] = relationship(back_populates="products")
    ingredients: Mapped[list[ProductIngredient]] = relationship(
        back_populates="product",
        order_by="ProductIngredient.position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ProductIngredient(Base):
    """One entry of a product's ingredient list, in label order."""

    __tablename__ = "product_ingredients"
    __table_args__ = (
        UniqueConstraint("product_id", "position"),
        CheckConstraint("position >= 1", name="position_positive"),
        *match_constraints(),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    # Label order roughly tracks concentration: earlier means more of it.
    position: Mapped[int]
    # Exactly as scanned or typed. Kept even when no curated ingredient matches.
    raw_name: Mapped[str] = mapped_column(String(255))
    # The matched database ingredient, set by the matcher. NULL means no match.
    ingredient_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ingredients.id", ondelete="SET NULL"), index=True
    )
    match_method: Mapped[str | None] = mapped_column(String(10))
    match_score: Mapped[float | None]

    product: Mapped[Product] = relationship(back_populates="ingredients")
    ingredient: Mapped[Ingredient | None] = relationship()


class ProductConflict(TimestampMixin, Base):
    """A never-together mark between two of one user's products (DECISION_LOG.md D-013).

    Two sources:
    - ingredient_rule: derived because the two products contain ingredients that have an
      IngredientInteraction. interaction_id names the rule. One row per rule, so a pair
      can have several.
    - user: the user declared it themselves. interaction_id is NULL. At most one per pair.
    """

    __tablename__ = "product_conflicts"
    __table_args__ = (
        # Composite foreign keys: both products must belong to this row's user (D-014).
        ForeignKeyConstraint(
            ["product_a_id", "user_id"], ["products.id", "products.user_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["product_b_id", "user_id"], ["products.id", "products.user_id"], ondelete="CASCADE"
        ),
        # NULLS NOT DISTINCT treats two NULL interaction_ids as equal. So this one constraint
        # allows one user-declared row per pair, and one derived row per pair and rule.
        UniqueConstraint(
            "product_a_id",
            "product_b_id",
            "interaction_id",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("product_a_id < product_b_id", name="pair_ordered"),
        CheckConstraint(one_of("source", ConflictSource), name="source_valid"),
        CheckConstraint(encrypted_check("note"), name="note_encrypted"),
        # Derived rows must name their rule; user-declared rows must not.
        CheckConstraint(
            f"(source = '{ConflictSource.INGREDIENT_RULE}') = (interaction_id IS NOT NULL)",
            name="interaction_matches_source",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    product_a_id: Mapped[uuid.UUID]
    product_b_id: Mapped[uuid.UUID] = mapped_column(index=True)
    source: Mapped[str] = mapped_column(String(20))
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ingredient_interactions.id", ondelete="CASCADE"), index=True
    )
    note: Mapped[str | None] = mapped_column(EncryptedText)  # encrypted at rest (D-057)

    # The rule behind a derived mark; None for user-declared marks.
    interaction: Mapped[IngredientInteraction | None] = relationship()
