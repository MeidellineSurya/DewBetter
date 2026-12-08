"""The rules a plan must keep, checked in plain code (DECISION_LOG.md D-054).

No model is involved here. The model proposes; these checks decide what is allowed, so a plan
that breaks a rule can never be shown as ready or copied to Google Calendar.

The rules, for one week of plan:
    how often   daily and set-weekday products on every day they're due; the others as
                many times as their spacing allows (every N days), or N times a week
    spacing     every N days means at least N days apart, counting the last use before the
                plan; 3 or fewer times a week means not on consecutive days
    which part  morning products in the morning, evening ones in the evening; "both" means
                both parts of each day it's used; "either" means one of them a day
    clashes     never-together products are kept off the same day, or out of the same
                session, as their mark says
    calendar    a session doesn't overlap a busy time, unless the person picked the time
    hours       mornings start 05:00 to 11:45 and evenings 17:00 to 23:45, and the planner
                moves a session at most 90 minutes from the usual time without asking
    the past    a session whose usual time has passed today can't be planned

A turn the person agreed to skip (an answered question) no longer counts as missing.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from app.agent.problem import (
    MAX_SILENT_MOVE,
    SESSION_LENGTH,
    WINDOWS,
    Draft,
    Problem,
    Rule,
    Slot,
)
from app.calendar.tools import Busy
from app.models.choices import FrequencyKind, TimeOfDay


@dataclass(frozen=True)
class Issue:
    """One broken rule. `text` is what the model and the trace see.

    Two issues are the same when their code, rule, slot and day match. The text isn't
    compared, since a count in it ("2 of its 4 turns") can change while the issue stays.
    """

    code: str
    text: str = field(compare=False)
    rule: str | None = None  # the rule key, when it's about one product
    slot: Slot | None = None  # the session, when it's about one
    day: date | None = None  # the day, for clashes kept off the same day


def day_label(day: date) -> str:
    return day.strftime("%a %-d %b")  # "Thu 3 Dec"


def hhmm(value: time) -> str:
    return value.strftime("%H:%M")


# --- when a rule is due ------------------------------------------------------------------------


def is_open(problem: Problem, slot: Slot) -> bool:
    """In the plan, not on a day the person is away, and its usual time hasn't passed."""
    return (
        slot.day in problem.days
        and slot.day not in problem.wishes.away
        and problem.starts_at(slot) > problem.now
    )


def open_parts(problem: Problem, rule: Rule, day: date) -> tuple[str, ...]:
    return tuple(part for part in rule.parts() if is_open(problem, Slot(day, part)))


def due_days(problem: Problem, rule: Rule) -> list[date]:
    """The days a daily or set-weekday rule is due, while it can still be planned."""
    days = [day for day in problem.days if open_parts(problem, rule, day)]
    if rule.kind == FrequencyKind.WEEKDAYS:
        days = [day for day in days if day.weekday() in rule.weekdays]
    return days


def turns_due(problem: Problem, rule: Rule) -> int:
    """How many days a rule with a choice of day is used this week.

    As many as its spacing allows, counting from its last use, and at most N for N times a
    week. Taking each open day as soon as the spacing allows gives the most.
    """
    most = rule.times_per_week if rule.kind == FrequencyKind.TIMES_PER_WEEK else len(problem.days)
    count, last = 0, rule.last_used
    for day in problem.days:
        if count == most:
            break
        if not open_parts(problem, rule, day):
            continue
        if last is not None and (day - last).days < rule.min_gap():
            continue
        count, last = count + 1, day
    return count


def turns(problem: Problem, rule: Rule, day: date) -> list[set[Slot]]:
    """What a daily or set-weekday rule needs on a day it's due: one set of acceptable slots
    per use. "both" needs each open part; "either" needs one of them."""
    parts = open_parts(problem, rule, day)
    if rule.when == TimeOfDay.BOTH:
        return [{Slot(day, part)} for part in parts]
    return [{Slot(day, part) for part in parts}]


# --- the checks --------------------------------------------------------------------------------


def rule_issues(problem: Problem, rule: Rule, slots: set[Slot], skipped: set) -> list[Issue]:
    """Everything wrong with one rule's own uses: the week, the part, the past, how often and
    how far apart. Clashes and times involve other rules, so they're checked separately."""
    name, key = rule.product, rule.key
    issues: list[Issue] = []
    valid: set[Slot] = set()
    for slot in sorted(slots):
        if slot.day not in problem.days:
            issues.append(Issue("outside_plan", f"{slot} isn't in this week's plan", key, slot))
        elif slot.part not in rule.parts():
            when = "mornings" if rule.when == TimeOfDay.AM else "evenings"
            issues.append(Issue("wrong_part", f"{name} is for {when}, not {slot}", key, slot))
        elif slot.day in problem.wishes.away:
            issues.append(Issue("away", f"The person is away on {day_label(slot.day)}", key, slot))
        elif not is_open(problem, slot):
            issues.append(Issue("in_the_past", f"{slot} has already started", key, slot))
        else:
            valid.add(slot)

    days_used = sorted({slot.day for slot in valid})
    for day in days_used:
        parts_used = {slot.part for slot in valid if slot.day == day}
        if rule.when == TimeOfDay.EITHER and len(parts_used) > 1:
            text = f"{name} is used morning or evening, not both, on {day_label(day)}"
            issues.append(Issue("twice_a_day", text, key, day=day))
        # (A daily "both" product missing a part is reported below as a missing turn.)
        if rule.when == TimeOfDay.BOTH and not rule.fixed_days:
            for part in open_parts(problem, rule, day):
                if part not in parts_used:
                    text = f"{name} is used mornings and evenings, but not {Slot(day, part)}"
                    issues.append(Issue("both_parts", text, key, Slot(day, part)))

    skipped_here = {slot for skipped_key, slot in skipped if skipped_key == key}
    if rule.fixed_days:
        due = due_days(problem, rule)
        for day in days_used:
            if day not in due:
                text = f"{name} isn't due on {day_label(day)} ({rule.how_often()})"
                issues.append(Issue("not_due", text, key, day=day))
        for day in due:
            for options in turns(problem, rule, day):
                if not options & valid and not options & skipped_here:
                    slot = min(options)
                    text = f"{name} is due {slot} ({rule.how_often()}) but isn't scheduled"
                    issues.append(Issue("missing", text, key, slot))
        return issues

    gap, previous = rule.min_gap(), rule.last_used
    if rule.kind == FrequencyKind.EVERY_N_DAYS:
        apart = f"at least {gap} days apart"
    else:
        apart = "on non-consecutive days"
    for day in days_used:
        if previous is not None and (day - previous).days < gap:
            text = f"{name} on {day_label(previous)} and {day_label(day)}: uses must be {apart}"
            issues.append(Issue("too_close", text, key, day=day))
        previous = day
    due = turns_due(problem, rule) - len(skipped_here)
    if len(days_used) < due:
        text = f"{name} has {len(days_used)} of its {due} turns this week ({rule.how_often()})"
        issues.append(Issue("too_few", text, key))
    elif len(days_used) > due:
        text = f"{name} has {len(days_used)} turns but is due {due} this week"
        issues.append(Issue("too_many", text, key))
    return issues


def product_slots(problem: Problem, draft: Draft) -> dict[uuid.UUID, set[Slot]]:
    """Each product's slots, across all its rules (a product can be in two routines)."""
    found: dict[uuid.UUID, set[Slot]] = {}
    for rule in problem.rules:
        found.setdefault(rule.product_id, set()).update(draft.slots_of(rule.key))
    return found


def clash_issues(problem: Problem, draft: Draft) -> list[Issue]:
    by_product = product_slots(problem, draft)
    issues: list[Issue] = []
    for clash in problem.clashes:
        first, second = sorted(clash.products)
        first_slots, second_slots = by_product.get(first, set()), by_product.get(second, set())
        both = " and ".join(clash.names)
        if clash.same_day:
            shared_days = {s.day for s in first_slots} & {s.day for s in second_slots}
            for day in sorted(shared_days):
                text = f"{both} are both on {day_label(day)}: keep them on different days"
                issues.append(Issue("clash_day", text, day=day))
        else:
            for slot in sorted(first_slots & second_slots):
                text = f"{both} are both in {slot}: keep them in different sessions"
                issues.append(Issue("clash_session", text, slot=slot))
    return issues


def busy_at(problem: Problem, start: datetime) -> Busy | None:
    """The busy time a session starting then would overlap, if any."""
    end = start + SESSION_LENGTH
    return next((b for b in problem.busy if b.start < end and start < b.end), None)


def busy_label(block: Busy) -> str:
    return f"{block.start.strftime('%H:%M')}–{block.end.strftime('%H:%M')}"


def time_issues(problem: Problem, draft: Draft) -> list[Issue]:
    issues: list[Issue] = []
    for slot in sorted(draft.occupied()):
        at = draft.time_of(problem, slot)
        start = problem.starts_at(slot, at)
        earliest, latest = WINDOWS[slot.part]
        if not earliest <= at <= latest:
            text = f"{slot} at {hhmm(at)} is outside {hhmm(earliest)}–{hhmm(latest)}"
            issues.append(Issue("outside_hours", text, slot=slot))
        moved = start - problem.starts_at(slot)
        if slot not in draft.picked and abs(moved) > MAX_SILENT_MOVE:
            text = f"{slot} moved to {hhmm(at)}, too far from the usual time to do without asking"
            issues.append(Issue("moved_too_far", text, slot=slot))
        block = busy_at(problem, start)
        if block is not None and slot not in draft.picked:
            text = f"{slot} at {hhmm(at)} overlaps a busy time, {busy_label(block)}"
            issues.append(Issue("busy", text, slot=slot))
    return issues


def check(problem: Problem, draft: Draft) -> list[Issue]:
    """Every rule the draft breaks. An empty list means the plan is complete and valid."""
    issues: list[Issue] = []
    for rule in problem.rules:
        issues += rule_issues(problem, rule, draft.slots_of(rule.key), draft.skipped)
    return issues + clash_issues(problem, draft) + time_issues(problem, draft)


# --- free times --------------------------------------------------------------------------------


def free_times(problem: Problem, slot: Slot) -> list[time]:
    """Quarter-hour start times in the slot's hours that overlap no busy time and haven't
    passed, nearest the usual time first (the later one on a tie)."""
    earliest, latest = WINDOWS[slot.part]
    usual = problem.starts_at(slot)
    found: list[tuple[timedelta, bool, time]] = []
    current = datetime.combine(slot.day, earliest)
    while current.time() <= latest:
        start = problem.starts_at(slot, current.time())
        if start > problem.now and busy_at(problem, start) is None:
            distance = start - usual
            found.append((abs(distance), distance < timedelta(0), current.time()))
        if current.time() == latest:
            break
        current += timedelta(minutes=15)
    return [at for _, _, at in sorted(found)]


def nearby_free_time(problem: Problem, slot: Slot) -> time | None:
    """The nearest free time the planner may use without asking, or None."""
    found = free_times(problem, slot)  # nearest first, so only the first can be near enough
    if found and abs(problem.starts_at(slot, found[0]) - problem.starts_at(slot)) <= (
        MAX_SILENT_MOVE
    ):
        return found[0]
    return None
