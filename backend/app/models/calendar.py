import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.choices import CalendarAction, SyncStatus, TimeOfDay
from app.models.common import one_of, uuid_primary_key


class CalendarSyncLog(Base):
    """Append-only record of every Google Calendar write (Phases 9 and 10).

    Rows are never updated, so there is no updated_at.
    """

    __tablename__ = "calendar_sync_log"
    __table_args__ = (
        # The rule must belong to the same user (D-014). Deleting the rule clears only
        # schedule_rule_id, so the history row keeps its user_id.
        ForeignKeyConstraint(
            ["schedule_rule_id", "user_id"],
            ["product_schedule_rules.id", "product_schedule_rules.user_id"],
            ondelete="SET NULL (schedule_rule_id)",
        ),
        CheckConstraint(one_of("action", CalendarAction), name="action_valid"),
        CheckConstraint(one_of("status", SyncStatus), name="status_valid"),
        CheckConstraint(one_of("time_of_day", [TimeOfDay.AM, TimeOfDay.PM]), name="time_valid"),
        CheckConstraint(
            f"status = '{SyncStatus.SUCCEEDED}' OR error_message IS NOT NULL",
            name="failure_has_error",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Which rule this event came from. Becomes NULL if the rule is later deleted.
    schedule_rule_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    google_calendar_id: Mapped[str] = mapped_column(String(255))
    # NULL when creating the event failed, so Google never assigned an ID.
    google_event_id: Mapped[str | None] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(10))
    event_date: Mapped[date]
    # A concrete event is either morning or evening, never "both" or "either". Same width as
    # the schedule rule's column, so a wrong value hits the named CHECK, not a length error.
    time_of_day: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
