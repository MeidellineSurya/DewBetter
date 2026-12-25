"""Wishes in the person's own words: read by a model, checked and applied by code (D-062).

    "I'm away Thursday to Saturday. Keep weekends light. Vitamin C in the mornings."

1. read     one call to the planning model lists each wish, as one of four fixed kinds: away
            days, light days, a product in the morning or evening, days to keep a product off.
            Each wish quotes the words it came from. Ollama is given the JSON schema, so the
            reply always has that shape.
2. check    code keeps a wish only if it can be traced to what the person wrote: the quote is
            really in their text, a product wish's words name that product, a day wish's words
            name a day. Then only this plan's days and this person's products. Anything else is
            shown back as "couldn't use" in their own words, never guessed at.
3. apply    away days get no sessions. The rest are preferences: suggestions keep them first,
            and the planner may not finish while one it could keep isn't kept (misses below).

Turning words into structure is the part only a model can do here. The arithmetic of days and
spacing stays in code, where it's tested. The person sees what was understood before approving.

Why one list of quoted wishes, not a list per kind: with four lists the reply had to have, the
small models filled every one, even for "no fragrance please" (D-062 has the numbers).
"""

import json
import re
import uuid
from dataclasses import dataclass
from datetime import date

import httpx2 as httpx

from app.agent.problem import AM, PM, WEEKDAY_NAMES, Draft, Problem, Rule, Slot, Wishes
from app.agent.suggestions import suggest, wish_cost
from app.config import get_settings
from app.models.choices import TimeOfDay

# Tests swap in a fake Ollama here (an httpx MockTransport); None means real network calls.
transport: httpx.BaseTransport | None = None

MAX_WISHES_LENGTH = 500

KINDS = ("away", "light", "morning", "evening", "not_on")
SCHEMA = {
    "type": "object",
    "properties": {
        "wishes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "words": {"type": "string"},
                    "kind": {"enum": list(KINDS)},
                    "product": {"type": "string"},
                    "days": {"type": "array", "items": {"enum": list(WEEKDAY_NAMES)}},
                },
                "required": ["words", "kind", "product", "days"],
            },
        },
        "not_understood": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["wishes", "not_understood"],
}

# The example uses products and days of its own, so that copying it shows: its words aren't in
# the person's text, and check() drops what isn't.
SYSTEM = """\
You read what a person wants from their skincare week and list each wish they wrote, as JSON.
One item per wish:
- words: their exact words for this wish
- kind: away (weekdays with no skincare at all; if they will still use some products that \
day, it isn't away), light (weekdays to keep light), morning or evening (a product they want \
only then), not_on (a product to keep off some weekdays)
- product: for morning, evening and not_on, the product's name as written in the product list; \
otherwise ""
- days: for away, light and not_on, the weekdays it covers; otherwise []
If they wrote no wish of these kinds, the list is empty. Put anything else they asked for in \
not_understood, in their own words.

Example, for a week with the products Retinol serum and Toner:
What they want: off to my sister's Tuesday to Thursday, retinol at night
{"wishes": [{"words": "off to my sister's Tuesday to Thursday", "kind": "away", "product": "", \
"days": ["Tuesday", "Wednesday", "Thursday"]}, {"words": "retinol at night", "kind": "evening", \
"product": "Retinol serum", "days": []}], "not_understood": []}\
"""

# Words that name a day: weekdays, short or long, groups of them, and dates like "the 10th".
# A cheap check that a day wish came from words about days, not a proof the days are right.
DAY_WORDS = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    r"|mon|tues?|wed|thu(?:rs?)?|fri|sat|sun|weekend|weekday"
    r"|today|tonight|tomorrow|all week|this week|every day|daily"
    r"|\d{1,2}(?:st|nd|rd|th)?)s?\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReadWishes:
    wishes: Wishes = Wishes()
    unread: tuple[str, ...] = ()  # what couldn't be used, to show the person
    ignored: tuple[str, ...] = ()  # readings not in the person's words: for the trace only


# --- reading -------------------------------------------------------------------------------------


def ask_model(text: str, problem: Problem, model: str) -> dict:
    """One /api/chat call. Raises httpx errors, or ValueError for a reply that isn't JSON."""
    settings = get_settings()
    products = sorted({rule.product for rule in problem.rules})
    days = ", ".join(f"{WEEKDAY_NAMES[d.weekday()]} {d:%-d %b}" for d in problem.days)
    question = f"Products: {', '.join(products)}\nThe week: {days}\nWhat they want: {text}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": question},
        ],
        "format": SCHEMA,
        "stream": False,
        "keep_alive": settings.planner_keep_alive,
        "options": {"temperature": 0, "seed": 1, "num_predict": 600},
    }
    with httpx.Client(timeout=settings.planner_timeout_seconds, transport=transport) as client:
        response = client.post(f"{settings.ollama_url}/api/chat", json=payload)
    response.raise_for_status()
    content = response.json().get("message", {}).get("content", "")
    try:
        reply = json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError("The model's reply wasn't JSON") from error
    if not isinstance(reply, dict):
        raise ValueError("The model's reply wasn't a JSON object")
    return reply


def check(reply: dict, problem: Problem, text: str) -> ReadWishes:
    """Keep each wish that traces back to the person's words and fits this plan; say what didn't."""
    by_weekday = {WEEKDAY_NAMES[day.weekday()]: day for day in problem.days}
    either = {r.product_id for r in problem.rules if r.when == TimeOfDay.EITHER}
    unread: list[str] = []
    ignored: list[str] = []
    # What the model couldn't fit is shown back as the person's words, so it must be their
    # words: a model once copied the prompt's list of dates here.
    for item in _list(reply.get("not_understood")):
        said = str(item).strip()
        (unread if _quotes(said, text) else ignored).append(said)
    away: set[date] = set()
    light: set[date] = set()
    parts: dict[uuid.UUID, str] = {}
    not_on: list[tuple[uuid.UUID, frozenset[date]]] = []

    for item in _objects(reply.get("wishes")):
        words = str(item.get("words") or "").strip()
        kind = item.get("kind")
        days = frozenset(by_weekday[n] for n in _list(item.get("days")) if n in by_weekday)
        if not words or not _quotes(words, text):
            ignored.append(json.dumps(item))  # not something they wrote
            continue
        if kind not in KINDS:
            unread.append(words)
            continue
        if kind in ("away", "light", "not_on") and (not days or not DAY_WORDS.search(words)):
            unread.append(f"{words}: names no day in this plan")
            continue
        if kind == "away":
            away |= days
            continue
        if kind == "light":
            light |= days
            continue
        rule = _product(problem, item.get("product"))
        if rule is None or not _names(words, rule.product):
            unread.append(f"{words}: no product of yours by that name")
        elif kind == "not_on":
            not_on.append((rule.product_id, days))
        elif rule.product_id not in either:
            unread.append(f"{words}: {rule.product}'s routine already sets when it's used")
        else:
            parts[rule.product_id] = AM if kind == "morning" else PM

    wishes = Wishes(
        away=frozenset(away),
        light=frozenset(light),
        parts=tuple(parts.items()),
        not_on=tuple(not_on),
    )
    kept_unread = tuple(dict.fromkeys(u for u in unread if u.strip()))
    return ReadWishes(wishes, kept_unread, tuple(ignored))


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def _quotes(words: str, text: str) -> bool:
    """The words are in the text, ignoring case, spacing and punctuation."""
    return f" {' '.join(_tokens(words))} " in f" {' '.join(_tokens(text))} "


# Words in a product's name that are also how people say when: "sunday night" isn't about Night
# serum (D-068).
TIME_WORDS = frozenset({"morning", "evening", "night", "day", "week"})


def _names(words: str, product: str) -> bool:
    """The words name the product: one of its name's words (3 letters or more) is there,
    allowing a plural. "the serum" names Night serum; "no retinol" and "sunday night" don't.
    Day and time words in a name don't count, unless the name has no other words."""
    said = _tokens(words)
    long_words = [w for w in _tokens(product) if len(w) >= 3]
    naming = [w for w in long_words if w not in TIME_WORDS and not DAY_WORDS.fullmatch(w)]
    return any(
        said_word.startswith(name_word) for name_word in naming or long_words for said_word in said
    )


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _objects(value) -> list[dict]:
    return [item for item in _list(value) if isinstance(item, dict)]


def _product(problem: Problem, name) -> Rule | None:
    """The person's product by name: exactly, ignoring case, or the one whose name contains it."""
    if not isinstance(name, str) or not name.strip():
        return None
    wanted = name.strip().casefold()
    exact = [r for r in problem.rules if r.product.casefold() == wanted]
    if exact:
        return exact[0]
    containing = {r.product_id: r for r in problem.rules if wanted in r.product.casefold()}
    return next(iter(containing.values())) if len(containing) == 1 else None


# --- saying it back ------------------------------------------------------------------------------


def _days(days) -> str:
    names = [WEEKDAY_NAMES[d.weekday()] for d in sorted(days)]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def labels(problem: Problem, wishes: Wishes) -> list[str]:
    """The wishes in plain words, as the person will check them."""
    names = {rule.product_id: rule.product for rule in problem.rules}
    found = []
    if wishes.away:
        found.append(f"Away {_days(wishes.away)}: no sessions then")
    if wishes.light:
        found.append(f"Keep {_days(wishes.light)} light")
    for product, part in wishes.parts:
        found.append(
            f"{names.get(product, 'A product')} in the {'mornings' if part == AM else 'evenings'}"
        )
    for product, days in wishes.not_on:
        found.append(f"{names.get(product, 'A product')} not on {_days(days)}")
    return found


# --- wishes the plan doesn't keep ----------------------------------------------------------------


@dataclass(frozen=True)
class Miss:
    text: str  # for the person and the model
    rule: str  # the rule key
    avoidable: bool  # another option keeps more of the wishes within the rules
    hint: str | None = None  # the calls that would keep them
    remove: tuple[Slot, ...] = ()  # those calls' slots
    add: tuple[Slot, ...] = ()


def misses(problem: Problem, draft: Draft) -> list[Miss]:
    found = []
    for rule in problem.rules:
        slots = draft.slots_of(rule.key)
        cost = wish_cost(problem, rule, slots)
        if not cost:
            continue
        trial = draft.copy()
        trial.uses.pop(rule.key, None)
        options = [o for o in suggest(problem, trial, rule, limit=None).options if not o.blocked]
        # Keeping the most wishes, then changing the fewest slots.
        best = min(
            options,
            key=lambda o: (wish_cost(problem, rule, o.slots), len(set(o.slots) ^ slots)),
            default=None,
        )
        if best is not None and wish_cost(problem, rule, best.slots) < cost:
            remove = sorted(slots - set(best.slots))
            add = sorted(set(best.slots) - slots)
            hint = (
                f"Call unschedule with rule {rule.key} and slots {[str(s) for s in remove]}, "
                f"then schedule with rule {rule.key} and slots {[str(s) for s in add]}."
            )
            found.append(
                Miss(
                    _describe(problem, rule, slots), rule.key, True, hint, tuple(remove), tuple(add)
                )
            )
        else:
            reason = (
                f"it's due {rule.how_often()}" if rule.fixed_days else "no other days fit its rules"
            )
            found.append(Miss(f"{_describe(problem, rule, slots)} ({reason})", rule.key, False))
    return found


def _describe(problem: Problem, rule: Rule, slots: set[Slot]) -> str:
    wishes = problem.wishes
    parts = []
    light = [s.day for s in slots if s.day in wishes.light] if not rule.fixed_days else []
    if light:
        parts.append(f"{rule.product} is on {_days(set(light))}, which you wanted light")
    off = [s.day for s in slots if s.day in wishes.days_off(rule.product_id)]
    if off:
        parts.append(f"{rule.product} is on {_days(set(off))}, which you asked to keep it off")
    wanted = wishes.part_for(rule.product_id)
    if wanted and rule.when == TimeOfDay.EITHER:
        other = [s.day for s in slots if s.part != wanted]
        if other:
            when = "mornings" if wanted == AM else "evenings"
            parts.append(f"{rule.product} isn't in the {when} on {_days(set(other))}")
    return "; ".join(parts)


# --- stored with the plan ------------------------------------------------------------------------


def to_json(read: ReadWishes) -> dict:
    wishes = read.wishes
    return {
        "away": sorted(d.isoformat() for d in wishes.away),
        "light": sorted(d.isoformat() for d in wishes.light),
        "parts": [{"product_id": str(p), "part": part} for p, part in wishes.parts],
        "not_on": [
            {"product_id": str(p), "days": sorted(d.isoformat() for d in days)}
            for p, days in wishes.not_on
        ],
        "unread": list(read.unread),
    }


def from_json(data: dict | None) -> ReadWishes:
    if not data:
        return ReadWishes()
    wishes = Wishes(
        away=frozenset(date.fromisoformat(d) for d in data.get("away", [])),
        light=frozenset(date.fromisoformat(d) for d in data.get("light", [])),
        parts=tuple((uuid.UUID(p["product_id"]), p["part"]) for p in data.get("parts", [])),
        not_on=tuple(
            (uuid.UUID(p["product_id"]), frozenset(date.fromisoformat(d) for d in p["days"]))
            for p in data.get("not_on", [])
        ),
    )
    return ReadWishes(wishes, tuple(data.get("unread", [])))
