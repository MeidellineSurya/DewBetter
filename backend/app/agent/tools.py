"""The tools the planning model may call (DECISION_LOG.md D-054).

Each tool takes JSON arguments from the model and returns a JSON-ready dict. A bad call never
raises: the model gets {"ok": false, "error": ...} and can try again, and the error is saved
in the trace like any other step. Every change to the draft is checked first, so whatever the
model does, the draft never breaks a rule except by leaving something out (which check_plan
then reports, and finish refuses).

Two things make this workable for a small local model, measured in D-055:

- every result has a "next" field: what is left to do, worked out by the checks. The model
  mostly follows it; its own choices are the order, which option to take, and when to ask.
- arguments are read leniently: a product's name where its key ("r2") is expected, a slot
  written as {"day": ..., "part": ...}, a list written as one string, unknown arguments
  ignored. Each call may also carry a "why", the model's one-line reason, kept in the trace.
"""

import json
from datetime import time

from app.agent import wishes
from app.agent.constraints import (
    Issue,
    busy_at,
    busy_label,
    check,
    day_label,
    due_days,
    hhmm,
    is_open,
    nearby_free_time,
    rule_issues,
    turns,
    turns_due,
)
from app.agent.problem import (
    AM,
    MAX_SILENT_MOVE,
    PARTS,
    PM,
    WEEKDAY_NAMES,
    WINDOWS,
    Draft,
    Problem,
    Rule,
    Slot,
)
from app.agent.questions import NotAQuestion, Question, busy_question, short_question
from app.agent.suggestions import missing_turns, suggest

MAX_NEXT_STEPS = 3


class Mistake(ValueError):
    """A call the model should fix. The message tells it how."""


def _object(properties: dict, required: list[str]) -> dict:
    why = {"type": "string", "description": "One short sentence: why you are making this call"}
    return {"type": "object", "properties": {**properties, "why": why}, "required": required}


RULE = {"type": "string", "description": "A product's rule key from get_routines, like r2"}
SLOT = {"type": "string", "description": "A day and part, like 2026-12-10 pm"}

# Sent to Ollama with every request. Descriptions are short: small models read them closely.
SPECS = [
    {
        "name": "get_routines",
        "description": "The products to plan, how often each is due, the clashes, and the days.",
        "parameters": _object({}, []),
    },
    {
        "name": "get_busy_times",
        "description": "When the person is busy in their calendar, and their usual times.",
        "parameters": _object({}, []),
    },
    {
        "name": "suggest_days",
        "description": "Ways one product fits the week, given what is already scheduled.",
        "parameters": _object({"rule": RULE}, ["rule"]),
    },
    {
        "name": "schedule",
        "description": "Add one product to these slots. It keeps the slots it already has.",
        "parameters": _object(
            {"rule": RULE, "slots": {"type": "array", "items": SLOT}}, ["rule", "slots"]
        ),
    },
    {
        "name": "unschedule",
        "description": "Take one product out of these slots, to put it somewhere else.",
        "parameters": _object(
            {"rule": RULE, "slots": {"type": "array", "items": SLOT}}, ["rule", "slots"]
        ),
    },
    {
        "name": "set_time",
        "description": "Move a session to a free time within 90 minutes of the usual time.",
        "parameters": _object(
            {"slot": SLOT, "time": {"type": "string", "description": "HH:MM, like 22:30"}},
            ["slot", "time"],
        ),
    },
    {
        "name": "check_plan",
        "description": "Every problem left in the plan.",
        "parameters": _object({}, []),
    },
    {
        "name": "ask_person",
        "description": (
            "Ask the person about a problem you can't fix without breaking a rule: a busy "
            "session, or a product that can't have a turn (give its rule too)."
        ),
        "parameters": _object({"slot": SLOT, "rule": RULE}, ["slot"]),
    },
    {
        "name": "finish",
        "description": "Hand the plan to the person for review. Only when check_plan is clear.",
        "parameters": _object({}, []),
    },
]
_SPEC = {spec["name"]: spec for spec in SPECS}


def order(rule: Rule) -> tuple:
    """The suggested order: no choice of days first, then the fewest turns."""
    turns_a_week = rule.times_per_week or (7 // rule.every_n_days if rule.every_n_days else 7)
    return (not rule.fixed_days, turns_a_week, rule.routine, rule.position)


class PlannerTools:
    def __init__(self, problem: Problem) -> None:
        self.problem = problem
        self.draft = Draft()
        self.questions: list[Question] = []
        self.finished = False
        self.calls: dict[tuple[str, str], int] = {}  # how often each exact call was made

    def call(self, name: str, arguments: dict | None) -> dict:
        tool = {
            "get_routines": self.get_routines,
            "get_busy_times": self.get_busy_times,
            "suggest_days": self.suggest_days,
            "schedule": self.schedule,
            "unschedule": self.unschedule,
            "set_time": self.set_time,
            "check_plan": self.check_plan,
            "ask_person": self.ask_person,
            "finish": self.finish,
        }.get(name)
        if tool is None:
            names = ", ".join(_SPEC)
            return {"ok": False, "error": f"There's no tool called {name!r}. Tools: {names}."}
        if self.finished:
            return {"ok": False, "error": "The plan is already finished."}
        parameters = _SPEC[name]["parameters"]
        given = dict(arguments) if isinstance(arguments, dict) else {}
        given.pop("why", None)  # kept in the trace, not used by the tool
        ignored = sorted(key for key in given if key not in parameters["properties"])
        for key in ignored:
            given.pop(key)
        missing = [key for key in parameters["required"] if key not in given]
        if missing:
            wanted = ", ".join(key for key in parameters["properties"] if key != "why")
            return {"ok": False, "error": f"{name} needs {', '.join(missing)} ({wanted})."}
        signature = (name, json.dumps(given, sort_keys=True, default=str))
        self.calls[signature] = self.calls.get(signature, 0) + 1
        try:
            result = {"ok": True, **tool(**given)}
        except Mistake as mistake:
            result = {"ok": False, "error": str(mistake), "next": self.next_steps()}
        if ignored:
            result["ignored_arguments"] = ignored
        if self.calls[signature] >= 3:
            result["warning"] = "You have made this exact call before. Do what 'next' says."
        return result

    # --- reading ---------------------------------------------------------------------------

    def get_routines(self) -> dict:
        problem = self.problem
        products = [
            {
                "rule": rule.key,
                "product": rule.product,
                "routine": rule.routine,
                "how_often": rule.how_often(),
                "turns_this_week": self._turns(rule),
                "choice_of_days": not rule.fixed_days,
                "last_used": rule.last_used.isoformat() if rule.last_used else None,
            }
            for rule in problem.rules
        ]
        clashes = [
            {"products": list(clash.names), "keep": clash.describe()} for clash in problem.clashes
        ]
        away = problem.wishes.away
        days = [
            f"{day.isoformat()} {WEEKDAY_NAMES[day.weekday()]}{' (away)' if day in away else ''}"
            for day in problem.days
        ]
        started = [
            str(Slot(day, part))
            for day in problem.days
            for part in PARTS
            if day not in away and not is_open(problem, Slot(day, part))
        ]
        result = {
            "days": days,
            "products": products,
            "clashes": clashes,
            "already_started": started,
            "suggested_order": [rule.key for rule in sorted(problem.rules, key=order)],
            "next": ["Call get_busy_times."],
        }
        if not problem.wishes.empty:
            # Read from the person's own words and checked (wishes.py). suggest_days already
            # puts the options that keep them first.
            result["wishes"] = wishes.labels(problem, problem.wishes)
        return result

    def _turns(self, rule: Rule) -> int:
        if rule.fixed_days:
            return sum(len(turns(self.problem, rule, day)) for day in due_days(self.problem, rule))
        return turns_due(self.problem, rule)

    def get_busy_times(self) -> dict:
        problem = self.problem
        usual = {"am": hhmm(problem.morning), "pm": hhmm(problem.evening)}
        if problem.calendar != "checked":
            words = {"not_connected": "not connected", "unreadable": "couldn't be read"}
            return {
                "calendar": words[problem.calendar],
                "usual_times": usual,
                "busy_at_usual_time": [],
                "next": self.next_steps(),
            }
        busy_sessions = []
        for day in problem.days:
            for part in PARTS:
                slot = Slot(day, part)
                block = busy_at(problem, problem.starts_at(slot))
                if block is None or not is_open(problem, slot):
                    continue
                nearby = nearby_free_time(problem, slot)
                busy_sessions.append(
                    {
                        "slot": str(slot),
                        "busy": busy_label(block),
                        "free_time_nearby": hhmm(nearby) if nearby else None,
                    }
                )
        return {
            "calendar": "checked",
            "usual_times": usual,
            "busy_at_usual_time": busy_sessions,
            "next": self.next_steps(),
        }

    def suggest_days(self, rule: str) -> dict:
        found = self._rule(rule)
        suggestion = suggest(self.problem, self.draft, found)
        result = {"rule": found.key, "product": found.product}
        if suggestion.options:
            result["options"] = [[str(s) for s in o.slots] for o in suggestion.options]
            result["next"] = [f"Call schedule with rule {found.key} and one of the options."]
            blocked = suggestion.options[0].blocked
            if blocked:
                result["next"].append(
                    f"{blocked[0]} is busy with nothing free nearby. Keep it in the plan, and "
                    f"then call ask_person with slot {blocked[0]}."
                )
        elif suggestion.fewer:
            result["options"] = []
            result["one_turn_short"] = [[str(s) for s in o.slots] for o in suggestion.fewer]
            result["next"] = [
                f"No option gives every turn. Call schedule with rule {found.key} and a "
                "one_turn_short option, then ask_person about the missing turn."
            ]
        else:
            result["options"] = []
            slot = self._question_slot(found)
            result["next"] = [
                f"Nothing fits {found.product}. Call ask_person with slot {slot} and rule "
                f"{found.key}."
                if slot
                else f"Nothing fits {found.product}. Call check_plan."
            ]
        if suggestion.ruled_out:
            result["ruled_out"] = suggestion.ruled_out
        return result

    # --- changing the draft ----------------------------------------------------------------

    def schedule(self, rule: str, slots: list[str] | str) -> dict:
        found = self._rule(rule)
        added = {self._slot(text) for text in _as_list(slots)}
        wanted = self.draft.slots_of(found.key) | added
        trial = self.draft.copy()
        trial.uses[found.key] = wanted
        own = rule_issues(self.problem, found, wanted, trial.skipped)
        broken = [issue.text for issue in own if issue.code not in ("too_few", "missing")]
        new_clashes = [
            issue.text
            for issue in set(check(self.problem, trial)) - set(check(self.problem, self.draft))
            if issue.code in ("clash_day", "clash_session")
        ]
        if broken or new_clashes:
            already = sorted(str(s) for s in self.draft.slots_of(found.key))
            raise Mistake(
                "Not scheduled: "
                + "; ".join(broken + new_clashes)
                + f". {found.product} is already in {already or 'no slots'}. Call suggest_days "
                f"with rule {found.key}, and unschedule any slot that isn't in the option."
            )
        self.draft = trial
        return {
            "product": found.product,
            "now_in": [str(s) for s in sorted(wanted)],
            "next": self.next_steps(),
        }

    def unschedule(self, rule: str, slots: list[str] | str) -> dict:
        found = self._rule(rule)
        removed = {self._slot(text) for text in _as_list(slots)}
        kept = self.draft.slots_of(found.key) - removed
        self.draft.uses[found.key] = kept
        for slot in removed:
            if slot not in self.draft.occupied():
                self.draft.times.pop(slot, None)  # an empty session keeps no moved time
        return {
            "product": found.product,
            "now_in": [str(s) for s in sorted(kept)],
            "next": self.next_steps(),
        }

    def set_time(self, slot: str, time: str) -> dict:  # noqa: A002 - the model's word for it
        where = self._slot(slot)
        at = _time(time)
        problem = self.problem
        if where not in self.draft.occupied():
            raise Mistake(f"Nothing is scheduled in {where} yet.")
        earliest, latest = WINDOWS[where.part]
        if not earliest <= at <= latest:
            raise Mistake(f"{where} sessions start between {hhmm(earliest)} and {hhmm(latest)}.")
        start = problem.starts_at(where, at)
        nearby = nearby_free_time(problem, where)
        instead = (
            f"Use {hhmm(nearby)}, which is free."
            if nearby
            else f"Nothing is free within 90 minutes: call ask_person with slot {where}."
        )
        if abs(start - problem.starts_at(where)) > MAX_SILENT_MOVE:
            raise Mistake(f"{hhmm(at)} is more than 90 minutes from the usual time. {instead}")
        block = busy_at(problem, start)
        if block is not None:
            raise Mistake(f"{hhmm(at)} overlaps a busy time, {busy_label(block)}. {instead}")
        if start <= problem.now:
            raise Mistake(f"{hhmm(at)} on {day_label(where.day)} has already passed.")
        self.draft.times[where] = at
        return {"session": str(where), "time": hhmm(at), "next": self.next_steps()}

    def check_plan(self) -> dict:
        open_problems = [i.text for i in self._uncovered(check(self.problem, self.draft))]
        open_problems += [text for text, _ in self._left_out_too_much()]
        open_problems += [miss.text for miss in self._wishes_to_keep()]
        return {
            "problems": open_problems or "none",
            "asked": [question.title for question in self.questions],
            "sessions": len(self.draft.occupied()),
            "next": self.next_steps(),
        }

    def ask_person(self, slot: str, rule: str | None = None) -> dict:
        question = self._question(self._slot(slot), self._rule(rule) if rule else None)
        if any(
            (q.kind, q.slot, q.rules) == (question.kind, question.slot, question.rules)
            for q in self.questions
        ):
            raise Mistake("You've already asked about that.")
        self.questions.append(question)
        return {
            "asked": question.title,
            "choices": [choice.label for choice in question.choices],
            "next": self.next_steps(),
        }

    def finish(self) -> dict:
        # Questions were written against the draft as it was then; write them again for the
        # final draft, and drop any that no longer apply.
        current = []
        for question in self.questions:
            rule = self.problem.rule(question.rules[0]) if question.kind == "short" else None
            try:
                current.append(self._question(question.slot, rule))
            except Mistake:
                continue
        self.questions = current
        left = self._uncovered(check(self.problem, self.draft))
        if left or self._left_out_too_much() or self._wishes_to_keep() or not self.draft.occupied():
            raise Mistake("Not finished yet.")
        self.finished = True
        return {"sessions": len(self.draft.occupied()), "questions": len(self.questions)}

    # --- what's left -----------------------------------------------------------------------

    def next_steps(self) -> list[str]:
        """What's left to do, in the suggested order: products not yet scheduled, then each
        problem with the call that fixes it, then finish."""
        steps = [
            f"Call suggest_days with rule {rule.key} ({rule.product})."
            for rule in sorted(self.problem.rules, key=order)
            if not self.draft.slots_of(rule.key) and not self._settled(rule)
        ]
        if not steps:
            for issue in self._uncovered(check(self.problem, self.draft)):
                hint = self._fix_for(issue)
                if hint not in steps:
                    steps.append(hint)
            steps += [hint for _, hint in self._left_out_too_much() if hint not in steps]
            steps += [miss.hint for miss in self._wishes_to_keep() if miss.hint not in steps]
        return steps[:MAX_NEXT_STEPS] or ["Call finish."]

    def _left_out_too_much(self) -> list[tuple[str, str]]:
        """Products asked about as short of a turn, but with more turns missing than need be.

        A question stands for a product's missing turns, so without this a model could place
        one turn, ask, and leave the person to agree to skipping the rest. A product may only
        miss the turns no option avoids: the best option's busy sessions, or the one turn an
        option one turn short leaves out. Returns (problem, the call that fixes it), naming
        the slots to add, because small models follow a precise call far better than advice.
        """
        found = []
        for question in self.questions:
            if question.kind != "short":
                continue
            rule = self.problem.rule(question.rules[0])
            slots = self.draft.slots_of(rule.key)
            missing = missing_turns(self.problem, rule, slots, self.draft.skipped)
            suggestion = suggest(self.problem, self.draft, rule)
            best = (suggestion.options or suggestion.fewer or [None])[0]
            if missing is None or best is None:
                continue  # breaks another rule (check_plan says so), or nothing fits at all
            allowed = len(best.blocked) + (0 if suggestion.options else 1)
            if missing <= allowed:
                continue
            to_add = sorted(set(best.slots) - slots - set(best.blocked))
            hint = (
                f"Call schedule with rule {rule.key} and slots {[str(s) for s in to_add]}."
                if to_add
                else f"Call suggest_days with rule {rule.key}, and schedule its first option."
            )
            found.append((f"{rule.product} is missing {missing} turns, but more of them fit", hint))
        return found

    def _wishes_to_keep(self) -> list:
        """The person's wishes that another option would keep, within the rules (D-062)."""
        if self.problem.wishes.empty:
            return []
        return [miss for miss in wishes.misses(self.problem, self.draft) if miss.avoidable]

    def _settled(self, rule: Rule) -> bool:
        """Has no uses, but that's in hand: skipped, or asked about."""
        return any(key == rule.key for key, _ in self.draft.skipped) or any(
            q.kind == "short" and rule.key in q.rules for q in self.questions
        )

    def _fix_for(self, issue: Issue) -> str:
        problem = self.problem
        if issue.code == "busy":
            nearby = nearby_free_time(problem, issue.slot)
            if nearby is not None:
                return f"Call set_time with slot {issue.slot} and time {hhmm(nearby)}."
            return f"Call ask_person with slot {issue.slot}, and no rule."
        rule = problem.rule(issue.rule) if issue.rule else None
        if rule is None:
            return f"Fix: {issue.text}."
        if issue.code in ("too_few", "missing"):
            options = suggest(problem, self.draft, rule).options
            if any(not option.blocked for option in options):
                return f"Call suggest_days with rule {rule.key} and schedule one of its options."
            slot = self._question_slot(rule)
            if slot is not None:
                return f"Call ask_person with slot {slot} and rule {rule.key}."
        return f"Call suggest_days with rule {rule.key} and schedule one of its options."

    def _question_slot(self, rule: Rule) -> Slot | None:
        """Where to ask about the product's missing turn: a busy session that stops its best
        option if there is one, or else the first of its slots where the question works."""
        blocked = [s for o in suggest(self.problem, self.draft, rule).options for s in o.blocked]
        everywhere = [Slot(day, part) for day in self.problem.days for part in rule.parts()]
        for slot in dict.fromkeys(blocked + everywhere):
            if slot not in self.draft.slots_of(rule.key):
                try:
                    short_question(self.problem, self.draft, slot, rule)
                except NotAQuestion:
                    continue
                return slot
        return None

    # --- helpers ---------------------------------------------------------------------------

    def _question(self, slot: Slot, rule: Rule | None) -> Question:
        try:
            if rule is None:
                return busy_question(self.problem, self.draft, slot)
            return short_question(self.problem, self.draft, slot, rule)
        except NotAQuestion as reason:
            if rule is not None:  # a busy session asked about with a rule attached
                try:
                    return busy_question(self.problem, self.draft, slot)
                except NotAQuestion:
                    pass
            raise Mistake(str(reason)) from None

    def _uncovered(self, issues: list[Issue]) -> list[Issue]:
        return [i for i in issues if not any(q.covers(i) for q in self.questions)]

    def _rule(self, text: object) -> Rule:
        text = str(text).strip()
        found = self.problem.rule(text) or next(
            (r for r in self.problem.rules if r.product.lower() == text.lower()), None
        )
        if found is None:
            keys = ", ".join(rule.key for rule in self.problem.rules)
            raise Mistake(f"No rule {text!r}. The rules are {keys}.")
        return found

    def _slot(self, value: object) -> Slot:
        text = _slot_text(value).replace("morning", AM).replace("evening", PM)
        try:
            slot = Slot.parse(text)
        except ValueError:
            raise Mistake(f"{text!r} isn't a slot. Write slots like '2026-12-10 pm'.") from None
        if slot.day not in self.problem.days:
            first, last = self.problem.first_day, self.problem.last_day
            raise Mistake(f"{slot} isn't in this plan, which runs {first} to {last}.")
        return slot


def _slot_text(value: object) -> str:
    """A slot as text, from "2026-12-10 pm" or {"day": "2026-12-10", "part": "pm"}."""
    if isinstance(value, dict):
        if "slot" in value:
            return str(value["slot"])
        day = value.get("day") or value.get("date")
        part = value.get("part") or value.get("time_of_day")
        return f"{day} {part}"
    return str(value).strip().strip("'\"")


def _as_list(value: object) -> list:
    if isinstance(value, str):  # "a, b" or "['a', 'b']"
        return [
            piece for piece in (p.strip() for p in value.strip().strip("[]").split(",")) if piece
        ]
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    raise Mistake("slots must be a list, like ['2026-12-07 pm', '2026-12-09 pm'].")


def _time(text: object) -> time:
    try:
        return time.fromisoformat(str(text).strip())
    except ValueError:
        raise Mistake(f"{text!r} isn't a time. Write times like 22:30.") from None
