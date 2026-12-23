"""The AI quality gate (DECISION_LOG.md D-066): the shipped model on the test sets, compared with
a recorded baseline. It fails if the AI got worse, so a worse prompt can't merge with CI green.

Run from backend/, with Ollama running and the model pulled:
    .venv/bin/python -m evals.gate --suite wishes
    .venv/bin/python -m evals.gate --suite planner
    .venv/bin/python -m evals.gate --suite planner --mutant planner_no_steps
    .venv/bin/python -m evals.gate --suite wishes --write-baseline

The rules (broken_rules below):
    wishes    no invented wish, ever: the plan would follow something the person never asked for
              sentences read exactly >= the baseline's, less its tolerance
              readings the app's checks stopped <= the baseline's, plus its tolerance: the
              checks keep a worse model's guesses out of the plan, but the model is still worse
    planner   weeks finished >= the baseline's, less its tolerance
              questions and turns left out <= the baseline's, plus its tolerance
Time and the number of model replies are reported, not compared: they depend on the machine.

The baseline (evals/baseline.json) is recorded where the gate runs, on GitHub's CPU runners,
because a model can answer differently on another machine. Exit status: 0 passed, 1 a rule was
broken, 2 the gate couldn't run (no Ollama, no model, or no baseline for the model).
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
from evals.suites import planner_suite, wishes_suite

BASELINE = Path(__file__).with_name("baseline.json")
SUITES = {"wishes": wishes_suite, "planner": planner_suite}
# How far a number may move before it counts as worse, per suite. 0 unless measured noise
# between identical runs says otherwise (D-066).
DEFAULT_TOLERANCE = {
    "wishes": {"exact": 0, "stopped_by_checks": 0},
    "planner": {"finished": 0, "questions": 0, "turns_left_out": 0},
}


class GateCantRun(Exception):
    """Ollama isn't reachable, or doesn't have the model."""


# --- the rules -----------------------------------------------------------------------------------


def broken_rules(suite: str, metrics: dict, recorded: dict) -> list[str]:
    """Each rule this run breaks, in words. Empty if the AI is at least as good as recorded."""
    base, tolerance = recorded["metrics"], recorded["tolerance"]
    broken = []
    if suite == "wishes":
        if metrics["invented"] > 0:
            broken.append(f"{metrics['invented']} invented wish(es); there must be none")
        floor = base["exact"] - tolerance["exact"]
        if metrics["exact"] < floor:
            broken.append(f"{metrics['exact']} sentences read exactly; at least {floor} needed")
        ceiling = base["stopped_by_checks"] + tolerance["stopped_by_checks"]
        if metrics["stopped_by_checks"] > ceiling:
            stopped = metrics["stopped_by_checks"]
            broken.append(
                f"{stopped} readings stopped by the app's checks; at most {ceiling} allowed"
            )
    else:
        floor = base["finished"] - tolerance["finished"]
        if metrics["finished"] < floor:
            broken.append(f"{metrics['finished']} weeks finished; at least {floor} needed")
        for key, words in (("questions", "questions"), ("turns_left_out", "turns left out")):
            ceiling = base[key] + tolerance[key]
            if metrics[key] > ceiling:
                broken.append(f"{metrics[key]} {words}; at most {ceiling} allowed")
    return broken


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


def table(suite: str, metrics: dict, recorded: dict, broken: list[str]) -> str:
    """The run against the baseline, as markdown, for the terminal and GitHub's job summary."""
    lines = [f"### AI quality gate: {suite}", "", "| | baseline | this run |", "|---|---|---|"]
    for key, value in metrics.items():
        before = recorded["metrics"].get(key, "")
        lines.append(f"| {key} | {before} | {value} |")
    lines.append("")
    if broken:
        lines += ["**Failed:**", *(f"- {rule}" for rule in broken)]
    else:
        lines.append("**Passed:** at least as good as the baseline.")
    return "\n".join(lines) + "\n"


def write_baseline(path: Path, suite: str, model: str, ollama: str, metrics: dict) -> None:
    """Record this run as the suite's baseline, keeping any tolerance already set."""
    baseline = json.loads(path.read_text()) if path.exists() else {}
    tolerance = {**DEFAULT_TOLERANCE[suite], **baseline.get(suite, {}).get("tolerance", {})}
    where = "GitHub Actions, CPU" if os.environ.get("GITHUB_ACTIONS") else platform.platform()
    baseline[suite] = {
        "model": model,
        "metrics": metrics,
        "tolerance": tolerance,
        "recorded": {"date": date.today().isoformat(), "where": where, "ollama": ollama},
    }
    path.write_text(json.dumps(baseline, indent=2) + "\n")


# --- the command ---------------------------------------------------------------------------------


def comparable_baseline(args: argparse.Namespace) -> dict:
    """The suite's recorded baseline, if it was recorded with this model. Checked before the
    run, so a run that can't be compared doesn't take half an hour first. Raises GateCantRun."""
    baseline = json.loads(args.baseline.read_text()) if args.baseline.exists() else {}
    recorded = baseline.get(args.suite)
    if recorded is None:
        raise GateCantRun(f"No {args.suite} baseline in {args.baseline}: record one first")
    if recorded["model"] != args.model:
        raise GateCantRun(f"The baseline is for {recorded['model']}; this run uses {args.model}")
    missing = sorted(set(DEFAULT_TOLERANCE[args.suite]) - set(recorded["metrics"]))
    if missing:
        raise GateCantRun(f"The {args.suite} baseline has no {', '.join(missing)}: record it again")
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
        write_baseline(args.baseline, args.suite, args.model, ollama, metrics)
        print(f"Recorded the {args.suite} baseline in {args.baseline}: {metrics}")
        passed, broken = None, []  # nothing to compare with: this run is the baseline
    else:
        broken = broken_rules(args.suite, metrics, recorded)
        passed = not broken
        summary = table(args.suite, metrics, recorded, broken)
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
