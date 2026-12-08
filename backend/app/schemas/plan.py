"""Request and response shapes for /plans (DECISION_LOG.md D-054)."""

import uuid
from datetime import date, datetime, time
from typing import Annotated, Any

from pydantic import BaseModel, Field, field_validator

from app.models.choices import (
    CopyStatus,
    PlannedBy,
    PlanStatus,
    PlanStepKind,
    QuestionKind,
    SessionTimeSetBy,
)
from app.schemas.calendar import known_zone
from app.schemas.common import StrictInput, TimeZoneName, Wishes


class PlanIn(StrictInput):
    # The first of the 7 days; today if left out.
    first_day: date | None = None
    # The phone's time zone, used if the person hasn't set one (Google Calendar screen).
    time_zone: TimeZoneName
    # What to plan around, in the person's own words (D-062).
    wishes: Wishes | None = None

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, value: str) -> str:
        return known_zone(value)


class AnswerIn(StrictInput):
    question_id: uuid.UUID
    choice: Annotated[int, Field(ge=0, le=20)]
    # Only for "I'll pick a time": a local time in whole minutes.
    picked_time: time | None = None

    @field_validator("picked_time")
    @classmethod
    def _local(cls, value: time | None) -> time | None:
        if value is not None and (value.tzinfo is not None or value.second or value.microsecond):
            raise ValueError("use a local time in whole minutes, like 21:30")
        return value


class UseOut(BaseModel):
    product_name: str
    routine_name: str


class SessionOut(BaseModel):
    part: str  # "am" or "pm"
    start_time: time
    time_set_by: SessionTimeSetBy
    products: list[UseOut]  # in application order


class DayOut(BaseModel):
    day: date
    busy: list[str]  # "19:00–23:45", the busy times touching this day's mornings or evenings
    sessions: list[SessionOut]
    open_questions: list[str]  # "am"/"pm" parts with an unanswered question


class ChoiceOut(BaseModel):
    label: str
    detail: str | None
    kind: str  # "time", "move", "skip", "swap" or "pick_time"


class QuestionOut(BaseModel):
    id: uuid.UUID
    position: int
    kind: QuestionKind
    day: date
    part: str
    title: str
    detail: str
    ruled_out: list[str]
    choices: list[ChoiceOut]
    answer: int | None
    answered_time: time | None


class SummaryOut(BaseModel):
    sessions: int
    open_questions: int
    kept_apart: list[str]  # "AHA toner & Night serum", for each clash both sides of are planned


class ProgressOut(BaseModel):
    steps: int
    doing: str | None  # what the planner is doing now, in words for people


class WishesOut(BaseModel):
    understood: list[str]  # the wishes as read, in plain words, for the person to check
    unread: list[str]  # what couldn't be used
    not_kept: list[str]  # wishes the rules didn't allow this week, and why


class PlanOut(BaseModel):
    id: uuid.UUID
    first_day: date
    last_day: date
    status: PlanStatus
    planned_by: PlannedBy | None
    model: str | None
    note: str | None
    wishes: str | None  # as written
    wishes_read: WishesOut | None
    calendar_checked: bool  # busy times were read and checked
    copy_status: CopyStatus
    approved_at: datetime | None
    created_at: datetime
    progress: ProgressOut
    summary: SummaryOut
    days: list[DayOut]
    questions: list[QuestionOut]


class StepOut(BaseModel):
    position: int
    kind: PlanStepKind
    text: str | None
    tool: str | None
    arguments: dict[str, Any] | None
    result: dict[str, Any] | None
    duration_ms: int | None
    prompt_tokens: int | None
    output_tokens: int | None
    created_at: datetime
