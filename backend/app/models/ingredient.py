from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.choices import IngredientSource, InteractionKind
from app.models.common import TimestampMixin, one_of, uuid_primary_key


def _text_array() -> Mapped[list[str]]:
    return mapped_column(ARRAY(Text), default=list, server_default=text("'{}'"))


class Ingredient(TimestampMixin, Base):
    """The ingredient database, shared by all users (DECISION_LOG.md D-025).

    Almost every row is copied from the EU CosIng inventory by scripts/load_ingredients.py.
    A few are curated: names that appear on labels but not in CosIng, such as prescription
    retinoids. Curated rows must cite a source.
    """

    __tablename__ = "ingredients"
    __table_args__ = (
        CheckConstraint(one_of("source", IngredientSource), name="source_valid"),
        # CosIng rows carry their CosIng ID; curated rows carry a citation instead.
        CheckConstraint(
            f"(source = '{IngredientSource.COSING}') = (cosing_id IS NOT NULL)",
            name="cosing_id_matches_source",
        ),
        CheckConstraint(
            f"source = '{IngredientSource.COSING}' OR citation IS NOT NULL",
            name="curated_has_citation",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    source: Mapped[str] = mapped_column(String(10))
    # CosIng's substance ID, e.g. 37479 for RETINOL.
    cosing_id: Mapped[int | None] = mapped_column(unique=True)
    # INCI is the standardized ingredient naming system used on cosmetic labels. Text, not
    # a short string: a few CosIng names run to 2,000 characters.
    inci_name: Mapped[str] = mapped_column(Text, unique=True)
    # Other names the same ingredient goes by on labels: the INCI USA name, the INN
    # (international nonproprietary name), or a curated alias such as FRAGRANCE for PARFUM.
    aliases: Mapped[list[str]] = _text_array()
    # CosIng's function names, e.g. "HUMECTANT", "SKIN CONDITIONING".
    functions: Mapped[list[str]] = _text_array()
    # Group names from app/ingredients/rules.toml, e.g. "retinoid", "eu_fragrance_allergen".
    # Written by the loader; the flags and interaction rules are defined in terms of them.
    tags: Mapped[list[str]] = _text_array()
    cas_no: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    # Required for curated rows: where the name and identity come from.
    citation: Mapped[str | None] = mapped_column(Text)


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
    # Plain-language explanation shown to the user, in the source's own terms.
    reason: Mapped[str] = mapped_column(Text)
    # Where DewBetter's rule goes further than its source says, how and why, e.g. "The AAD
    # doesn't give a schedule. Keeping the two on separate days is DewBetter's conservative
    # reading of its warning." Shown apart from the reason, so the two are never confused.
    interpretation: Mapped[str | None] = mapped_column(Text)
    # Citation for the rule. Required, so no rule can exist without a real source.
    source: Mapped[str] = mapped_column(Text)

    ingredient_a: Mapped[Ingredient] = relationship(foreign_keys=[ingredient_a_id])
    ingredient_b: Mapped[Ingredient] = relationship(foreign_keys=[ingredient_b_id])
