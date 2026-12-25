"""The AI quality gate's rules (D-066): which numbers are compared with the baseline, and how far
each may move. Used by the gate on a run, and by the mutants' tally to judge reports again.

    wishes    no invented wish on the developer's 18 sentences, ever: the plan would follow
              something the person never asked for
              wishes invented on all 28 <= the baseline's, plus its tolerance: on the 10 that
              other people wrote, the reader still invents some (D-067, D-068)
              sentences read exactly >= the baseline's, less its tolerance
              readings the app's checks stopped <= the baseline's, plus its tolerance: the
              checks keep a worse model's guesses out of the plan, but the model is still worse
    planner   weeks finished >= the baseline's, less its tolerance
              questions and turns left out <= the baseline's, plus its tolerance, counted on the
              weeks finished both in the baseline and in this run

Why only the weeks finished in both: a week that doesn't finish takes its questions out of the
totals. Compared as totals, losing a week would hide a worse plan in another week.

The tolerances are set from harmless edits, the mutants' controls: each allows the most any
control moved that number (tolerance_needed). Identical runs give identical numbers.
"""

# The numbers compared for each suite, and whether a higher number is better.
HIGHER_IS_BETTER = {
    "wishes": {"exact": True, "invented": False, "stopped_by_checks": False},
    "planner": {"finished": True, "questions": False, "turns_left_out": False},
}
WORDS = {
    "exact": "sentences read exactly",
    "invented": "wishes invented",
    "stopped_by_checks": "readings stopped by the app's checks",
    "finished": "weeks finished",
    "questions": "questions on the weeks finished in both",
    "turns_left_out": "turns left out on the weeks finished in both",
}
NO_TOLERANCE = {suite: dict.fromkeys(numbers, 0) for suite, numbers in HIGHER_IS_BETTER.items()}


def per_week(runs: list[dict]) -> dict[str, dict]:
    """Each planner week's outcome: finished, and its questions and turns left out if it did."""
    return {
        r["scenario"]: {
            "finished": r["finished"],
            "questions": r.get("questions", 0) if r["finished"] else 0,
            "turns_left_out": r.get("turns_left_out", 0) if r["finished"] else 0,
        }
        for r in runs
    }


def compared(suite: str, result: dict, recorded: dict) -> dict[str, tuple[int, int]]:
    """Each number the gate compares, as (the baseline's, this run's)."""
    before, now = recorded["metrics"], result["metrics"]
    if suite == "wishes":
        return {key: (before[key], now[key]) for key in HIGHER_IS_BETTER["wishes"]}

    weeks_before, weeks_now = recorded["per_week"], per_week(result["runs"])
    both = [
        name
        for name, week in weeks_before.items()
        if week["finished"] and weeks_now.get(name, {}).get("finished")
    ]
    numbers = {"finished": (before["finished"], now["finished"])}
    for key in ("questions", "turns_left_out"):
        numbers[key] = (
            sum(weeks_before[name][key] for name in both),
            sum(weeks_now[name][key] for name in both),
        )
    return numbers


def worse_by(suite: str, key: str, before: int, now: int) -> int:
    """How much worse this run is than the baseline on one number; 0 if it isn't worse."""
    return max(before - now, 0) if HIGHER_IS_BETTER[suite][key] else max(now - before, 0)


def tolerance_needed(suite: str, result: dict, recorded: dict) -> dict[str, int]:
    """The tolerance each number would need for this run to pass."""
    return {
        key: worse_by(suite, key, before, now)
        for key, (before, now) in compared(suite, result, recorded).items()
    }


def broken_rules(suite: str, result: dict, recorded: dict) -> list[str]:
    """Each rule this run breaks, in words. Empty if the AI is at least as good as recorded."""
    broken = []
    if suite == "wishes" and (own := result["metrics"]["invented_on_developers"]) > 0:
        broken.append(f"{own} invented wish(es) on the developer's sentences; there must be none")
    for key, (before, now) in compared(suite, result, recorded).items():
        allowed = recorded["tolerance"][key]
        if worse_by(suite, key, before, now) > allowed:
            if HIGHER_IS_BETTER[suite][key]:
                broken.append(f"{now} {WORDS[key]}; at least {before - allowed} needed")
            else:
                broken.append(f"{now} {WORDS[key]}; at most {before + allowed} allowed")
    return broken
