"""A week's plan: its sessions, its questions, and the trace of how it was made (D-054).

A plan covers 7 days from first_day. The person's schedule for a day comes from the most
recently approved plan covering it, so planning again replaces the rest of the week without
rewriting history.
"""

import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.choices import (
    CopyStatus,
    PlannedBy,
    PlanStatus,
    PlanStepKind,
    QuestionKind,
    SessionTimeSetBy,
    TimeOfDay,
)
from app.models.common import TimestampMixin, one_of, uuid_primary_key
from app.security.crypto import EncryptedJSON, EncryptedText, encrypted_check

PARTS = [TimeOfDay.AM, TimeOfDay.PM]


class Plan(TimestampMixin, Base):
    __tablename__ = "plans"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),  # target for the composite foreign keys (D-014)
        CheckConstraint(one_of("status", PlanStatus), name="status_valid"),
        CheckConstraint(one_of("planned_by", PlannedBy), name="planned_by_valid"),
        CheckConstraint(one_of("copy_status", CopyStatus), name="copy_status_valid"),
        CheckConstraint(
            f"(status = '{PlanStatus.APPROVED}') = (approved_at IS NOT NULL)",
            name="approved_when",
        ),
        CheckConstraint(
            f"status IN ('{PlanStatus.DRAFTING}', '{PlanStatus.FAILED}') OR planned_by IS NOT NULL",
            name="planned_by_known",
        ),
        CheckConstraint(encrypted_check("wishes"), name="wishes_encrypted"),
        CheckConstraint(encrypted_check("wishes_read"), name="wishes_read_encrypted"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    first_day: Mapped[date] = mapped_column(Date)  # the plan runs 7 days from here
    status: Mapped[str] = mapped_column(String(20))
    planned_by: Mapped[str | None] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(100))  # the Ollama model, if one was used
    # Why the rules planner made it, or why planning failed. Shown with the plan.
    note: Mapped[str | None] = mapped_column(Text)
    # The settings the plan was made with, so answers and approval check against the same.
    time_zone: Mapped[str] = mapped_column(String(64))
    morning_time: Mapped[time] = mapped_column(Time)
    evening_time: Mapped[time] = mapped_column(Time)
    # A digest of the routines, rules and clashes it was planned from. If they change before
    # approval, the plan is out of date and must be made again.
    rules_digest: Mapped[str | None] = mapped_column(String(64))
    # The busy times read from Google when planning, [{"start": ISO, "end": ISO}], or NULL if
    # they couldn't be read. Read back whole, never queried, so JSON rather than a table.
    busy: Mapped[list[dict] | None] = mapped_column(JSONB)
    # Turns the person agreed to skip, [{"rule": rule id, "slot": "2026-12-10 pm"}].
    skipped: Mapped[list[dict]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # What the person asked for, in their own words, and what was read from it: the wishes
    # kept, what couldn't be used, and what the plan couldn't keep (D-062). Both encrypted.
    wishes: Mapped[str | None] = mapped_column(EncryptedText)
    wishes_read: Mapped[dict | None] = mapped_column(EncryptedJSON)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    copy_status: Mapped[str] = mapped_column(String(20), server_default=CopyStatus.NOT_COPIED)

    sessions: Mapped[list["PlanSession"]] = relationship(
        order_by="(PlanSession.day, PlanSession.part)",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    questions: Mapped[list["PlanQuestion"]] = relationship(
        order_by="PlanQuestion.position", cascade="all, delete-orphan", passive_deletes=True
    )


class PlanSession(Base):
    """One morning or evening of a plan: one calendar event."""

    __tablename__ = "plan_sessions"
    __table_args__ = (
        UniqueConstraint("plan_id", "day", "part"),
        CheckConstraint(one_of("part", PARTS), name="part_valid"),
        CheckConstraint(one_of("time_set_by", SessionTimeSetBy), name="time_set_by_valid"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plans.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date)
    part: Mapped[str] = mapped_column(String(10))
    start_time: Mapped[time] = mapped_column(Time)
    time_set_by: Mapped[str] = mapped_column(String(10))
    # Set while the session's event exists in Google Calendar.
    google_event_id: Mapped[str | None] = mapped_column(String(255))

    uses: Mapped[list["PlanUse"]] = relationship(
        order_by="PlanUse.position", cascade="all, delete-orphan", passive_deletes=True
    )


class PlanUse(Base):
    """One product in a session. Names are copied, so the plan reads the same if a product is
    renamed or deleted later."""

    __tablename__ = "plan_uses"
    __table_args__ = (
        # The rule must belong to the same user (D-014). Deleting it keeps the row.
        ForeignKeyConstraint(
            ["schedule_rule_id", "user_id"],
            ["product_schedule_rules.id", "product_schedule_rules.user_id"],
            ondelete="SET NULL (schedule_rule_id)",
        ),
        UniqueConstraint("session_id", "position"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plan_sessions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    schedule_rule_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    product_name: Mapped[str] = mapped_column(String(200))
    routine_name: Mapped[str] = mapped_column(String(100))
    position: Mapped[int]  # application order within the session, 0 first


class PlanQuestion(Base):
    """A question the planner asked the person (app/agent/questions.py)."""

    __tablename__ = "plan_questions"
    __table_args__ = (
        UniqueConstraint("plan_id", "position"),
        CheckConstraint(one_of("kind", QuestionKind), name="kind_valid"),
        CheckConstraint(one_of("part", PARTS), name="part_valid"),
        CheckConstraint("(answer IS NULL) = (answered_at IS NULL)", name="answered_when"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plans.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]  # 1 for the first question
    kind: Mapped[str] = mapped_column(String(10))
    day: Mapped[date] = mapped_column(Date)
    part: Mapped[str] = mapped_column(String(10))
    # The rules it's about, as rule IDs (the planner's keys like "r2" don't outlive a run).
    rule_ids: Mapped[list[str]] = mapped_column(JSONB)
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)
    ruled_out: Mapped[list[str]] = mapped_column(JSONB)
    # [{"label", "detail", "kind", "edits"}], edits naming rule IDs. Read back whole.
    choices: Mapped[list[dict]] = mapped_column(JSONB)
    answer: Mapped[int | None]  # index into choices
    answered_time: Mapped[time | None] = mapped_column(Time)  # for "I'll pick a time"
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanStep(Base):
    """One step of how a plan was made: the trace (D-054). Append-only."""

    __tablename__ = "plan_steps"
    __table_args__ = (
        UniqueConstraint("plan_id", "position"),
        CheckConstraint(one_of("kind", PlanStepKind), name="kind_valid"),
        CheckConstraint(encrypted_check("text"), name="text_encrypted"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plans.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]  # 1 for the first step
    kind: Mapped[str] = mapped_column(String(10))
    # The model's words, or a note. Encrypted at rest: the wishes step quotes what the person
    # wrote, and a note can repeat words the model couldn't use (D-065).
    text: Mapped[str | None] = mapped_column(EncryptedText)
    tool: Mapped[str | None] = mapped_column(String(50))
    arguments: Mapped[dict | None] = mapped_column(JSONB)
    result: Mapped[dict | None] = mapped_column(JSONB)
    duration_ms: Mapped[int | None]
    prompt_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
