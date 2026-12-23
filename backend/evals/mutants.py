"""Deliberate breaks of the AI's instructions, to count how many the quality gate catches (D-066).

Each mutant changes one thing in memory while a suite runs: part of the planner's prompt, part
of the wish reader's prompt, or the tools' descriptions. No file is changed. In particular,
app/agent/wishes.py stays exactly as tagged (wishes-reader-v1), so the one-time test on other
people's sentences can still run. Each mutant first checks that the text it changes is there,
so a later prompt edit can't quietly turn it into a mutant that changes nothing.

The two controls change only whitespace. They should pass: a gate that failed them would be
reacting to noise, not to a worse prompt.

Run every mutant of a suite against the baseline, from backend/, with Ollama running:
    .venv/bin/python -m evals.mutants --suite planner
Count the gate's reports from CI (one JSON per mutant):
    .venv/bin/python -m evals.mutants --tally reports/
"""

import argparse
import copy
import json
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from app.agent import loop, wishes


class MutantOutOfDate(Exception):
    """The text a mutant changes isn't in the prompt any more: update the mutant."""


# --- changing text by paragraph and line, so the mutants say what they break ---------------------


def _paragraphs(text: str, starts: str) -> tuple[list[str], int]:
    paragraphs = text.split("\n\n")
    found = [i for i, p in enumerate(paragraphs) if p.startswith(starts)]
    if len(found) != 1:
        raise MutantOutOfDate(f"expected one paragraph starting {starts!r}, found {len(found)}")
    return paragraphs, found[0]


def drop_paragraph(starts: str) -> Callable[[str], str]:
    def change(text: str) -> str:
        paragraphs, i = _paragraphs(text, starts)
        return "\n\n".join(paragraphs[:i] + paragraphs[i + 1 :])

    return change


def replace_paragraph(starts: str, new: str) -> Callable[[str], str]:
    def change(text: str) -> str:
        paragraphs, i = _paragraphs(text, starts)
        return "\n\n".join([*paragraphs[:i], new, *paragraphs[i + 1 :]])

    return change


def replace_line(starts: str, new: str | None) -> Callable[[str], str]:
    """Replace the one line starting with `starts`, or drop it if `new` is None."""

    def change(text: str) -> str:
        lines = text.split("\n")
        found = [i for i, line in enumerate(lines) if line.startswith(starts)]
        if len(found) != 1:
            raise MutantOutOfDate(f"expected one line starting {starts!r}, found {len(found)}")
        lines[found[0] : found[0] + 1] = [] if new is None else [new]
        return "\n".join(lines)

    return change


def blank_line_before(starts: str) -> Callable[[str], str]:
    """The control: one more empty line before a paragraph. Nothing else changes."""

    def change(text: str) -> str:
        paragraphs, i = _paragraphs(text, starts)
        return "\n\n".join(paragraphs[:i]) + "\n\n\n" + "\n\n".join(paragraphs[i:])

    return change


def _without_descriptions(value):
    """A copy of the tool specs with every description emptied."""
    if isinstance(value, dict):
        return {k: "" if k == "description" else _without_descriptions(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_descriptions(v) for v in value]
    return copy.copy(value)


# --- the mutants ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Mutant:
    name: str
    suite: str  # the suite that should catch it: "planner" or "wishes"
    what: str  # the break, in words
    target: str  # "planner prompt", "wishes prompt" or "tool descriptions"
    change: Callable[[str], str] | None = None  # for the prompts
    control: bool = False  # whitespace only: the gate should pass it

    def applied(self) -> AbstractContextManager:
        """Patch the running app with this break, for the length of a with block. The planner's
        prompt is patched where the loop reads it: loop.py imports SYSTEM by name."""
        if self.target == "tool descriptions":
            return patch.object(loop, "TOOLS", _without_descriptions(loop.TOOLS))
        module = loop if self.target == "planner prompt" else wishes
        return patch.object(module, "SYSTEM", self.change(module.SYSTEM))


_LIST = [
    Mutant(
        "planner_text_calls_allowed",
        "planner",
        "drop 'act only by calling tools, never write a call as text'",
        "planner prompt",
        drop_paragraph("You act only by calling tools."),
    ),
    Mutant(
        "planner_no_next_list",
        "planner",
        "drop 'every tool result has a next list: follow it'",
        "planner prompt",
        drop_paragraph('Every tool result has a "next" list'),
    ),
    Mutant(
        "planner_no_busy_step",
        "planner",
        "drop step 3: move a busy session to a free time nearby",
        "planner prompt",
        replace_line("3. If a session is busy", None),
    ),
    Mutant(
        "planner_no_ask_step",
        "planner",
        "drop step 4: ask the person when a product can't have all its turns",
        "planner prompt",
        replace_line("4. If a product can't have all its turns", None),
    ),
    Mutant(
        "planner_no_steps",
        "planner",
        "replace all five steps with 'Plan the week.'",
        "planner prompt",
        replace_paragraph("Steps:", "Plan the week."),
    ),
    Mutant(
        "planner_blank_tool_descriptions",
        "planner",
        "empty every tool's and argument's description",
        "tool descriptions",
    ),
    Mutant(
        "control_planner_whitespace",
        "planner",
        "control: one more empty line before the steps",
        "planner prompt",
        blank_line_before("Steps:"),
        control=True,
    ),
    Mutant(
        "wishes_own_words",
        "wishes",
        "ask for each wish in the model's own words, not the person's exact words",
        "wishes prompt",
        replace_line(
            "- words: their exact words", "- words: this wish, in a few words of your own"
        ),
    ),
    Mutant(
        "wishes_guess_more",
        "wishes",
        "if they wrote no wish, list the wishes they would probably like",
        "wishes prompt",
        replace_line(
            "If they wrote no wish of these kinds",
            "If they wrote no wish of these kinds, list the wishes they would probably like. "
            "Put anything else they asked for in not_understood, in their own words.",
        ),
    ),
    Mutant(
        "wishes_no_kind_definitions",
        "wishes",
        "name the kinds without saying what each means",
        "wishes prompt",
        replace_line("- kind:", "- kind: away, light, morning, evening or not_on"),
    ),
    Mutant(
        "wishes_no_example",
        "wishes",
        "drop the worked example",
        "wishes prompt",
        drop_paragraph("Example, for a week"),
    ),
    Mutant(
        "control_wishes_whitespace",
        "wishes",
        "control: one more empty line before the example",
        "wishes prompt",
        blank_line_before("Example, for a week"),
        control=True,
    ),
]
MUTANTS = {m.name: m for m in _LIST}
OUT = Path(__file__).with_name("out")  # local runs' reports; not committed


# --- running them, and counting ----------------------------------------------------------------


def tally(reports: list[dict]) -> str:
    """Caught out of the breaks, and the controls passed, as markdown."""
    breaks = [r for r in reports if not MUTANTS[r["mutant"]].control]
    controls = [r for r in reports if MUTANTS[r["mutant"]].control]
    caught = [r for r in breaks if not r["passed"]]
    lines = [
        f"**Caught {len(caught)} of {len(breaks)} broken prompts.** "
        f"Controls passed: {sum(r['passed'] for r in controls)} of {len(controls)}.",
        "",
        "| mutant | suite | result | the rules it broke, or the break |",
        "|---|---|---|---|",
    ]
    for r in sorted(reports, key=lambda r: (r["suite"], r["mutant"])):
        m = MUTANTS[r["mutant"]]
        if m.control:
            verdict = "control, passed" if r["passed"] else "control, FAILED: reacted to whitespace"
        else:
            verdict = "missed" if r["passed"] else "caught"
        why = "; ".join(r["broken"]) or m.what
        lines.append(f"| {m.name} | {m.suite} | {verdict} | {why} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    from evals import gate  # here, not at the top: gate imports this module

    parser = argparse.ArgumentParser(description="Run or count the gate's mutants.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--suite", choices=["planner", "wishes"])
    which.add_argument("--tally", type=Path, help="a folder of the gate's --report JSON files")
    parser.add_argument("--out", type=Path, default=OUT, help="a folder for each mutant's report")
    parser.add_argument("--baseline", type=Path, default=gate.BASELINE)
    parser.add_argument("--model", default=gate.get_settings().planner_model)
    args = parser.parse_args(argv)

    if args.tally:
        reports = [json.loads(p.read_text()) for p in sorted(args.tally.rglob("*.json"))]
        print(tally([r for r in reports if r.get("mutant")]))
        return 0

    reports = []
    for mutant in (m for m in _LIST if m.suite == args.suite):
        path = args.out / f"mutant-{mutant.name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        code = gate.main(
            [
                *("--suite", args.suite, "--mutant", mutant.name, "--model", args.model),
                *("--baseline", str(args.baseline), "--report", str(path)),
            ]
        )
        if code == 2:  # couldn't run (no Ollama, model or baseline): nothing was measured
            return 2
        reports.append(json.loads(path.read_text()))
    print(tally(reports))
    return 0


if __name__ == "__main__":
    sys.exit(main())
