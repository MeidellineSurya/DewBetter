import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from app.models import ProductScheduleRule
from app.models.choices import FrequencyKind, TimeOfDay
from app.schemas.common import RoutineName, StrictInput

# --- Frequency -------------------------------------------------------------------------------
#
# A tagged union: "kind" picks the variant, and each variant accepts exactly its own fields.
# This mirrors the frequency_shape CHECK constraint in the database (DECISION_LOG.md D-012),
# so bad input is a clear 422 here instead of a database error.


class Daily(StrictInput):
    kind: Literal["daily"]


class EveryNDays(StrictInput):
    kind: Literal["every_n_days"]
    # 2 means every other day. 1 would just be daily; more than monthly isn't a routine.
    every_n_days: int = Field(ge=2, le=31)


class TimesPerWeek(StrictInput):
    kind: Literal["times_per_week"]
    times_per_week: int = Field(ge=1, le=7)


class Weekdays(StrictInput):
    kind: Literal["weekdays"]
    # 0 = Monday ... 6 = Sunday, matching Python's date.weekday().
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1, max_length=7)

    @field_validator("weekdays")
    @classmethod
    def _sorted_unique(cls, days: list[int]) -> list[int]:
        return sorted(set(days))


Frequency = Annotated[Daily | EveryNDays | TimesPerWeek | Weekdays, Field(discriminator="kind")]


def frequency_to_columns(frequency: Frequency) -> dict:
    """The four frequency columns of product_schedule_rules, with unused ones set to None."""
    return {
        "frequency_kind": frequency.kind,
        "every_n_days": frequency.every_n_days if isinstance(frequency, EveryNDays) else None,
        "times_per_week": frequency.times_per_week if isinstance(frequency, TimesPerWeek) else None,
        "weekdays": frequency.weekdays if isinstance(frequency, Weekdays) else None,
    }


def frequency_from_rule(rule: ProductScheduleRule) -> Frequency:
    match rule.frequency_kind:
        case FrequencyKind.DAILY:
            return Daily(kind="daily")
        case FrequencyKind.EVERY_N_DAYS:
            return EveryNDays(kind="every_n_days", every_n_days=rule.every_n_days)
        case FrequencyKind.TIMES_PER_WEEK:
            return TimesPerWeek(kind="times_per_week", times_per_week=rule.times_per_week)
        case FrequencyKind.WEEKDAYS:
            return Weekdays(kind="weekdays", weekdays=rule.weekdays)
    raise ValueError(f"Unknown frequency kind {rule.frequency_kind!r}")


# --- Routines and rules ----------------------------------------------------------------------


class RoutineIn(StrictInput):
    name: RoutineName
    is_active: bool = True


class RoutineUpdate(StrictInput):
    """Partial update (PATCH): only the fields sent are changed."""

    name: RoutineName | None = None
    is_active: bool | None = None

    @field_validator("name", "is_active")
    @classmethod
    def _not_null_when_sent(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class ScheduleRuleIn(StrictInput):
    time_of_day: TimeOfDay
    frequency: Frequency


class RoutineOrderIn(StrictInput):
    """The routine's products in application order: each product in it exactly once."""

    product_ids: list[uuid.UUID] = Field(max_length=200)


class ScheduleRuleOut(BaseModel):
    product_id: uuid.UUID
    product_name: str
    time_of_day: TimeOfDay
    frequency: Frequency


class RoutineOut(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool
    rules: list[ScheduleRuleOut]
    created_at: datetime
    updated_at: datetime
