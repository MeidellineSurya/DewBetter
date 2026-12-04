"""Building a week's planning problem from the database and Google Calendar (D-054).

The busy times are read here, by code, before the model starts, through the Phase 9 tool
(app/calendar/tools.py busy_times). The checks need them whether or not the model asks, so a
model that forgets to look at the calendar still can't plan over a busy evening.
"""

import hashlib
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agent.problem import DAYS_PER_PLAN, Clash, Problem, Rule
from app.calendar import connection as google_connection
from app.calendar import google
from app.calendar import tools as calendar_tools
from app.calendar.tools import Busy
from app.models import (
    Plan,
    PlanSession,
    PlanUse,
    Product,
    ProductConflict,
    ProductScheduleRule,
    Routine,
    User,
)
from app.models.choices import (
    FrequencyKind,
    GoogleConnectionStatus,
    InteractionKind,
    PlanStatus,
    TimeOfDay,
)

HISTORY_DAYS = 14  # how far back to look for a product's last use


def rules_for(db: Session, user: User, first_day: date) -> list[Rule]:
    """The rules of every active routine, keyed r1, r2... in routine and application order."""
    rows = db.execute(
        select(ProductScheduleRule, Routine, Product)
        .join(Routine, Routine.id == ProductScheduleRule.routine_id)
        .join(Product, Product.id == ProductScheduleRule.product_id)
        .where(ProductScheduleRule.user_id == user.id, Routine.is_active)
        .order_by(Routine.name, ProductScheduleRule.position, Product.name)
    ).all()
    last = last_uses(db, user, first_day)
    return [
        Rule(
            key=f"r{number}",
            rule_id=rule.id,
            product_id=product.id,
            product=product.name,
            routine=routine.name,
            position=rule.position,
            when=TimeOfDay(rule.time_of_day),
            kind=FrequencyKind(rule.frequency_kind),
            every_n_days=rule.every_n_days,
            times_per_week=rule.times_per_week,
            weekdays=tuple(rule.weekdays or ()),
            last_used=last.get(rule.id),
        )
        for number, (rule, routine, product) in enumerate(rows, start=1)
    ]


def clashes_for(db: Session, user: User, product_ids: set[uuid.UUID]) -> list[Clash]:
    """The never-together marks between these products. "Use with caution" marks are only a
    flag for the person, not a scheduling rule, so they're left out. A user's own mark means
    not on the same day (D-030)."""
    rows = db.scalars(
        select(ProductConflict)
        .where(ProductConflict.user_id == user.id)
        .options(selectinload(ProductConflict.interaction))
    ).all()
    names = dict(
        db.execute(select(Product.id, Product.name).where(Product.id.in_(product_ids))).all()
    )
    same_day: dict[frozenset, bool] = {}
    for row in rows:
        pair = frozenset({row.product_a_id, row.product_b_id})
        if not pair <= product_ids:
            continue
        kind = row.interaction.kind if row.interaction else InteractionKind.AVOID_SAME_DAY
        if kind == InteractionKind.USE_WITH_CAUTION:
            continue
        # Several marks on one pair: the strictest wins.
        same_day[pair] = same_day.get(pair, False) or kind == InteractionKind.AVOID_SAME_DAY
    return [
        Clash(pair, tuple(sorted(names[p] for p in pair)), strict)
        for pair, strict in sorted(same_day.items(), key=lambda item: sorted(item[0]))
    ]


def in_force(db: Session, user: User, first: date, last: date) -> dict[date, uuid.UUID]:
    """Which approved plan is the person's schedule on each day: the latest approved one that
    covers it."""
    plans = db.scalars(
        select(Plan)
        .where(
            Plan.user_id == user.id,
            Plan.status == PlanStatus.APPROVED,
            Plan.first_day <= last,
            Plan.first_day > first - timedelta(days=DAYS_PER_PLAN),
        )
        .order_by(Plan.approved_at)
    ).all()
    found: dict[date, uuid.UUID] = {}
    for plan in plans:  # later approvals overwrite earlier ones
        for offset in range(DAYS_PER_PLAN):
            day = plan.first_day + timedelta(days=offset)
            if first <= day <= last:
                found[day] = plan.id
    return found


def last_uses(db: Session, user: User, before: date) -> dict[uuid.UUID, date]:
    """Each rule's latest use in the days before a plan, by the schedule in force then."""
    schedule = in_force(db, user, before - timedelta(days=HISTORY_DAYS), before - timedelta(1))
    if not schedule:
        return {}
    rows = db.execute(
        select(PlanSession.plan_id, PlanSession.day, PlanUse.schedule_rule_id)
        .join(PlanUse, PlanUse.session_id == PlanSession.id)
        .where(PlanSession.plan_id.in_(set(schedule.values())), PlanSession.day < before)
    ).all()
    last: dict[uuid.UUID, date] = {}
    for plan_id, day, rule_id in rows:
        if rule_id is not None and schedule.get(day) == plan_id:
            last[rule_id] = max(day, last.get(rule_id, day))
    return last


def digest(rules: list[Rule], clashes: list[Clash]) -> str:
    """A fingerprint of what a plan was made from. If it changes, the plan is out of date."""
    parts = [
        (
            str(r.rule_id),
            r.product,
            r.routine,
            r.position,
            r.when,
            r.kind,
            r.every_n_days,
            r.times_per_week,
            r.weekdays,
            str(r.last_used),
        )
        for r in rules
    ] + [(sorted(str(p) for p in c.products), c.same_day) for c in clashes]
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def read_busy(db: Session, user: User, first: date, last: date) -> tuple[list[Busy] | None, str]:
    """Busy times from Google Calendar, and whether they were "checked", there's no Google
    Calendar ("not_connected": no busy times), or it was "unreadable" (None)."""
    connection = google_connection.get_connection(db, user)
    if connection is None or connection.status != GoogleConnectionStatus.CONNECTED:
        return [], "not_connected"
    try:
        return calendar_tools.busy_times(db, user, first, last), "checked"
    except (google.GoogleError, google_connection.NotConnected, calendar_tools.ToolError):
        return None, "unreadable"


def busy_to_json(busy: list[Busy]) -> list[dict]:
    return [{"start": b.start.isoformat(), "end": b.end.isoformat()} for b in busy]


def busy_from_json(rows: list[dict] | None) -> list[Busy]:
    return [
        Busy(datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"]))
        for r in rows or []
    ]


def build(
    db: Session,
    user: User,
    plan: Plan,
    busy: list[Busy] | None,
    now: datetime,
    calendar: str = "checked",
) -> Problem:
    """The problem for a plan, with busy times already read (None: couldn't be read)."""
    rules = rules_for(db, user, plan.first_day)
    clashes = clashes_for(db, user, {rule.product_id for rule in rules})
    zone = calendar_tools.parse_time_zone(plan.time_zone)
    return Problem(
        first_day=plan.first_day,
        rules=tuple(rules),
        clashes=tuple(clashes),
        busy=tuple(busy or ()),
        zone=zone,
        morning=plan.morning_time,
        evening=plan.evening_time,
        now=now.astimezone(zone),
        calendar="unreadable" if busy is None else calendar,
    )
