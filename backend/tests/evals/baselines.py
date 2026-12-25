"""Baselines and runs for the gate's tests, shaped like the real ones (D-066)."""

from evals.rules import NO_TOLERANCE, per_week
from evals.sentences import CASES
from evals.weeks import scenarios

MODEL = "qwen2.5:7b"
WEEKS = list(scenarios())  # the 9 test weeks' names, in order

# Each week's (questions, turns left out) in the CI baseline of 2026-12-23. None: not finished.
CI_WEEKS = [(2, 2), (0, 0), (0, 0), (1, 1), (0, 0), (0, 0), (0, 0), (3, 4), (1, 7)]


def planner_run(outcomes: list[tuple[int, int] | None]) -> dict:
    """A planner run as the suite reports it: totals over the finished weeks, and each week."""
    runs = [
        {"scenario": name, "finished": False}
        if outcome is None
        else {
            "scenario": name,
            "finished": True,
            "questions": outcome[0],
            "turns_left_out": outcome[1],
        }
        for name, outcome in zip(WEEKS, outcomes, strict=True)
    ]
    finished = [r for r in runs if r["finished"]]
    metrics = {
        "weeks": len(runs),
        "finished": len(finished),
        "questions": sum(r["questions"] for r in finished),
        "turns_left_out": sum(r["turns_left_out"] for r in finished),
    }
    return {"metrics": metrics, "runs": runs}


def changed(outcomes: list, **weeks: tuple[int, int] | None) -> list:
    """The outcomes with some weeks changed, by number: changed(CI_WEEKS, w8=None)."""
    copy = list(outcomes)
    for week, outcome in weeks.items():
        copy[int(week.removeprefix("w")) - 1] = outcome
    return copy


def planner_baseline(outcomes: list = CI_WEEKS, **tolerance: int) -> dict:
    run = planner_run(outcomes)
    return {
        "model": MODEL,
        "metrics": run["metrics"],
        "per_week": per_week(run["runs"]),
        "tolerance": {**NO_TOLERANCE["planner"], **tolerance},
    }


WISHES_METRICS = {
    "sentences": 28,
    "exact": 18,
    "missed": 0,
    "invented": 0,
    "invented_on_developers": 0,
    "stopped_by_checks": 4,
}
SENTENCES = [sentence for sentence, _ in CASES]


def wishes_run(**changes: int) -> dict:
    return {"metrics": {**WISHES_METRICS, **changes}}


def wishes_baseline(**tolerance: int) -> dict:
    return {
        "model": MODEL,
        "metrics": WISHES_METRICS,
        "per_sentence": dict.fromkeys(SENTENCES, True),
        "tolerance": {**NO_TOLERANCE["wishes"], **tolerance},
    }
