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
measures the planning alone. The weeks are in evals/weeks.py, the scoring in evals/suites.py.
Results go to ../docs/benchmarks/planner-<date>.json, with the full trace of every model run on
the design board's week, for reading the steps afterwards.
"""

import argparse
import json
import platform
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent import loop  # noqa: E402
from evals.suites import run_once, summary  # noqa: E402
from evals.weeks import scenarios  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "docs" / "benchmarks"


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
