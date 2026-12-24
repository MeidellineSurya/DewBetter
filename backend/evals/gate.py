"""The AI quality gate (DECISION_LOG.md D-066): the shipped model on the test sets, compared with
a recorded baseline. It fails if the AI got worse, so a worse prompt can't merge with CI green.

Run from backend/, with Ollama running and the model pulled:
    .venv/bin/python -m evals.gate --suite wishes
    .venv/bin/python -m evals.gate --suite planner
    .venv/bin/python -m evals.gate --suite planner --mutant planner_no_steps
    .venv/bin/python -m evals.gate --suite wishes --write-baseline

The rules are in evals/rules.py. Time and the number of model replies are reported, not
compared: they depend on the machine.

The baseline (evals/baseline.json) is recorded where the gate runs, on GitHub's CPU runners,
because a model can answer differently on another machine. Recording it keeps the tolerances,
which are set by hand from the mutants' controls. Record it again when the test sets change.
Exit status: 0 passed, 1 a rule was broken, 2 the gate couldn't run (no Ollama, no model, or no
baseline for this model and these test weeks or sentences).
"""

import argparse
import json
import os
import platform
import sys
from contextlib import nullcontext
from datetime import date
from pathlib import Path

import httpx2 as httpx

from app.config import get_settings
from evals import mutants
from evals.rules import NO_TOLERANCE, WORDS, broken_rules, compared, per_week
from evals.sentences import CASES
from evals.suites import planner_suite, wishes_suite
from evals.weeks import scenarios

BASELINE = Path(__file__).with_name("baseline.json")
SUITES = {"wishes": wishes_suite, "planner": planner_suite}


class GateCantRun(Exception):
    """Ollama isn't reachable, doesn't have the model, or there's no baseline to compare with."""


# --- Ollama --------------------------------------------------------------------------------------


def ollama_version(model: str) -> str:
    """Ollama's version, after checking it has the model. Raises GateCantRun."""
    url = get_settings().ollama_url
    try:
        with httpx.Client(timeout=10) as client:
            version = client.get(f"{url}/api/version").json()["version"]
            names = {m["name"] for m in client.get(f"{url}/api/tags").json()["models"]}
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise GateCantRun(f"Ollama isn't reachable at {url}: start it first") from error
    if model not in names:
        raise GateCantRun(f"Ollama doesn't have {model}: run `ollama pull {model}`")
    return version


# --- reporting -----------------------------------------------------------------------------------


def cpu_name() -> str:
    """The processor's name, so each report says which kind of machine it came from. In CI,
    every runner is made to run the same CPU code (.github/actions/start-model)."""
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def table(suite: str, result: dict, recorded: dict, broken: list[str]) -> str:
    """The run against the baseline, as markdown, for the terminal and GitHub's job summary:
    the numbers compared first, then the others."""
    lines = [f"### AI quality gate: {suite}", "", "| | baseline | this run |", "|---|---|---|"]
    numbers = compared(suite, result, recorded)
    for key, (before, now) in numbers.items():
        lines.append(f"| **{WORDS[key]}** | {before} | {now} |")
    for key, now in result["metrics"].items():
        if key not in numbers:
            lines.append(f"| {key} | {recorded['metrics'].get(key, '')} | {now} |")
    lines.append("")
    if broken:
        lines += ["**Failed:**", *(f"- {rule}" for rule in broken)]
    else:
        lines.append("**Passed:** at least as good as the baseline.")
    return "\n".join(lines) + "\n"


def write_baseline(path: Path, suite: str, model: str, ollama: str, result: dict) -> None:
    """Record this run as the suite's baseline, keeping any tolerance already set. For the
    planner, each week's outcome too: the rules compare the weeks finished in both."""
    baseline = json.loads(path.read_text()) if path.exists() else {}
    tolerance = {**NO_TOLERANCE[suite], **baseline.get(suite, {}).get("tolerance", {})}
    where = "GitHub Actions, CPU" if os.environ.get("GITHUB_ACTIONS") else platform.platform()
    baseline[suite] = {
        "model": model,
        "metrics": result["metrics"],
        "tolerance": tolerance,
        "recorded": {
            "date": date.today().isoformat(),
            "where": where,
            "cpu": cpu_name(),
            "ollama": ollama,
        },
    }
    if suite == "planner":
        baseline[suite]["per_week"] = per_week(result["runs"])
    if suite == "wishes":
        baseline[suite]["per_sentence"] = {r["sentence"]: r["exact"] for r in result["runs"]}
    path.write_text(json.dumps(baseline, indent=2) + "\n")


# --- the command ---------------------------------------------------------------------------------


def comparable_baseline(args: argparse.Namespace) -> dict:
    """The suite's recorded baseline, if it was recorded with this model and these test weeks.
    Checked before the run, so a run that can't be compared doesn't take half an hour first.
    Raises GateCantRun."""
    baseline = json.loads(args.baseline.read_text()) if args.baseline.exists() else {}
    recorded = baseline.get(args.suite)
    if recorded is None:
        raise GateCantRun(f"No {args.suite} baseline in {args.baseline}: record one first")
    if recorded["model"] != args.model:
        raise GateCantRun(f"The baseline is for {recorded['model']}; this run uses {args.model}")
    missing = sorted(set(NO_TOLERANCE[args.suite]) - set(recorded["metrics"]))
    if missing:
        raise GateCantRun(f"The {args.suite} baseline has no {', '.join(missing)}: record it again")
    if args.suite == "planner" and set(recorded.get("per_week", {})) != set(scenarios()):
        raise GateCantRun("The planner baseline isn't for these test weeks: record it again")
    if args.suite == "wishes" and set(recorded.get("per_sentence", {})) != {s for s, _ in CASES}:
        raise GateCantRun("The wishes baseline isn't for these sentences: record it again")
    return recorded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--suite", choices=list(SUITES), required=True)
    parser.add_argument("--model", default=get_settings().planner_model)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write-baseline", action="store_true", help="record this run instead")
    parser.add_argument("--mutant", choices=sorted(mutants.MUTANTS), help="break one thing first")
    parser.add_argument("--report", type=Path, help="write the full run here, as JSON")
    args = parser.parse_args(argv)

    mutant = mutants.MUTANTS.get(args.mutant)
    if mutant is not None and mutant.suite != args.suite:
        parser.error(f"{mutant.name} breaks the {mutant.suite} suite, not {args.suite}")
    if mutant is not None and args.write_baseline:
        parser.error("a baseline is recorded from the real prompts, not a mutant")
    try:
        recorded = None if args.write_baseline else comparable_baseline(args)
        ollama = ollama_version(args.model)
    except GateCantRun as error:
        print(error, file=sys.stderr)
        return 2

    with mutant.applied() if mutant else nullcontext():
        result = SUITES[args.suite](args.model)
    metrics = result["metrics"]

    if args.write_baseline:
        write_baseline(args.baseline, args.suite, args.model, ollama, result)
        print(f"Recorded the {args.suite} baseline in {args.baseline}: {metrics}")
        passed, broken = None, []  # nothing to compare with: this run is the baseline
    else:
        broken = broken_rules(args.suite, result, recorded)
        passed = not broken
        summary = table(args.suite, result, recorded, broken)
        if mutant is not None:
            summary = f"Mutant `{mutant.name}`: {mutant.what}\n\n{summary}"
        print("\n" + summary)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
                out.write(summary + "\n")

    # Written for a recorded baseline too, so its sentence-by-sentence outcome can be checked.
    if args.report:
        report = {
            "suite": args.suite,
            "model": args.model,
            "ollama": ollama,
            "cpu": cpu_name(),
            "mutant": args.mutant,
            "wrote_baseline": args.write_baseline,
            "passed": passed,
            "broken": broken,
            **result,
        }
        args.report.write_text(json.dumps(report, indent=1, default=str) + "\n")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
