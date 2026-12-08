"""How well each model reads wishes in a person's own words (DECISION_LOG.md D-062).

Run from backend/, with Ollama running and the models pulled:
    .venv/bin/python scripts/evaluate_wishes.py [--models qwen2.5:7b qwen2.5:3b llama3.2:3b]

Each sentence has the reading a careful person would give it, after the code's checks
(wishes.check): which days are away or light, which products go morning or evening, which
days to keep a product off. Scored per sentence and per wish:

    exact      the whole reading matches
    missed     a wish in the sentence that wasn't read
    invented   a wish read that the sentence doesn't contain: the worse error, because the
               plan would follow something the person never asked for
    stopped    readings the code's checks threw out (not in the person's words, a product or
               day the words don't name): without the checks, most of these would be invented

The plan in these sentences starts on Monday 7 December 2026. The person's products: Vitamin C
(morning or evening), Night serum (every other evening), AHA toner (Mondays and Thursdays),
Barrier cream (every evening) and Sunscreen (mornings).
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx2 as httpx  # noqa: E402

from app.agent import wishes  # noqa: E402
from tests.agent.factories import DAY, problem, rule  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "docs" / "benchmarks"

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


def as_items(read: wishes.ReadWishes) -> set:
    names = {product_id: name for name, product_id in ID.items()}
    w = read.wishes
    items = {("away", "", d) for d in w.away} | {("light", "", d) for d in w.light}
    items |= {("part", names[p], part) for p, part in w.parts}
    items |= {("not_on", names[p], d) for p, days in w.not_on for d in days}
    return items


def run(model: str) -> dict:
    runs, started = [], perf_counter()
    for sentence, wanted in CASES:
        try:
            reply = wishes.ask_model(sentence, WEEK, model)
            read = wishes.check(reply, WEEK, sentence)
            got, error = as_items(read), None
            said_unclear = [str(u) for u in reply.get("not_understood") or []]
            stopped = [*read.ignored, *(u for u in read.unread if u not in said_unclear)]
        except (httpx.HTTPError, ValueError) as caught:
            got, error, stopped = set(), str(caught) or type(caught).__name__, []
        expected = wanted["items"]
        runs.append(
            {
                "sentence": sentence,
                "exact": got == expected,
                "missed": len(expected - got),
                "invented": len(got - expected),
                "read": sorted(str(item) for item in got),
                "stopped": stopped,
                "error": error,
            }
        )
        print(f"{model:12} {'ok ' if got == expected else 'BAD'} {sentence}", flush=True)
    return {
        "summary": {
            "exact": f"{sum(r['exact'] for r in runs)}/{len(runs)}",
            "wishes_expected": sum(len(w["items"]) for _, w in CASES),
            "missed": sum(r["missed"] for r in runs),
            "invented": sum(r["invented"] for r in runs),
            "stopped": sum(len(r["stopped"]) for r in runs),
            "seconds": round(perf_counter() - started, 1),
        },
        "runs": runs,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=["qwen2.5:7b", "qwen2.5:3b", "llama3.2:3b"])
    args = parser.parse_args()
    report = {"date": date.today().isoformat(), "models": {}}
    for model in args.models:
        report["models"][model] = run(model)
    print()
    print("| model | sentences read exactly | missed | invented | stopped by checks | seconds |")
    print("|---|---|---|---|---|---|")
    total = report["models"][args.models[0]]["summary"]["wishes_expected"]
    for model, result in report["models"].items():
        s = result["summary"]
        missed = f"{s['missed']} of {total}"
        print(
            f"| {model} | {s['exact']} | {missed} | {s['invented']} | {s['stopped']} "
            f"| {s['seconds']} |"
        )
    path = OUT / f"wishes-{date.today().isoformat()}.json"
    path.write_text(json.dumps(report, indent=1, default=str) + "\n")
    print(f"\nWrote {path}")


if __name__ == "__main__":
    main()
