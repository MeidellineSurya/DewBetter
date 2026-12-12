"""Measure the planning models against the rules planner on the same weeks (DECISION_LOG.md D-055).

Run from backend/, with Ollama running and the models pulled:
    .venv/bin/python scripts/evaluate_planner.py [--models qwen2.5:7b qwen2.5:3b llama3.2:3b]
    .venv/bin/python scripts/evaluate_planner.py --temperature 0.7 --runs 5

Each scenario is one week built to test one thing (a clash, a busy evening, history, a week
that can't fit). Every planner gets the same weeks. By default the model runs at temperature
0, as the app does, so a run is repeatable: running it again gives the same plans. With
--temperature above 0 and --runs N, each run samples with its own seed (1 to N), which shows
how much a result depends on the one path temperature 0 takes. The rules planner has no
randomness, so it runs once. For each run it records:

    finished     the planner called finish and every problem left is covered by a question
    questions    how many questions the person must answer (fewer is better, if finished)
    turns left   turns the plan leaves out, which its questions ask the person to give up
                 (the rules planner's count is what can't be avoided)
    replies      model replies used; tool calls, refused calls and reminders
    seconds      wall time on this machine

No database, Google or API is involved: the planners run on in-memory problems, so this
measures the planning alone. Results go to ../docs/benchmarks/planner-<date>.json, with the full
trace of every model run on the design board's week, for reading the steps afterwards.
"""

import argparse
import json
import platform
import sys
from dataclasses import asdict, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx2 as httpx  # noqa: E402

from app.agent import loop, rules_planner  # noqa: E402
from app.agent.constraints import check  # noqa: E402
from app.agent.loop import AgentFailed, Step  # noqa: E402
from app.agent.problem import Problem  # noqa: E402
from app.agent.suggestions import missing_turns  # noqa: E402
from tests.agent.factories import MONDAY, ZONE, busy, clash, problem, rule  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "docs" / "benchmarks"


def numbered(week: Problem) -> Problem:
    """Give the week's products the keys r1, r2... in order, as the database load does."""
    rules = tuple(replace(r, key=f"r{n}") for n, r in enumerate(week.rules, start=1))
    return replace(week, rules=rules)


def scenarios() -> dict[str, Problem]:
    return {name: numbered(week) for name, week in _weeks().items()}


def _weeks() -> dict[str, Problem]:
    cream = rule("r1", "Barrier cream", position=1)
    serum = rule("r2", "Night serum", kind="every_n_days", every=2)
    toner = rule("r3", "AHA toner", kind="times_per_week", times=3)
    vitamin_c = rule("r1", "Vitamin C", when="am", routine="Morning")
    sunscreen = rule("r2", "Sunscreen", when="am", routine="Morning", position=1)
    retinol = rule("r3", "Retinol", kind="every_n_days", every=3, routine="Evening")
    moisturiser = rule("r4", "Moisturiser", when="both", routine="Evening", position=1)
    either_c = rule("r1", "Vitamin C", when="either")
    retinol_2 = rule("r2", "Retinol", kind="every_n_days", every=2)
    exfoliant = rule("r1", "Exfoliant", kind="weekdays", weekdays=(0, 3))
    yesterday = MONDAY - timedelta(days=1)
    retinol_yesterday = rule("r1", "Retinol", kind="every_n_days", every=2, last_used=yesterday)
    daily_acid = rule("r1", "Glycolic toner")
    daily_retinol = rule("r2", "Retinol cream")
    noon_monday = datetime.combine(MONDAY, time(12, 0), ZONE)
    mask = rule("r5", "Clay mask", kind="times_per_week", times=1, position=2)
    bha = rule("r6", "BHA", kind="times_per_week", times=2, position=3)
    return {
        "board: clash and a full evening": problem(
            cream,
            serum,
            toner,
            clashes=(clash(serum, toner),),
            busy_times=(busy("Thu", "19:00", "23:45"),),
        ),
        "two routines, no calendar": problem(vitamin_c, sunscreen, retinol, moisturiser),
        "either goes clear of a session clash": problem(
            either_c, retinol_2, clashes=(clash(either_c, retinol_2, same_day=False),)
        ),
        "a clash costs a turn": problem(
            exfoliant, retinol_2, clashes=(clash(exfoliant, retinol_2),)
        ),
        "used yesterday": problem(retinol_yesterday, cream),
        "planned at noon": problem(vitamin_c, cream, now=noon_monday),
        "busy, but free nearby": problem(
            cream,
            serum,
            busy_times=(busy("Tue", "21:00", "22:30"), busy("Fri", "20:00", "22:15")),
        ),
        "six products, two clashes, busy": problem(
            vitamin_c,
            sunscreen,
            retinol,
            moisturiser,
            mask,
            bha,
            clashes=(clash(retinol, bha), clash(mask, bha)),
            busy_times=(busy("Wed", "18:00", "23:59"), busy("Sat", "06:00", "10:00")),
        ),
        "two daily products that can't share a day": problem(
            daily_acid, daily_retinol, clashes=(clash(daily_acid, daily_retinol),)
        ),
    }


def run_once(planner: str, week: Problem) -> tuple[dict, list[Step]]:
    steps: list[Step] = []
    started = perf_counter()
    outcome = {"finished": False, "error": None}
    try:
        if planner == "rules":
            tools = rules_planner.plan(week, steps.append)
        else:
            tools = loop.run(week, steps.append, planner)
        left = [
            i for i in check(week, tools.draft) if not any(q.covers(i) for q in tools.questions)
        ]
        outcome |= {
            "finished": tools.finished and not left,
            "questions": len(tools.questions),
            "sessions": len(tools.draft.occupied()),
            # Turns the plan leaves out, which its questions ask the person to give up.
            "turns_left_out": sum(
                missing_turns(week, rule, tools.draft.slots_of(rule.key), set()) or 0
                for rule in week.rules
            ),
        }
    except (AgentFailed, httpx.HTTPError) as error:
        outcome["error"] = str(error) or type(error).__name__
    tool_steps = [s for s in steps if s.kind == "tool"]
    outcome |= {
        "seconds": round(perf_counter() - started, 1),
        "replies": sum(1 for s in steps if s.kind == "model"),
        "tool_calls": len(tool_steps),
        "refused": sum(1 for s in tool_steps if not (s.result or {}).get("ok")),
        "reminders": sum(1 for s in steps if s.kind == "nudge"),
    }
    return outcome, steps


def summary(runs: list[dict]) -> dict:
    finished = [r for r in runs if r["finished"]]
    return {
        "finished": f"{len(finished)}/{len(runs)}",
        "weeks_finished_in_every_run": _finished_every_time(runs),
        "questions_when_finished": sum(r["questions"] for r in finished),
        "turns_left_out_when_finished": sum(r["turns_left_out"] for r in finished),
        "replies": sum(r["replies"] for r in runs),
        "refused": sum(r["refused"] for r in runs),
        "reminders": sum(r["reminders"] for r in runs),
        "seconds": round(sum(r["seconds"] for r in runs), 1),
    }


def _finished_every_time(runs: list[dict]) -> str:
    """How many weeks were finished in every run they had: "8/9"."""
    names = dict.fromkeys(r["scenario"] for r in runs)
    every = [n for n in names if all(r["finished"] for r in runs if r["scenario"] == n)]
    return f"{len(every)}/{len(names)}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="*", default=["qwen2.5:7b", "qwen2.5:3b", "llama3.2:3b"])
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()

    weeks = scenarios()
    loop.TEMPERATURE = args.temperature
    report = {
        "date": date.today().isoformat(),
        "machine": platform.platform(),
        "temperature": args.temperature,
        "runs_per_model": args.runs,
        "planners": {},
    }
    for planner in ["rules", *args.models]:
        runs, board_trace = [], None
        seeds = [1] if planner == "rules" else range(1, args.runs + 1)
        for seed in seeds:
            loop.SEED = seed
            for name, week in weeks.items():
                outcome, steps = run_once(planner, week)
                runs.append({"scenario": name, "seed": seed, **outcome})
                print(f"{planner:12} seed {seed} {name:45} {json.dumps(outcome)}", flush=True)
                if name.startswith("board") and planner != "rules" and board_trace is None:
                    board_trace = [asdict(step) for step in steps]
        report["planners"][planner] = {
            "summary": summary(runs),
            "per_seed": {seed: summary([r for r in runs if r["seed"] == seed]) for seed in seeds},
            "runs": runs,
            "board_trace": board_trace,
        }

    print()
    print(
        "| planner | weeks finished, all runs | finished in every run | questions "
        "| turns left out | replies | refused | seconds |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for planner, result in report["planners"].items():
        s = result["summary"]
        print(
            f"| {planner} | {s['finished']} | {s['weeks_finished_in_every_run']} "
            f"| {s['questions_when_finished']} | {s['turns_left_out_when_finished']} "
            f"| {s['replies']} | {s['refused']} | {s['seconds']} |"
        )
    sampled = f"-t{args.temperature:g}-x{args.runs}" if args.temperature or args.runs > 1 else ""
    path = OUT / f"planner-{date.today().isoformat()}{sampled}.json"
    path.write_text(json.dumps(report, indent=1, default=str) + "\n")
    print(f"\nWrote {path}")


if __name__ == "__main__":
    main()
