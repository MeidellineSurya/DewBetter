from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.choices import FrequencyKind, TimeOfDay
from app.models.common import TimestampMixin, one_of, uuid_primary_key

if TYPE_CHECKING:
    from app.models.product import Product
    from app.models.user import User


class Routine(TimestampMixin, Base):
    """A named set of products with schedule rules. A user can have as many as they like.

    All active routines are scheduled together, so the Phase 10 agent checks conflicts
    across them. Deactivate a routine, e.g. a summer one, to leave it out.
    """

    __tablename__ = "routines"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        # Target for the composite foreign keys that keep links within one user (D-014).
        UniqueConstraint("id", "user_id"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())

    user: Mapped[User] = relationship(back_populates="routines")
    schedule_rules: Mapped[list[ProductScheduleRule]] = relationship(
        back_populates="routine", cascade="all, delete-orphan", passive_deletes=True
    )


# Which frequency columns must be filled depends on frequency_kind. Exactly one shape is valid
# per kind, and the unused columns must be NULL so a rule can't say two different things.
#
# Each required column is tested with IS NOT NULL before its range check. Without that,
# "every_n_days >= 2" on a NULL is unknown rather than false, and Postgres lets a CHECK pass
# when the result is unknown. The schema tests caught exactly that hole.
_FREQUENCY_SHAPE = " OR ".join(
    [
        f"(frequency_kind = '{FrequencyKind.DAILY}'"
        " AND every_n_days IS NULL AND times_per_week IS NULL AND weekdays IS NULL)",
        # every_n_days = 1 would just be daily.
        f"(frequency_kind = '{FrequencyKind.EVERY_N_DAYS}'"
        " AND every_n_days IS NOT NULL AND every_n_days >= 2"
        " AND times_per_week IS NULL AND weekdays IS NULL)",
        f"(frequency_kind = '{FrequencyKind.TIMES_PER_WEEK}'"
        " AND times_per_week IS NOT NULL AND times_per_week BETWEEN 1 AND 7"
        " AND every_n_days IS NULL AND weekdays IS NULL)",
        f"(frequency_kind = '{FrequencyKind.WEEKDAYS}'"
        " AND weekdays IS NOT NULL AND cardinality(weekdays) >= 1"
        " AND every_n_days IS NULL AND times_per_week IS NULL)",
    ]
)


class ProductScheduleRule(TimestampMixin, Base):
    """A product's place in a routine: when and how often it's used (DECISION_LOG.md D-012).

    This row is the routine-to-product link itself, one per product per routine. The same
    product can sit in several routines with different rules.

    Examples:
        retinol every other night   time_of_day=pm, frequency_kind=every_n_days, every_n_days=2
        vitamin C every morning     time_of_day=am, frequency_kind=daily
        exfoliant Mon and Thu       time_of_day=pm, frequency_kind=weekdays, weekdays=[0, 3]

    "Never on the same day as an exfoliant" is not stored here. It comes from ingredient
    interactions, surfaced as ProductConflict rows.
    """

    __tablename__ = "product_schedule_rules"
    __table_args__ = (
        # Composite foreign keys: the routine and the product must both belong to user_id (D-014).
        ForeignKeyConstraint(
            ["routine_id", "user_id"], ["routines.id", "routines.user_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["product_id", "user_id"], ["products.id", "products.user_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("routine_id", "product_id"),
        # Target for the calendar log's composite foreign key (D-014).
        UniqueConstraint("id", "user_id"),
        CheckConstraint(one_of("time_of_day", TimeOfDay), name="time_of_day_valid"),
        CheckConstraint(one_of("frequency_kind", FrequencyKind), name="frequency_kind_valid"),
        CheckConstraint(_FREQUENCY_SHAPE, name="frequency_shape"),
        # 0 = Monday ... 6 = Sunday, matching Python's date.weekday().
        CheckConstraint("weekdays <@ ARRAY[0, 1, 2, 3, 4, 5, 6]", name="weekdays_valid"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    routine_id: Mapped[uuid.UUID]
    product_id: Mapped[uuid.UUID] = mapped_column(index=True)
    time_of_day: Mapped[str] = mapped_column(String(10))
    frequency_kind: Mapped[str] = mapped_column(String(20))
    every_n_days: Mapped[int | None]
    times_per_week: Mapped[int | None]
    weekdays: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    # Where the product comes in the routine's application order, 0 first. Rules added later
    # go last; ties (rows from before this column) fall back to the product's name.
    position: Mapped[int] = mapped_column(server_default="0")

    routine: Mapped[Routine] = relationship(back_populates="schedule_rules")
    # user_id is shared by both composite foreign keys, and only the routine relationship
    # should write it. foreign() marks product_id as the one column this relationship sets.
    # Pattern from the SQLAlchemy docs section "Overlapping Foreign Keys".
    product: Mapped[Product] = relationship(
        primaryjoin="and_(Product.id == foreign(ProductScheduleRule.product_id), "
        "Product.user_id == ProductScheduleRule.user_id)"
    )
