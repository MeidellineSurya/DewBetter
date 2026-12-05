import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.choices import CalendarAction, GoogleConnectionStatus, SyncStatus, TimeOfDay
from app.models.common import TimestampMixin, one_of, uuid_primary_key
from app.security.crypto import encrypted_check


class GoogleConnection(TimestampMixin, Base):
    """One person's connection to Google Calendar (DECISION_LOG.md D-051).

    Both tokens are stored encrypted (app/security/crypto.py). There is a refresh token exactly
    while the connection works: ending it, from either side, wipes both tokens.
    """

    __tablename__ = "google_connections"
    __table_args__ = (
        CheckConstraint(one_of("status", GoogleConnectionStatus), name="status_valid"),
        CheckConstraint(
            f"(status = '{GoogleConnectionStatus.CONNECTED}') = (refresh_token IS NOT NULL)",
            name="token_only_while_connected",
        ),
        CheckConstraint(
            "(access_token IS NULL) = (access_token_expires_at IS NULL)",
            name="access_token_has_expiry",
        ),
        CheckConstraint(
            "access_token IS NULL OR refresh_token IS NOT NULL",
            name="access_needs_refresh",
        ),
        # The database refuses a token that isn't encrypted (D-057).
        CheckConstraint(encrypted_check("refresh_token"), name="refresh_token_encrypted"),
        CheckConstraint(encrypted_check("access_token"), name="access_token_encrypted"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(20))
    refresh_token: Mapped[str | None] = mapped_column(Text)  # encrypted
    access_token: Mapped[str | None] = mapped_column(Text)  # encrypted
    access_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What Google said the person granted: they can untick a permission on its consent screen.
    granted_scopes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("ARRAY[]::text[]")
    )
    # The DewBetter calendar in their Google account. NULL until the first event is written.
    calendar_id: Mapped[str | None] = mapped_column(String(255))
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GoogleConnectAttempt(Base):
    """A sign-in with Google that has been started and not finished. Deleted once used.

    `state` is the random value that ties Google's answer to the person who asked. Only its
    hash is stored, and the PKCE verifier is encrypted.
    """

    __tablename__ = "google_connect_attempts"
    __table_args__ = (
        CheckConstraint(encrypted_check("code_verifier"), name="code_verifier_encrypted"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    state_hash: Mapped[str] = mapped_column(String(64), unique=True)  # hex SHA-256
    code_verifier: Mapped[str] = mapped_column(Text)  # encrypted
    # Where in the app Google's answer goes, checked against APP_RETURN_PREFIXES.
    return_url: Mapped[str] = mapped_column(String(500))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CalendarPreferences(TimestampMixin, Base):
    """When a person's morning and evening routines usually happen. Kept apart from the Google
    connection, because a plan exists with or without Google."""

    __tablename__ = "calendar_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    morning_time: Mapped[time] = mapped_column(Time, server_default="07:30")
    evening_time: Mapped[time] = mapped_column(Time, server_default="22:00")
    time_zone: Mapped[str] = mapped_column(String(64))  # IANA name, e.g. "Europe/Paris"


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
