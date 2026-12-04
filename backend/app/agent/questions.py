"""Questions for the person, when a rule can't be kept without their say (D-054).

The model decides *when* to ask, by calling ask_person about a session. The words and the
choices are made here, from the checks' facts, so a small model can't misstate someone's
calendar or offer a choice that breaks a rule. Every choice is tried on a copy of the draft
first, and kept only if it fixes the problem without causing a new one.

Two kinds, matching the two ways a plan gets stuck:
    busy    a session is busy at its usual time, with nothing free within 90 minutes
    short   a product can't have a turn it's due, because of a clash or a busy time there
"""

from dataclasses import dataclass, field
from datetime import time

from app.agent.constraints import (
    Issue,
    busy_at,
    busy_label,
    check,
    free_times,
    hhmm,
    nearby_free_time,
    rule_issues,
)
from app.agent.problem import AM, WEEKDAY_NAMES, Draft, Problem, Rule, Slot
from app.agent.suggestions import missing_turns, suggest

MAX_TIME_CHOICES = 2
MAX_SWAPS = 2


class NotAQuestion(ValueError):
    """There's nothing to ask about there. The message says what to do instead."""


@dataclass
class Choice:
    label: str
    detail: str | None
    kind: str  # "time", "move", "skip", "swap" or "pick_time"
    # What picking it changes. A list of {"op": ..., ...}; see apply_edits.
    edits: list[dict] = field(default_factory=list)


@dataclass
class Question:
    kind: str  # "busy" or "short"
    slot: Slot
    rules: list[str]  # the rule keys it's about
    title: str
    detail: str
    ruled_out: list[str]
    choices: list[Choice]

    def covers(self, issue: Issue) -> bool:
        """Whether this open question stands for an issue, so the plan can be shown for review
        with the issue still there."""
        if self.kind == "busy":
            return issue.code == "busy" and issue.slot == self.slot
        [key] = self.rules
        return issue.rule == key and issue.code in ("too_few", "missing")


# --- applying an answer ------------------------------------------------------------------------


def apply_edits(draft: Draft, edits: list[dict]) -> Draft:
    """A copy of the draft with a choice's edits made. Edits name slots as "2026-12-03 pm".

    {"op": "time", "slot", "time": "23:45"}  the session's time, picked by the person
    {"op": "add", "rule", "slot"}           use the rule in the slot
    {"op": "remove", "rule", "slot"}        stop using it there (it moves somewhere else)
    {"op": "skip", "rule", "slot"}          skip the rule's turn there this week
    """
    changed = draft.copy()
    for edit in edits:
        slot = Slot.parse(edit["slot"])
        match edit["op"]:
            case "time":
                changed.times[slot] = time.fromisoformat(edit["time"])
                changed.picked.add(slot)
            case "add":
                changed.uses.setdefault(edit["rule"], set()).add(slot)
            case "remove":
                changed.uses.get(edit["rule"], set()).discard(slot)
            case "skip":
                changed.uses.get(edit["rule"], set()).discard(slot)
                changed.skipped.add((edit["rule"], slot))
            case _:
                raise ValueError(f"Unknown edit {edit['op']!r}")
        if not any(slot in slots for slots in changed.uses.values()):
            changed.times.pop(slot, None)
            changed.picked.discard(slot)
    return changed


def _fixes(problem: Problem, draft: Draft, question: Question, choice: Choice) -> bool:
    """Picking the choice removes what the question is about and causes nothing new."""
    before = set(check(problem, draft))
    after = set(check(problem, apply_edits(draft, choice.edits)))
    return not any(question.covers(issue) for issue in after) and after <= before


# --- words -------------------------------------------------------------------------------------


def names(items: list[str]) -> str:
    """ "a", "a and b", "a, b and c"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _weekday(slot: Slot) -> str:
    return WEEKDAY_NAMES[slot.day.weekday()]


def _that(slot: Slot) -> str:
    return "that morning" if slot.part == AM else "that evening"


def _next_turn(problem: Problem, draft: Draft, rule: Rule, after: Slot) -> str | None:
    later = sorted(slot for slot in draft.slots_of(rule.key) if slot.day > after.day)
    if rule.fixed_days:
        return f"Back as usual on {_weekday(later[0])}" if later else None
    if later:
        return f"{rule.product}’s next turn is {_weekday(later[0])}"
    return f"{rule.product}’s next turn is next week"


def _time_choices(problem: Problem, slot: Slot, block, extra_edits: list[dict]) -> list[Choice]:
    """The nearest free time after the busy time, and the nearest before it."""
    found = free_times(problem, slot)
    later = [at for at in found if problem.starts_at(slot, at) >= block.end]
    earlier = [at for at in found if problem.starts_at(slot, at) < block.start]
    choices = []
    for at, label, detail in ((later, "Later", "After you’re free"), (earlier, "Earlier", None)):
        if at:
            edits = [*extra_edits, {"op": "time", "slot": str(slot), "time": hhmm(at[0])}]
            choices.append(
                Choice(f"{label}, at {hhmm(at[0])}", detail or "Before you’re busy", "time", edits)
            )
    return choices[:MAX_TIME_CHOICES]


def _pick_time(extra_edits: list[dict]) -> Choice:
    return Choice("I’ll pick a time", None, "pick_time", list(extra_edits))


# --- busy sessions -----------------------------------------------------------------------------


def busy_question(problem: Problem, draft: Draft, slot: Slot) -> Question:
    keys = draft.in_slot(slot)
    if not keys:
        raise NotAQuestion(f"Nothing is scheduled in {slot}, so there's nothing to ask about")
    block = busy_at(problem, problem.starts_at(slot, draft.time_of(problem, slot)))
    if block is None or slot in draft.picked:
        raise NotAQuestion(f"{slot} isn't busy at its time, so there's nothing to ask about")
    nearby = nearby_free_time(problem, slot)
    if nearby is not None:
        raise NotAQuestion(f"{hhmm(nearby)} is free on that day: call set_time instead of asking")

    rules = sorted((problem.rule(key) for key in keys), key=lambda r: (r.routine, r.position))
    products = [rule.product for rule in rules]
    routines = list(dict.fromkeys(rule.routine for rule in rules))
    verb = "is" if len(products) == 1 else "are"
    question = Question(
        kind="busy",
        slot=slot,
        rules=keys,
        title=f"{slot.describe()} is full. Where should {names(routines)} go?",
        detail=f"You’re busy {busy_label(block)}. {names(products)} {verb} due {_that(slot)}.",
        ruled_out=[],
        choices=[],
    )

    candidates = _time_choices(problem, slot, block, [])
    move = _move_choice(problem, draft, slot, rules, question)
    if move is not None:
        candidates.append(move)
    skip_edits = [{"op": "skip", "rule": rule.key, "slot": str(slot)} for rule in rules]
    next_turns = [_next_turn(problem, draft, rule, slot) for rule in rules]
    skip_detail = next((text for text in next_turns if text), None)
    candidates.append(Choice(f"Skip {slot.describe()} this week", skip_detail, "skip", skip_edits))
    question.choices = [c for c in candidates if _fixes(problem, draft, question, c)]
    question.choices.append(_pick_time([]))
    return question


def _move_choice(
    problem: Problem, draft: Draft, slot: Slot, rules: list[Rule], question: Question
) -> Choice | None:
    """Move every product in the session to another day, if each one can go somewhere."""
    if any(rule.fixed_days for rule in rules):
        return None  # a daily product can't move, so the session stays busy
    edits, moves = [], []
    trial = draft
    for rule in rules:
        target = _best_move(problem, trial, rule, slot, question)
        if target is None:
            return None
        step = [
            {"op": "remove", "rule": rule.key, "slot": str(slot)},
            {"op": "add", "rule": rule.key, "slot": str(target)},
        ]
        trial = apply_edits(trial, step)
        edits += step
        moves.append(f"{rule.product} to {_weekday(target)}")
    return Choice(f"Move {names(moves)}", "Nothing clashes there", "move", edits)


def _best_move(
    problem: Problem, draft: Draft, rule: Rule, slot: Slot, question: Question
) -> Slot | None:
    """The nearest other slot the rule can move to without breaking anything. Records the
    days next to it that would clash, for the question's "ruled out" notes."""
    current = draft.slots_of(rule.key)
    options = []
    for day in problem.days:
        for part in rule.parts():
            target = Slot(day, part)
            if target == slot or target in current:
                continue
            moved = (current - {slot}) | {target}
            if missing_turns(problem, rule, moved, draft.skipped) != 0:
                continue
            trial = draft.copy()
            trial.uses[rule.key] = moved
            new = set(check(problem, trial)) - set(check(problem, draft))
            if new:
                if abs((day - slot.day).days) == 1 and any(
                    i.code in ("clash_day", "clash_session") for i in new
                ):
                    question.ruled_out.append(
                        f"Moving {rule.product} to {_weekday(target)} would put it with "
                        f"something it clashes with, so that isn't offered."
                    )
                continue
            options.append((abs((day - slot.day).days), target))
    return min(options)[1] if options else None


# --- products short of a turn ------------------------------------------------------------------


def short_question(problem: Problem, draft: Draft, slot: Slot, rule: Rule) -> Question:
    issues = rule_issues(problem, rule, draft.slots_of(rule.key), draft.skipped)
    if not any(issue.code in ("too_few", "missing") for issue in issues):
        raise NotAQuestion(f"{rule.product} already has all its turns this week")
    if slot.part not in rule.parts() or slot.day not in problem.days:
        raise NotAQuestion(f"{rule.product} can't go in {slot}: ask about one of its own slots")
    if slot in draft.slots_of(rule.key):
        raise NotAQuestion(f"{rule.product} is already in {slot}")

    # Options that go through a busy session with nothing free nearby don't count: that's
    # exactly what the person may need to be asked about.
    fits = [option for option in suggest(problem, draft, rule).options if not option.blocked]
    if fits:
        example = " ".join(str(s) for s in fits[0].slots)
        raise NotAQuestion(
            f"{rule.product} can have all its turns: schedule one of suggest_days' options, "
            f"such as {example}"
        )
    partners = _partners_in(problem, draft, rule, slot)
    block = busy_at(problem, problem.starts_at(slot, draft.time_of(problem, slot)))
    blocked = block is not None and slot not in draft.picked
    if not partners and not blocked:
        raise NotAQuestion(
            f"Nothing clashes with {rule.product} in {slot} and it isn't busy: ask about the "
            f"session where a clash or a busy time stops it"
        )

    reason = (
        f"{names([p.product for p in partners])} {'is' if len(partners) == 1 else 'are'} there"
        if partners
        else f"you’re busy {busy_label(block)}"
    )
    question = Question(
        kind="short",
        slot=slot,
        rules=[rule.key],
        title=f"{rule.product} doesn’t fit {slot.describe()}",
        detail=f"It’s due {rule.how_often()}. This is where a turn would go, but {reason}.",
        ruled_out=[],
        choices=[],
    )
    candidates: list[Choice] = []
    if partners:
        for partner in partners[:MAX_SWAPS]:
            partner_slots = [s for s in draft.slots_of(partner.key) if s.day == slot.day]
            skips = [{"op": "skip", "rule": partner.key, "slot": str(s)} for s in partner_slots]
            replan = _replan_with(problem, apply_edits(draft, skips), rule, slot)
            if replan is not None:
                candidates.append(
                    Choice(
                        f"Use {rule.product} instead of {partner.product} on {_weekday(slot)}",
                        f"{partner.product} skips {_weekday(slot)} this week",
                        "swap",
                        skips + replan,
                    )
                )
    else:
        for choice in _time_choices(problem, slot, block, []):
            timed = apply_edits(_with_use(draft, slot), choice.edits)
            replan = _replan_with(problem, timed, rule, slot)
            if replan is not None:
                choice.edits = replan + choice.edits  # the uses first, so the time is kept
                candidates.append(choice)
    candidates.append(_skip_missing(problem, draft, rule, slot))
    question.choices = [c for c in candidates if _fixes(problem, draft, question, c)]
    if blocked and not partners:
        picked = _with_use(draft, slot)
        picked.picked.add(slot)  # whatever time they pick, it's theirs
        replan = _replan_with(problem, picked, rule, slot)
        if replan is not None:
            question.choices.append(_pick_time(replan))
    return question


def _skip_missing(problem: Problem, draft: Draft, rule: Rule, slot: Slot) -> Choice:
    """Skip every turn the product is missing this week, starting with the one asked about."""
    issues = rule_issues(problem, rule, draft.slots_of(rule.key), draft.skipped)
    if rule.fixed_days:
        where = sorted({i.slot for i in issues if i.code == "missing"}, key=lambda s: s != slot)
    else:
        count = missing_turns(problem, rule, draft.slots_of(rule.key), draft.skipped) or 0
        spare = [
            Slot(day, part)
            for day in problem.days
            for part in rule.parts()
            if Slot(day, part) not in draft.slots_of(rule.key) | {slot}
            and (rule.key, Slot(day, part)) not in draft.skipped
        ]
        where = ([slot] + spare)[:count]  # a turn with no fixed day needs only a distinct slot
    edits = [{"op": "skip", "rule": rule.key, "slot": str(s)} for s in where]
    if len(edits) == 1:
        return Choice(f"Skip one turn of {rule.product} this week", None, "skip", edits)
    return Choice(
        f"Skip the {len(edits)} turns of {rule.product} that don’t fit", None, "skip", edits
    )


def _with_use(draft: Draft, slot: Slot) -> Draft:
    """A copy where the slot holds a placeholder use, so a time can be set on it."""
    trial = draft.copy()
    trial.uses.setdefault("_placeholder", set()).add(slot)
    return trial


def _replan_with(problem: Problem, trial: Draft, rule: Rule, slot: Slot) -> list[dict] | None:
    """Edits that give the rule all its turns, one of them in the slot, in the trial draft.
    None if there's no such way."""
    trial = trial.copy()
    trial.uses.pop("_placeholder", None)
    option = next(
        (o for o in suggest(problem, trial, rule).options if slot in o.slots and not o.blocked),
        None,
    )
    if option is None:
        return None
    current, wanted = trial.slots_of(rule.key), set(option.slots)
    removes = [{"op": "remove", "rule": rule.key, "slot": str(s)} for s in sorted(current - wanted)]
    adds = [{"op": "add", "rule": rule.key, "slot": str(s)} for s in sorted(wanted - current)]
    return removes + adds


def _partners_in(problem: Problem, draft: Draft, rule: Rule, slot: Slot) -> list[Rule]:
    """The rules whose products clash with this one and are on that day (or in that slot)."""
    found = []
    for clash in problem.clashes:
        if rule.product_id not in clash.products:
            continue
        [other_id] = clash.products - {rule.product_id}
        for other in problem.rules:
            if other.product_id != other_id:
                continue
            slots = draft.slots_of(other.key)
            there = any(s.day == slot.day for s in slots) if clash.same_day else slot in slots
            if there and other not in found:
                found.append(other)
    return found
