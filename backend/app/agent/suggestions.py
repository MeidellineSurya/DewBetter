"""Ways one product could fit the week, given what's already in the draft.

The model calls this through the suggest_days tool, then chooses. Small models are poor at
counting days and spacing by themselves, so the arithmetic is done here: every option keeps the
product's own rules and clashes with nothing already placed. What's left to the model is the
planning: which product to place first, which option to take, when to move a time, and when to
stop and ask the person.

A week has 7 days, so trying every set of days is at most 127 sets (a few thousand when an
"either" product may also go morning or evening). That's quick, and easy to follow.
"""

import itertools
from dataclasses import dataclass

from app.agent.constraints import (
    busy_at,
    busy_label,
    day_label,
    nearby_free_time,
    open_parts,
    rule_issues,
    turns_due,
)
from app.agent.problem import AM, Draft, Problem, Rule, Slot
from app.models.choices import TimeOfDay

MAX_OPTIONS = 3


@dataclass(frozen=True)
class Option:
    slots: tuple[Slot, ...]
    # Busy at the usual time, with a free time near enough to move to without asking.
    to_move: tuple[Slot, ...] = ()
    # Busy at the usual time, with nothing free near enough: the person must be asked.
    blocked: tuple[Slot, ...] = ()


@dataclass(frozen=True)
class Suggestion:
    options: list[Option]  # every turn, clashing with nothing; best first
    fewer: list[Option]  # one turn short; only when no option fits every turn
    ruled_out: list[str]  # why some days can't take it


def missing_turns(problem: Problem, rule: Rule, slots: set[Slot], skipped: set) -> int | None:
    """How many turns these slots leave out, or None if they break any other of the rule's
    own rules (wrong part, too close together, too many...)."""
    issues = rule_issues(problem, rule, slots, skipped)
    if any(issue.code not in ("too_few", "missing") for issue in issues):
        return None
    if rule.fixed_days:
        return len(issues)
    skips = sum(1 for key, _ in skipped if key == rule.key)
    return turns_due(problem, rule) - skips - len({slot.day for slot in slots})


def _candidates(problem: Problem, rule: Rule):
    """Every set of slots the rule could use: each set of open days, with each choice of part
    for "either"."""
    days = [day for day in problem.days if open_parts(problem, rule, day)]
    for size in range(1, len(days) + 1):
        for chosen in itertools.combinations(days, size):
            if rule.when == TimeOfDay.EITHER:
                choices = [open_parts(problem, rule, day) for day in chosen]
                for parts in itertools.product(*choices):
                    yield {Slot(day, part) for day, part in zip(chosen, parts, strict=True)}
            else:
                yield {Slot(day, part) for day in chosen for part in open_parts(problem, rule, day)}


def _partner_slots(problem: Problem, draft: Draft, rule: Rule) -> list[tuple[set[Slot], bool, str]]:
    """For each product this rule's product clashes with: its slots, whether the clash is
    same-day, and its name."""
    by_product: dict = {}
    for other in problem.rules:
        if other.key != rule.key:
            by_product.setdefault(other.product_id, set()).update(draft.slots_of(other.key))
    partners = []
    for clash in problem.clashes:
        if rule.product_id in clash.products:
            [other_id] = clash.products - {rule.product_id}
            other_name = next(name for name in clash.names if name != rule.product)
            partners.append((by_product.get(other_id, set()), clash.same_day, other_name))
    return partners


def _clashes(slots: set[Slot], partners) -> bool:
    for partner_slots, same_day, _ in partners:
        if same_day and {s.day for s in slots} & {s.day for s in partner_slots}:
            return True
        if not same_day and slots & partner_slots:
            return True
    return False


def _option(problem: Problem, draft: Draft, slots: set[Slot]) -> Option:
    to_move, blocked = [], []
    for slot in sorted(slots):
        start = problem.starts_at(slot, draft.time_of(problem, slot))
        if slot in draft.picked or busy_at(problem, start) is None:
            continue
        (to_move if nearby_free_time(problem, slot) else blocked).append(slot)
    return Option(tuple(sorted(slots)), tuple(to_move), tuple(blocked))


def wish_cost(problem: Problem, rule: Rule, slots) -> int:
    """How many of these uses go against the person's wishes (D-062): a choice-of-days product
    on a day they want light, a product on a day they asked to keep it off, or an "either"
    product in the other part of the day from the one they asked for."""
    wishes = problem.wishes
    cost = 0
    if not rule.fixed_days:
        cost += sum(1 for slot in slots if slot.day in wishes.light)
    days_off = wishes.days_off(rule.product_id)
    cost += sum(1 for slot in slots if slot.day in days_off)
    part = wishes.part_for(rule.product_id)
    if part and rule.when == TimeOfDay.EITHER:
        cost += sum(1 for slot in slots if slot.part != part)
    return cost


def _rank(problem: Problem, rule: Rule, option: Option, draft: Draft) -> tuple:
    """Best first: fewest blocked sessions, then fewest moved times, then keeping the person's
    wishes, then one part of the day rather than a mix, then joining sessions that already
    exist, then spread out, then early."""
    days = sorted({slot.day for slot in option.slots})
    smallest_gap = min((b - a).days for a, b in itertools.pairwise(days)) if len(days) > 1 else 7
    mornings = sum(1 for slot in option.slots if slot.part == AM)
    mixed = min(mornings, len(option.slots) - mornings)
    new_sessions = len(set(option.slots) - draft.occupied())
    return (
        len(option.blocked),
        len(option.to_move),
        wish_cost(problem, rule, option.slots),
        mixed,
        new_sessions,
        -smallest_gap,
        days,
    )


def suggest(
    problem: Problem, draft: Draft, rule: Rule, limit: int | None = MAX_OPTIONS
) -> Suggestion:
    partners = _partner_slots(problem, draft, rule)
    full, short = [], []
    for slots in _candidates(problem, rule):
        missing = missing_turns(problem, rule, slots, draft.skipped)
        if missing is None or missing > 1 or _clashes(slots, partners):
            continue
        (full if missing == 0 else short).append(_option(problem, draft, slots))
    full.sort(key=lambda option: _rank(problem, rule, option, draft))
    short.sort(key=lambda option: _rank(problem, rule, option, draft))
    return Suggestion(
        options=full[:limit],
        fewer=[] if full else short[:limit],
        ruled_out=ruled_out(problem, draft, rule, partners),
    )


def ruled_out(problem: Problem, draft: Draft, rule: Rule, partners=None) -> list[str]:
    """Why some of the rule's open days can't take it: a clash, or a busy evening."""
    partners = _partner_slots(problem, draft, rule) if partners is None else partners
    notes = []
    for day in problem.days:
        for part in open_parts(problem, rule, day):
            slot = Slot(day, part)
            for partner_slots, same_day, other in partners:
                if same_day and day in {s.day for s in partner_slots}:
                    notes.append(f"{day_label(day)}: {other} is that day (not on the same day)")
                elif not same_day and slot in partner_slots:
                    notes.append(f"{slot}: {other} is in that session (not in the same session)")
            start = problem.starts_at(slot, draft.time_of(problem, slot))
            block = busy_at(problem, start)
            if block and slot not in draft.picked and nearby_free_time(problem, slot) is None:
                notes.append(f"{slot}: busy {busy_label(block)}, nothing free near the usual time")
    return list(dict.fromkeys(notes))  # without repeats, in order
