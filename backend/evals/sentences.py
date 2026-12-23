"""The 18 wish sentences and their expected readings (DECISION_LOG.md D-062, D-063).

They were written by the developer, and the reply shape and checks were changed while looking at
them, so a score on them measures fit to them. load_cases() reads sentences other people wrote.

Each sentence has the reading a careful person would give it, after the code's checks
(wishes.check): which days are away or light, which products go morning or evening, which days
to keep a product off. The plan in these sentences starts on Monday 7 December 2026. The
person's products: Vitamin C (morning or evening), Night serum (every other evening), AHA toner
(Mondays and Thursdays), Barrier cream (every evening) and Sunscreen (mornings).
"""

import json
from pathlib import Path

from app.agent import wishes
from tests.agent.factories import DAY, problem, rule

PRODUCTS = (
    rule("r1", "Vitamin C", when="either"),
    rule("r2", "Night serum", kind="every_n_days", every=2),
    rule("r3", "AHA toner", kind="weekdays", weekdays=(0, 3)),
    rule("r4", "Barrier cream"),
    rule("r5", "Sunscreen", when="am"),
)
WEEK = problem(*PRODUCTS)
ID = {r.product: r.product_id for r in PRODUCTS}
D = DAY  # "Mon" ... "Sun" -> the date in this week


def expect(away=(), light=(), parts=(), not_on=()) -> dict:
    """A reading, as comparable sets: (kind, product or "", day or part)."""
    found = {("away", "", D[d]) for d in away} | {("light", "", D[d]) for d in light}
    found |= {("part", product, part) for product, part in parts}
    found |= {("not_on", product, D[d]) for product, days in not_on for d in days}
    return {"items": found}


CASES = [
    ("Keep weekends light", expect(light=["Sat", "Sun"])),
    ("I'm away Thursday to Saturday", expect(away=["Thu", "Fri", "Sat"])),
    ("Vitamin C in the mornings please", expect(parts=[("Vitamin C", "am")])),
    ("No AHA toner on Mondays", expect(not_on=[("AHA toner", ["Mon"])])),
    (
        "I'm travelling from Friday until Sunday, and I'd like vitamin c at night",
        expect(away=["Fri", "Sat", "Sun"], parts=[("Vitamin C", "pm")]),
    ),
    ("Keep Wednesday easy", expect(light=["Wed"])),
    ("I'm away on the 10th", expect(away=["Thu"])),
    ("Don't put the serum on weekends", expect(not_on=[("Night serum", ["Sat", "Sun"])])),
    ("No fragrance please", expect()),
    ("Keep Monday and Tuesday light, and no retinol", expect(light=["Mon", "Tue"])),
    ("Barrier cream in the morning", expect()),  # its routine says evenings
    ("I'm at a wedding all weekend, keep Friday light", expect(away=["Sat", "Sun"], light=["Fri"])),
    ("Vitamin C mornings, sunscreen evenings", expect(parts=[("Vitamin C", "am")])),
    ("I'll be away next week", expect()),  # not this plan's week
    ("No toner on Thursday or Friday", expect(not_on=[("AHA toner", ["Thu", "Fri"])])),
    ("Light days: Tue, Thu", expect(light=["Tue", "Thu"])),
    (
        "Evenings for the vitamin C, and I'm out Saturday",
        expect(away=["Sat"], parts=[("Vitamin C", "pm")]),
    ),
    ("Make it a calm week", expect()),  # too vague to act on
]


def load_cases(path: Path) -> list[tuple[str, dict]]:
    """Sentences other people wrote, with the readings written down before running."""
    cases = []
    for case in json.loads(path.read_text()):
        wanted = case.get("expected", {})
        cases.append(
            (
                case["sentence"],
                expect(
                    away=wanted.get("away", ()),
                    light=wanted.get("light", ()),
                    parts=[tuple(p) for p in wanted.get("parts", ())],
                    not_on=[(product, days) for product, days in wanted.get("not_on", ())],
                ),
            )
        )
    return cases


def as_items(read: wishes.ReadWishes) -> set:
    names = {product_id: name for name, product_id in ID.items()}
    w = read.wishes
    items = {("away", "", d) for d in w.away} | {("light", "", d) for d in w.light}
    items |= {("part", names[p], part) for p, part in w.parts}
    items |= {("not_on", names[p], d) for p, days in w.not_on for d in days}
    return items
