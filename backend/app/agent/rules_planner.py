"""Planning without the model: the same tools, called in a fixed order (D-054).

Used when the model fails (Ollama is down, or it runs out of replies), and as the baseline the
model is measured against (scripts/evaluate_planner.py). It takes the first suggestion for every
product, so it never weighs one product against another; that's the judgement the model is for.

    1. read the routines and the busy times, like the model would
    2. schedule the products with no choice of days first, then the fewest turns first,
       each with suggest_days' first option, or one turn short and a question
    3. move busy sessions to a free time nearby, or ask
    4. finish
"""

from collections.abc import Callable

from app.agent import wishes
from app.agent.constraints import busy_at, check, hhmm, nearby_free_time
from app.agent.loop import AgentFailed, Step
from app.agent.problem import Problem, Rule, Slot
from app.agent.tools import PlannerTools, order


def plan(problem: Problem, record: Callable[[Step], None]) -> PlannerTools:
    tools = PlannerTools(problem)

    def call(name: str, **arguments) -> dict:
        result = tools.call(name, arguments)
        record(Step(kind="tool", tool=name, arguments=arguments, result=result))
        return result

    call("get_routines")
    call("get_busy_times")
    for rule in sorted(problem.rules, key=order):
        suggestion = call("suggest_days", rule=rule.key)
        if suggestion["options"]:
            call("schedule", rule=rule.key, slots=suggestion["options"][0])
            continue
        fewer = suggestion.get("one_turn_short") or []
        if fewer:
            call("schedule", rule=rule.key, slots=fewer[0])
        _ask_about_missing_turn(problem, tools, rule, record)

    # Keep the person's wishes where another option allows it (D-062). A few rounds at most:
    # moving one product can make room for another.
    for _ in range(3):
        to_keep = [m for m in wishes.misses(problem, tools.draft) if m.avoidable]
        if not to_keep:
            break
        for miss in to_keep:
            call("unschedule", rule=miss.rule, slots=[str(s) for s in miss.remove])
            call("schedule", rule=miss.rule, slots=[str(s) for s in miss.add])

    for slot in sorted(tools.draft.occupied()):
        start = problem.starts_at(slot, tools.draft.time_of(problem, slot))
        if busy_at(problem, start) is None:
            continue
        nearby = nearby_free_time(problem, slot)
        if nearby is not None:
            call("set_time", slot=str(slot), time=hhmm(nearby))
        else:
            call("ask_person", slot=str(slot))

    call("check_plan")
    result = call("finish")
    if not result["ok"]:
        raise AgentFailed(f"The rules planner couldn't finish: {result['error']}")
    return tools


def _ask_about_missing_turn(
    problem: Problem, tools: PlannerTools, rule: Rule, record: Callable[[Step], None]
) -> None:
    """Ask about the first of the product's slots where a clash or a busy time stops it. The
    refused tries aren't worth a trace step each, so only the question asked is recorded."""
    if not any(issue.rule == rule.key for issue in check(problem, tools.draft)):
        return
    for day in problem.days:
        for part in rule.parts():
            slot = Slot(day, part)
            if slot in tools.draft.slots_of(rule.key):
                continue
            arguments = {"slot": str(slot), "rule": rule.key}
            result = tools.call("ask_person", arguments)
            if result["ok"]:
                record(Step(kind="tool", tool="ask_person", arguments=arguments, result=result))
                return
