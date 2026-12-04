"""Small builders for planning problems, so tests read like the week they describe.

The plan in these tests starts on Monday 7 December 2026, in Paris, and the clock reads noon
the day before unless a test says otherwise.
"""

import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.agent.problem import Clash, Draft, Problem, Rule, Slot
from app.calendar.tools import Busy
from app.models.choices import FrequencyKind, TimeOfDay

ZONE = ZoneInfo("Europe/Paris")
MONDAY = date(2026, 12, 7)
NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DAY = {name: MONDAY + timedelta(days=n) for n, name in enumerate(NAMES)}


def rule(
    key: str,
    product: str,
    when: str = "pm",
    kind: str = "daily",
    every: int | None = None,
    times: int | None = None,
    weekdays: tuple[int, ...] = (),
    routine: str = "Wind down",
    position: int = 0,
    last_used: date | None = None,
    product_id: uuid.UUID | None = None,
) -> Rule:
    return Rule(
        key=key,
        rule_id=uuid.uuid4(),
        product_id=product_id or uuid.uuid5(uuid.NAMESPACE_DNS, product),
        product=product,
        routine=routine,
        position=position,
        when=TimeOfDay(when),
        kind=FrequencyKind(kind),
        every_n_days=every,
        times_per_week=times,
        weekdays=weekdays,
        last_used=last_used,
    )


def clash(first: Rule, second: Rule, same_day: bool = True) -> Clash:
    products = frozenset({first.product_id, second.product_id})
    return Clash(products, (first.product, second.product), same_day)


def busy(day: str, start: str, end: str) -> Busy:
    return Busy(
        datetime.combine(DAY[day], time.fromisoformat(start), ZONE),
        datetime.combine(DAY[day], time.fromisoformat(end), ZONE),
    )


def problem(
    *rules: Rule,
    clashes: tuple[Clash, ...] = (),
    busy_times: tuple[Busy, ...] = (),
    now: datetime | None = None,
) -> Problem:
    return Problem(
        first_day=MONDAY,
        rules=rules,
        clashes=clashes,
        busy=busy_times,
        zone=ZONE,
        morning=time(7, 30),
        evening=time(22, 0),
        now=now or datetime.combine(MONDAY - timedelta(days=1), time(12, 0), ZONE),
    )


def slot(text: str) -> Slot:
    """ "Thu pm" -> Thursday evening of the test week."""
    day, part = text.split()
    return Slot(DAY[day], part)


def slots(*texts: str) -> set[Slot]:
    return {slot(text) for text in texts}


def every(part: str) -> set[Slot]:
    return {Slot(day, part) for day in DAY.values()}


def draft(**uses: set[Slot]) -> Draft:
    return Draft(uses={key: set(value) for key, value in uses.items()})


def codes(issues) -> list[tuple]:
    """Issues as (code, rule, slot or day) for easy comparing."""
    return sorted((i.code, i.rule, str(i.slot or i.day)) for i in issues)
