from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.profile import SkinProfile
    from app.models.routine import Routine


class User(TimestampMixin, Base):
    """An account. Every user-owned table cascades from here, so deleting a user deletes
    all of their data (needed for the Phase 11 delete endpoint)."""

    __tablename__ = "users"
    __table_args__ = (
        # Stored lowercase, so the unique constraint on email is effectively case-insensitive.
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))

    # passive_deletes: let the database's ON DELETE CASCADE remove children,
    # instead of the ORM loading and deleting them one by one.
    skin_profile: Mapped[SkinProfile | None] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    routines: Mapped[list[Routine]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    products: Mapped[list[Product]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
