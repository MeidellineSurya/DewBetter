"""Print how a plan was made, step by step: the planner's trace (DECISION_LOG.md D-054).

Run from backend/:
    .venv/bin/python scripts/show_plan_trace.py            the newest plan in the database
    .venv/bin/python scripts/show_plan_trace.py <plan id>  one plan

Each step is one of: a note from the code (reading the calendar, which planner ran), a model
reply with its timing and token counts, a tool call with the model's one-line reason, its
arguments and its result, a reminder sent when the model replied without calling a tool, or
the person's own answer and approval. The same steps are at GET /plans/{id}/trace and on the
app's "How this was planned" screen.
"""

import json
import sys
import uuid
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.models import Plan, PlanStep  # noqa: E402

WIDTH = 100


def short(value: object, limit: int = WIDTH) -> str:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= limit else text[: limit - 1] + "…"


def show(step: PlanStep) -> None:
    number = f"{step.position:>3}."
    if step.kind == "tool":
        arguments = dict(step.arguments or {})
        why = arguments.pop("why", None)
        result = dict(step.result or {})
        hint = (result.pop("next", None) or [None])[0]
        print(f"{number} {step.tool}({short(arguments, 70)})")
        if why:
            print(f"     why:    {short(why)}")
        print(f"     result: {short(result)}")
        if hint:
            print(f"     next:   {short(hint)}")
    elif step.kind == "model":
        tokens = f"{step.prompt_tokens} → {step.output_tokens} tokens" if step.prompt_tokens else ""
        print(f"{number} model reply ({step.duration_ms} ms {tokens})")
        if step.text:
            print(f"     says:   {short(step.text)}")
    else:
        print(f"{number} {step.kind}: {step.text}")


def main() -> None:
    with SessionLocal() as db:
        if len(sys.argv) > 1:
            plan = db.get(Plan, uuid.UUID(sys.argv[1]))
        else:
            plan = db.scalars(select(Plan).order_by(Plan.created_at.desc())).first()
        if plan is None:
            sys.exit("No such plan")
        print(
            f"Plan {plan.id}: {plan.first_day} for 7 days, {plan.status}, planned by "
            f"{plan.planned_by or '-'}{f' ({plan.model})' if plan.model else ''}"
        )
        if plan.note:
            print(f"Note: {plan.note}")
        print()
        steps = db.scalars(
            select(PlanStep).where(PlanStep.plan_id == plan.id).order_by(PlanStep.position)
        )
        for step in steps:
            show(step)


if __name__ == "__main__":
    main()
