"""The 28 wish sentences and their expected readings (DECISION_LOG.md D-062, D-063, D-067, D-068).

DEVELOPER holds the 18 the developer wrote. FIRST_OUTSIDE holds the 10 other people wrote for the
one-time test of D-067. The reader was then fixed while looking at all 28 (D-068), so a score on
them measures fit to them. load_cases() reads sentences other people wrote, for the next fair test.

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


DEVELOPER = [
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

ALL_WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# The first sentences other people wrote, with D-067's answer key. One reading differs: the
# serum "moved" to Tuesday, Thursday and Saturday, which D-068 lets the reader keep off the
# other four days. D-067 published the run on the key as it was then.
FIRST_OUTSIDE = [
    (
        "monday night im going out so i'll probably do my skincare earlier. thursday im sleeping "
        "over at my friend's place so remind me to bring my products lol. might skip the night "
        "serum if i get home too late",
        expect(),
    ),
    (
        "gym every morning this week except wednesday. i'll shower after gym so do my morning "
        "skincare after that. also sunday im going out for a whole day so make sure sunscreen is "
        "included and remind me to reapply",
        expect(),
    ),
    (
        "my skin has been kinda irritated lately so can we skip the aha this week? also dont use "
        "vitamin c on the same night as the night serum, maybe alternate them. keep barrier cream "
        "every night pls",
        expect(not_on=[("AHA toner", ALL_WEEK)]),
    ),
    (
        "got exams tues and wed so i'll probably be up late. can u make the routine super simple "
        "those nights? maybe move my monday aha to sunday night if possible. also i usually "
        "forget sunscreen so remind me every morning",
        expect(light=["Tue", "Wed"], not_on=[("AHA toner", ["Mon"])]),
    ),
    (
        "going to sydney friday morning and coming back sunday night. can u make sure i only need "
        "to pack the essentials? probably wont have much time for skincare while travelling. "
        "also friday night might be too tired for a full routine",
        expect(away=["Fri", "Sat", "Sun"], light=["Fri"]),
    ),
    (
        "have a date on friday night!! wanna make sure my skin looks good so maybe no aha or "
        "anything that could irritate my skin before then. can i do my aha earlier in the week?",
        expect(not_on=[("AHA toner", ["Thu"])]),
    ),
    (
        "honestly i might be too lazy to do my full routine on the weekend 😭 can u make saturday "
        "and sunday night as simple as possible but dont remove anything important",
        expect(light=["Sat", "Sun"]),
    ),
    (
        "going to the beach on tuesday and saturday so i'll be outside a lot. pls make sure i "
        "dont forget sunscreen. also should i avoid using aha before those days??",
        expect(),
    ),
    (
        "monday and thursday are fine for aha but can we move my night serum to tuesday thursday "
        "saturday instead? i prefer using vitamin c in the morning only. dont change the barrier "
        "cream tho",
        expect(
            parts=[("Vitamin C", "am")],
            not_on=[("Night serum", ["Mon", "Wed", "Fri", "Sun"])],
        ),
    ),
    (
        "staying at my bfs place wednesday and thursday night so i'll only bring a few products. "
        "can u plan something with just the essentials for those 2 nights? back to normal "
        "routine friday",
        expect(light=["Wed", "Thu"]),
    ),
]

CASES = DEVELOPER + FIRST_OUTSIDE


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
