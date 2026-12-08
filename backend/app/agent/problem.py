"""The week to plan and a draft plan, as plain data (DECISION_LOG.md D-054).

Everything the planner works from is gathered into a Problem before planning starts, and its
work in progress is a Draft. Neither touches the database or a model, so the constraint checks
in constraints.py can be tested on their own.

Words used throughout:
    part   "am" or "pm": a morning or an evening
    slot   one part of one day, e.g. Thursday evening. A slot holds at most one session.
    use    one product placed in one slot
    turn   a use a product is due, e.g. a serum every other evening has 3 or 4 turns a week
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.calendar.tools import Busy
from app.models.choices import FrequencyKind, TimeOfDay

AM = "am"
PM = "pm"
PARTS = (AM, PM)
DAYS_PER_PLAN = 7
SESSION_LENGTH = timedelta(minutes=15)
TIME_STEP = timedelta(minutes=15)  # sessions start on the quarter hour

# When a session may start. Outside these it isn't really a morning or an evening routine.
WINDOWS = {AM: (time(5, 0), time(11, 45)), PM: (time(17, 0), time(23, 45))}
# How far from the usual time the planner may move a session without asking the person.
MAX_SILENT_MOVE = timedelta(minutes=90)

WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True, order=True)
class Slot:
    day: date
    part: str  # AM or PM

    def __str__(self) -> str:
        """How the model names a slot: "2026-12-03 pm"."""
        return f"{self.day.isoformat()} {self.part}"

    @staticmethod
    def parse(text: str) -> "Slot":
        """The reverse of str(). Raises ValueError for anything else."""
        day_text, _, part = str(text).strip().lower().partition(" ")
        if part not in PARTS:
            raise ValueError(f"{text!r} isn't a slot like '2026-12-03 pm'")
        return Slot(date.fromisoformat(day_text), part)

    def describe(self) -> str:
        """For people: "Thursday evening"."""
        return f"{WEEKDAY_NAMES[self.day.weekday()]} {'morning' if self.part == AM else 'evening'}"


@dataclass(frozen=True)
class Rule:
    """One product's schedule rule in one active routine."""

    key: str  # what the model calls it, "r1". UUIDs are long, and small models garble them.
    rule_id: uuid.UUID
    product_id: uuid.UUID
    product: str
    routine: str
    position: int  # where it comes in its routine's application order
    when: TimeOfDay  # am, pm, both, or either (the planner picks)
    kind: FrequencyKind
    every_n_days: int | None = None
    times_per_week: int | None = None
    weekdays: tuple[int, ...] = ()  # 0 = Monday
    last_used: date | None = None  # its latest use before this plan, from an earlier plan

    def parts(self) -> tuple[str, ...]:
        """The parts of a day it may go in."""
        if self.when == TimeOfDay.AM:
            return (AM,)
        if self.when == TimeOfDay.PM:
            return (PM,)
        return PARTS

    @property
    def fixed_days(self) -> bool:
        """Daily and set-weekday rules have no choice of day; the others do."""
        return self.kind in (FrequencyKind.DAILY, FrequencyKind.WEEKDAYS)

    def min_gap(self) -> int:
        """Fewest days between two uses: 2 means not on consecutive days.

        Every N days means at least N apart. A few times a week (3 or fewer) is spread out, so
        not on consecutive days: DewBetter's own scheduling choice, not a skincare claim.
        """
        if self.kind == FrequencyKind.EVERY_N_DAYS:
            return self.every_n_days
        if self.kind == FrequencyKind.TIMES_PER_WEEK and self.times_per_week <= 3:
            return 2
        return 1

    def how_often(self) -> str:
        part = {
            TimeOfDay.AM: "mornings",
            TimeOfDay.PM: "evenings",
            TimeOfDay.BOTH: "mornings and evenings",
            TimeOfDay.EITHER: "morning or evening",
        }[self.when]
        match self.kind:
            case FrequencyKind.DAILY:
                return f"every day, {part}"
            case FrequencyKind.EVERY_N_DAYS:
                return f"every {self.every_n_days} days, {part}"
            case FrequencyKind.TIMES_PER_WEEK:
                times = "once" if self.times_per_week == 1 else f"{self.times_per_week} times"
                return f"{times} a week, {part}"
            case _:
                days = ", ".join(WEEKDAY_NAMES[d][:3] for d in self.weekdays)
                return f"on {days}, {part}"


@dataclass(frozen=True)
class Clash:
    """Two products that must be kept apart, from a never-together mark."""

    products: frozenset[uuid.UUID]
    names: tuple[str, str]
    same_day: bool  # True: never on the same day. False: never in the same session.

    def describe(self) -> str:
        return "not on the same day" if self.same_day else "not in the same session"


@dataclass(frozen=True)
class Wishes:
    """What the person asked for in their own words, as read and checked (wishes.py, D-062).

    Away days get no sessions: what's due then isn't due. The others are preferences, kept
    whenever the rules allow. Rules always come first.
    """

    away: frozenset[date] = frozenset()
    light: frozenset[date] = frozenset()  # as few products as possible
    parts: tuple[tuple[uuid.UUID, str], ...] = ()  # (product, AM or PM), for "either" products
    not_on: tuple[tuple[uuid.UUID, frozenset[date]], ...] = ()  # keep a product off these days

    def part_for(self, product_id: uuid.UUID) -> str | None:
        return next((part for product, part in self.parts if product == product_id), None)

    def days_off(self, product_id: uuid.UUID) -> frozenset[date]:
        days = [days for product, days in self.not_on if product == product_id]
        return frozenset().union(*days)

    @property
    def empty(self) -> bool:
        return not (self.away or self.light or self.parts or self.not_on)


@dataclass(frozen=True)
class Problem:
    first_day: date
    rules: tuple[Rule, ...]
    clashes: tuple[Clash, ...]
    busy: tuple[Busy, ...]  # in the person's time zone; empty without Google Calendar
    zone: ZoneInfo
    morning: time  # the person's usual times
    evening: time
    now: datetime  # sessions starting before this can't be planned
    # "checked": busy times read from Google Calendar; "not_connected": there's no Google
    # Calendar; "unreadable": it couldn't be read, so busy times aren't checked.
    calendar: str = "checked"
    wishes: Wishes = Wishes()

    @property
    def days(self) -> tuple[date, ...]:
        return tuple(self.first_day + timedelta(days=n) for n in range(DAYS_PER_PLAN))

    @property
    def last_day(self) -> date:
        return self.days[-1]

    def rule(self, key: str) -> Rule | None:
        return next((rule for rule in self.rules if rule.key == key), None)

    def usual_time(self, part: str) -> time:
        return self.morning if part == AM else self.evening

    def starts_at(self, slot: Slot, at: time | None = None) -> datetime:
        return datetime.combine(slot.day, at or self.usual_time(slot.part), self.zone)


@dataclass
class Draft:
    """A plan in progress. Changed only through the tools, which check every change."""

    # rule key -> the slots it's used in
    uses: dict[str, set[Slot]] = field(default_factory=dict)
    # Sessions moved away from the usual time. Every product in the slot moves together.
    times: dict[Slot, time] = field(default_factory=dict)
    # Times the person picked themselves. They may overlap a busy time: the person knows best.
    picked: set[Slot] = field(default_factory=set)
    # Turns the person agreed to skip this week: (rule key, slot). For rules with a choice of
    # day, the slot is only where the turn would have gone; any one skip lowers the count due.
    skipped: set[tuple[str, Slot]] = field(default_factory=set)

    def copy(self) -> "Draft":
        return Draft(
            uses={key: set(slots) for key, slots in self.uses.items()},
            times=dict(self.times),
            picked=set(self.picked),
            skipped=set(self.skipped),
        )

    def slots_of(self, key: str) -> set[Slot]:
        return self.uses.get(key, set())

    def occupied(self) -> set[Slot]:
        """Every slot holding at least one use."""
        return {slot for slots in self.uses.values() for slot in slots}

    def in_slot(self, slot: Slot) -> list[str]:
        """Keys of the rules used in a slot."""
        return sorted(key for key, slots in self.uses.items() if slot in slots)

    def time_of(self, problem: Problem, slot: Slot) -> time:
        return self.times.get(slot) or problem.usual_time(slot.part)

    def skips_of(self, key: str) -> int:
        return sum(1 for skipped_key, _ in self.skipped if skipped_key == key)
