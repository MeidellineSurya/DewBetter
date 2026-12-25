"""Running a model on the test sets: the planner on the 9 weeks, the wish reader on the 28
sentences. Shared by the evaluation scripts and the AI quality gate (D-055, D-062, D-066).

Each run prints one line as it goes, so a long run shows progress.
"""

from time import perf_counter

import httpx2 as httpx

from app.agent import loop, rules_planner, wishes
from app.agent.constraints import check
from app.agent.loop import AgentFailed, Step
from app.agent.problem import Problem
from app.agent.suggestions import missing_turns
from evals.sentences import CASES, DEVELOPER, WEEK, as_items
from evals.weeks import scenarios

# --- the planner ---------------------------------------------------------------------------------


def run_once(planner: str, week: Problem) -> tuple[dict, list[Step]]:
    """Plan one week with the rules planner ("rules") or a model, and score the plan."""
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


def planner_suite(model: str) -> dict:
    """The model on the 9 weeks, once, as the app runs it (temperature 0). The numbers the
    gate compares, the rules planner's for reference, and every week's outcome."""
    weeks = scenarios()
    runs = {}
    for planner in ("rules", model):
        runs[planner] = []
        for name, week in weeks.items():
            outcome, _ = run_once(planner, week)
            runs[planner].append({"scenario": name, **outcome})
            print(f"{planner:12} {name:45} finished={outcome['finished']}", flush=True)
    finished = [r for r in runs[model] if r["finished"]]
    return {
        "metrics": {
            "weeks": len(weeks),
            "finished": len(finished),
            "questions": sum(r["questions"] for r in finished),
            "turns_left_out": sum(r["turns_left_out"] for r in finished),
        },
        "reported": {  # not compared: time and counts of replies vary from machine to machine
            "replies": sum(r["replies"] for r in runs[model]),
            "refused": sum(r["refused"] for r in runs[model]),
            "seconds": round(sum(r["seconds"] for r in runs[model]), 1),
            "rules_planner": summary(runs["rules"]),
        },
        "runs": runs[model],
    }


# --- the wish reader -----------------------------------------------------------------------------


def read_wishes(model: str, cases: list[tuple[str, dict]]) -> dict:
    """Read each sentence with the model and the app's checks, and score it against its
    expected reading."""
    runs, started = [], perf_counter()
    for sentence, wanted in cases:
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
            "wishes_expected": sum(len(w["items"]) for _, w in cases),
            "missed": sum(r["missed"] for r in runs),
            "invented": sum(r["invented"] for r in runs),
            "stopped": sum(len(r["stopped"]) for r in runs),
            "seconds": round(perf_counter() - started, 1),
        },
        "runs": runs,
    }


def wishes_suite(model: str) -> dict:
    """The model on the 28 sentences: the developer's 18 and the first 10 from other people. The
    numbers the gate compares, and every sentence's outcome."""
    result = read_wishes(model, CASES)
    runs = result["runs"]
    developers = {sentence for sentence, _ in DEVELOPER}
    invented_on_developers = sum(r["invented"] for r in runs if r["sentence"] in developers)
    return {
        "metrics": {
            "sentences": len(runs),
            "exact": sum(r["exact"] for r in runs),
            "missed": sum(r["missed"] for r in runs),
            "invented": sum(r["invented"] for r in runs),
            "invented_on_developers": invented_on_developers,
            "stopped_by_checks": result["summary"]["stopped"],
        },
        "reported": {"seconds": result["summary"]["seconds"]},
        "runs": runs,
    }
