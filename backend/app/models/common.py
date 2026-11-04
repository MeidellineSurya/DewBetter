"""Building blocks shared by every model."""

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import DateTime, func, text
from sqlalchemy.orm import Mapped, mapped_column


def uuid_primary_key() -> Mapped[uuid.UUID]:
    """UUID primary key (DECISION_LOG.md D-010).

    The Python default lets the app, and later the offline mobile app, create IDs itself.
    The server default covers rows inserted with plain SQL.
    """
    return mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


def one_of(column: str, values: Iterable[str]) -> str:
    """SQL for a CHECK constraint limiting `column` to fixed values.

    Values come from our own enums in choices.py, never from user input, so building
    the SQL string here is safe.
    """
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def ordered_pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """Return two IDs smallest first.

    Pair tables (ingredient interactions, product conflicts) store each pair once, with a
    CHECK that the first ID is smaller. Python and Postgres order UUIDs the same way.
    """
    if a == b:
        raise ValueError("A pair needs two different IDs")
    return (a, b) if a < b else (b, a)
