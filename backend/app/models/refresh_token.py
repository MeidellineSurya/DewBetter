import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import uuid_primary_key


class RefreshToken(Base):
    """One issued refresh token (DECISION_LOG.md D-017).

    Only a SHA-256 hash of the token is stored, so a database leak doesn't hand out sessions.
    Each token is single-use: refreshing revokes it and issues a new one. If a revoked token
    is ever presented again, it was probably stolen, so every session for that user is revoked.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Hex SHA-256 of the token the client holds.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set when the token is used, logged out, or revoked after suspected theft.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
