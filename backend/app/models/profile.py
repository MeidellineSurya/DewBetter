from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint, false, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.choices import SkinConcern, SkinType
from app.models.common import TimestampMixin, match_constraints, one_of, uuid_primary_key
from app.security.crypto import EncryptedText, encrypted_check

if TYPE_CHECKING:
    from app.models.ingredient import Ingredient
    from app.models.user import User

_ALLOWED_CONCERNS = ", ".join(f"'{concern}'" for concern in SkinConcern)


class SkinProfile(TimestampMixin, Base):
    """Exactly one per user (unique user_id). Drives the personalized flags
    (app/ingredients/flags.py)."""

    __tablename__ = "skin_profiles"
    __table_args__ = (
        CheckConstraint(one_of("skin_type", SkinType), name="skin_type_valid"),
        # <@ means "is contained by": every listed concern must be an allowed value.
        CheckConstraint(f"concerns <@ ARRAY[{_ALLOWED_CONCERNS}]::text[]", name="concerns_valid"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    # NULL means the user hasn't said, or doesn't know.
    skin_type: Mapped[str | None] = mapped_column(String(20))
    is_sensitive: Mapped[bool] = mapped_column(default=False, server_default=false())
    concerns: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )

    user: Mapped[User] = relationship(back_populates="skin_profile")
    # Alphabetical, so the API returns a stable order. Without order_by, Postgres may return
    # rows in any order.
    avoided_ingredients: Mapped[list[AvoidedIngredient]] = relationship(
        back_populates="skin_profile",
        order_by="AvoidedIngredient.raw_name",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AvoidedIngredient(TimestampMixin, Base):
    """An ingredient the user reacts to or wants to avoid."""

    __tablename__ = "avoided_ingredients"
    __table_args__ = (
        UniqueConstraint("skin_profile_id", "raw_name"),
        *match_constraints(),
        CheckConstraint(encrypted_check("reason"), name="reason_encrypted"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    skin_profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skin_profiles.id", ondelete="CASCADE")
    )
    # Exactly as the user typed it.
    raw_name: Mapped[str] = mapped_column(String(255))
    # The matched database ingredient, set by the matcher. NULL means no match.
    ingredient_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ingredients.id", ondelete="SET NULL"), index=True
    )
    match_method: Mapped[str | None] = mapped_column(String(10))
    match_score: Mapped[float | None]
    # Why, in their own words, e.g. "gives me a rash". Encrypted at rest (D-057).
    reason: Mapped[str | None] = mapped_column(EncryptedText)

    skin_profile: Mapped[SkinProfile] = relationship(back_populates="avoided_ingredients")
    ingredient: Mapped[Ingredient | None] = relationship()
