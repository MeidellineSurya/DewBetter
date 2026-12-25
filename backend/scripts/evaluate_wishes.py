"""How well each model reads wishes in a person's own words (DECISION_LOG.md D-062).

Run from backend/, with Ollama running and the models pulled:
    .venv/bin/python scripts/evaluate_wishes.py [--models qwen2.5:7b qwen2.5:3b llama3.2:3b]
    .venv/bin/python scripts/evaluate_wishes.py \
        --cases ../docs/benchmarks/wishes-outside-round-2.json

By default it runs the 28 sentences in evals/sentences.py: the developer's 18 and the first 10
from other people. The reader was changed while looking at them (D-062, D-068), so a score on
them measures fit to them. --cases runs sentences other people wrote instead (D-063). The rules
for that run are set before it:
  - each sentence's expected reading is written down before any model sees it
  - the wish-reading code must be exactly as tagged in OUTSIDE_TAG; the script refuses otherwise
  - it runs once, and the result is published as it comes, with no fixes in between

The file is a JSON list of {"sentence": ..., "expected": {...}}, where expected has any of
    "away": ["Thu", "Fri"], "light": ["Sun"], "parts": [["Vitamin C", "am"]],
    "not_on": [["AHA toner", ["Mon"]]]

The sentences and their readings are in evals/sentences.py. Each sentence has the reading a
careful person would give it, after the code's checks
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
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.sentences import CASES, load_cases  # noqa: E402
from evals.suites import read_wishes  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "docs" / "benchmarks"
# The wish-reading code outside sentences are run against: v1 for the first 10 (D-063, D-067),
# v2 for the next 20 (D-068).
OUTSIDE_TAG = "wishes-reader-v2"
READER = "backend/app/agent/wishes.py"


def reader_is_frozen() -> bool:
    """The wish-reading code is exactly as tagged, with nothing uncommitted."""
    changed = subprocess.run(
        ["git", "diff", "--quiet", OUTSIDE_TAG, "--", READER], cwd=REPO, check=False
    )
    return changed.returncode == 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=["qwen2.5:7b", "qwen2.5:3b", "llama3.2:3b"])
    parser.add_argument("--cases", type=Path, help="sentences other people wrote (D-063)")
    args = parser.parse_args()
    cases, written_by = CASES, "the developer (18) and the first 10 from other people"
    if args.cases:
        if not reader_is_frozen():
            sys.exit(
                f"{READER} differs from {OUTSIDE_TAG}: outside sentences run on that code only"
            )
        cases, written_by = load_cases(args.cases), f"other people ({args.cases.name})"
    report = {"date": date.today().isoformat(), "sentences_by": written_by, "models": {}}
    if args.cases:
        report["reader"] = OUTSIDE_TAG
    for model in args.models:
        report["models"][model] = read_wishes(model, cases)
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
    name = "wishes-outside" if args.cases else "wishes"
    path = OUT / f"{name}-{date.today().isoformat()}.json"
    path.write_text(json.dumps(report, indent=1, default=str) + "\n")
    print(f"\nWrote {path}")


if __name__ == "__main__":
    main()
