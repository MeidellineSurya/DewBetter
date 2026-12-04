"""The tools the model calls, and the loop around the model, with Ollama scripted."""

import httpx2 as httpx
import pytest

from app.agent import loop, rules_planner
from app.agent.constraints import check
from app.agent.tools import PlannerTools
from tests.agent.factories import clash, every, problem, rule, slot
from tests.agent.script import (
    BOARD,
    BOARD_RUN,
    EVENINGS,
    SERUM,
    TONER,
    ScriptedOllama,
    call,
    text,
)

# --- the tools ---------------------------------------------------------------------------------


def test_next_steps_start_with_the_products_that_have_no_choice_of_days() -> None:
    tools = PlannerTools(BOARD)
    result = tools.call("get_busy_times", {})
    assert result["next"][0] == "Call suggest_days with rule r1 (Barrier cream)."
    assert tools.call("get_routines", {})["suggested_order"] == ["r1", "r2", "r3"]


def test_schedule_refuses_a_clash_and_says_what_to_do() -> None:
    tools = PlannerTools(BOARD)
    tools.call("schedule", {"rule": "r2", "slots": ["2026-12-07 pm", "2026-12-09 pm"]})
    result = tools.call("schedule", {"rule": "r3", "slots": ["2026-12-07 pm"]})
    assert result["ok"] is False
    assert "keep them on different days" in result["error"]
    assert "Call suggest_days with rule r3" in result["error"]
    assert tools.draft.slots_of("r3") == set()  # nothing changed


def test_small_slips_in_arguments_are_forgiven() -> None:
    tools = PlannerTools(BOARD)
    as_one_string = "['2026-12-07 pm', '2026-12-08 pm']"
    result = tools.call("schedule", {"rule": "Barrier cream", "slots": as_one_string, "x": 1})
    assert result["ok"] and result["ignored_arguments"] == ["x"]
    assert tools.draft.slots_of("r1") == {slot("Mon pm"), slot("Tue pm")}

    as_objects = [{"day": "2026-12-09", "part": "evening"}]
    assert tools.call("schedule", {"rule": "r1", "slots": as_objects})["ok"]
    assert tools.draft.slots_of("r1") == {slot("Mon pm"), slot("Tue pm"), slot("Wed pm")}


def test_schedule_adds_and_unschedule_takes_away() -> None:
    tools = PlannerTools(BOARD)
    tools.call("schedule", {"rule": "r1", "slots": EVENINGS[:3]})
    tools.call("schedule", {"rule": "r1", "slots": EVENINGS[3:]})
    assert tools.draft.slots_of("r1") == every("pm")
    result = tools.call("unschedule", {"rule": "r1", "slots": ["2026-12-13 pm"]})
    assert result["now_in"] == EVENINGS[:-1]
    assert result["next"] == [
        "Call suggest_days with rule r2 (Night serum).",
        "Call suggest_days with rule r3 (AHA toner).",
    ]


def test_a_missing_argument_or_unknown_tool_is_an_error_not_a_crash() -> None:
    tools = PlannerTools(BOARD)
    assert tools.call("schedule", {"rule": "r1"}) == {
        "ok": False,
        "error": "schedule needs slots (rule, slots).",
    }
    assert tools.call("plan_everything", {})["ok"] is False


def test_set_time_only_to_a_free_time_nearby() -> None:
    week = problem(rule("r1", "Cream"), busy_times=BOARD.busy)
    tools = PlannerTools(week)
    tools.call("schedule", {"rule": "r1", "slots": EVENINGS})
    refused = tools.call("set_time", {"slot": "2026-12-10 pm", "time": "22:30"})
    assert refused["ok"] is False
    assert "Nothing is free within 90 minutes: call ask_person" in refused["error"]
    assert tools.call("set_time", {"slot": "2026-12-08 pm", "time": "22:30"})["ok"]


def test_finish_needs_every_problem_fixed_or_asked_about() -> None:
    tools = PlannerTools(BOARD)
    for reply in BOARD_RUN[:-2]:
        [function] = [c["function"] for c in reply["tool_calls"]]
        tools.call(function["name"], function["arguments"])
    assert tools.call("finish", {})["ok"] is False
    assert tools.call("check_plan", {})["next"] == [
        "Call ask_person with slot 2026-12-10 pm, and no rule."
    ]

    assert tools.call("ask_person", {"slot": "2026-12-10 pm"})["ok"]
    assert tools.call("finish", {}) == {"ok": True, "sessions": 7, "questions": 1}


def test_asking_with_a_rule_about_a_busy_session_asks_about_the_session() -> None:
    tools = PlannerTools(BOARD)
    tools.call("schedule", {"rule": "r1", "slots": EVENINGS})
    result = tools.call("ask_person", {"slot": "2026-12-10 pm", "rule": "r1"})
    assert result["asked"] == "Thursday evening is full. Where should Wind down go?"


def test_a_product_left_out_of_a_busy_day_can_be_asked_about() -> None:
    tools = PlannerTools(BOARD)
    tools.call("schedule", {"rule": "r1", "slots": [s for s in EVENINGS if "-10 " not in s]})
    result = tools.call("ask_person", {"slot": "2026-12-10 pm", "rule": "r1"})
    assert result["asked"] == "Barrier cream doesn’t fit Thursday evening"
    assert "Skip one turn of Barrier cream this week" in result["choices"]


def test_a_question_cant_stand_for_turns_that_fit() -> None:
    """What the model did in the app: the serum on one evening only, then a question, which
    would have let the person skip three turns that fit."""
    week = problem(SERUM, TONER, clashes=(clash(SERUM, TONER),))
    tools = PlannerTools(week)
    tools.call(
        "schedule", {"rule": "r3", "slots": ["2026-12-08 pm", "2026-12-10 pm", "2026-12-13 pm"]}
    )
    tools.call("schedule", {"rule": "r2", "slots": ["2026-12-07 pm"]})
    assert tools.call("ask_person", {"slot": "2026-12-08 pm", "rule": "r2"})["ok"]

    assert tools.call("finish", {})["ok"] is False
    result = tools.call("check_plan", {})
    assert "Night serum is missing 3 turns, but more of them fit" in result["problems"]
    assert result["next"] == [
        "Call schedule with rule r2 and slots ['2026-12-09 pm', '2026-12-11 pm']."
    ]

    tools.call("schedule", {"rule": "r2", "slots": ["2026-12-09 pm", "2026-12-11 pm"]})
    assert tools.call("finish", {})["ok"] is True  # one turn short, and asked about


def test_the_same_call_again_and_again_gets_a_warning() -> None:
    tools = PlannerTools(BOARD)
    for _ in range(2):
        assert "warning" not in tools.call("get_routines", {})
    assert "warning" in tools.call("get_routines", {})


def test_the_rules_planner_makes_the_boards_week() -> None:
    steps = []
    tools = rules_planner.plan(BOARD, steps.append)
    assert tools.finished
    assert tools.draft.slots_of("r1") == every("pm")
    assert [q.title for q in tools.questions] == [
        "Thursday evening is full. Where should Wind down go?"
    ]
    assert [s.tool for s in steps][:2] == ["get_routines", "get_busy_times"]


# --- the loop ----------------------------------------------------------------------------------


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch):
    def use(replies: list[dict]) -> ScriptedOllama:
        fake = ScriptedOllama(replies)
        monkeypatch.setattr(loop, "transport", httpx.MockTransport(fake.handle))
        return fake

    return use


def test_a_run_records_every_reply_and_call_and_ends_at_finish(ollama) -> None:
    fake = ollama(BOARD_RUN)
    steps = []
    tools = loop.run(BOARD, steps.append, "test-model")

    assert tools.finished
    assert [i for i in check(BOARD, tools.draft) if not tools.questions[0].covers(i)] == []
    assert [s.kind for s in steps] == ["model", "tool"] * len(BOARD_RUN)
    first_call = steps[1]
    assert (first_call.tool, first_call.arguments["why"]) == ("get_routines", "See what to plan")
    assert steps[0].prompt_tokens == 1000

    request = fake.requests[0]
    assert request["model"] == "test-model"
    assert {t["function"]["name"] for t in request["tools"]} >= {"schedule", "finish"}
    assert request["options"]["temperature"] == 0
    # Each tool result goes back to the model in the next request.
    assert fake.requests[1]["messages"][-1]["role"] == "tool"


def test_a_reply_without_a_call_gets_a_reminder(ollama) -> None:
    ollama([text("Let me think."), *BOARD_RUN])
    steps = []
    loop.run(BOARD, steps.append, "test-model")
    assert [s.kind for s in steps[:3]] == ["model", "nudge", "model"]


def test_too_many_replies_without_a_call_in_a_row_fail(ollama) -> None:
    ollama([text("Hmm.")] * 5)
    with pytest.raises(loop.AgentFailed, match="4 times in a row without a tool call"):
        loop.run(BOARD, lambda step: None, "test-model")


def test_a_call_written_as_text_is_still_run(ollama) -> None:
    written = text('{"name": "get_routines", "parameters": {}')  # the last brace missing
    ollama([written, *BOARD_RUN[1:]])
    steps = []
    assert loop.run(BOARD, steps.append, "test-model").finished
    assert steps[1].tool == "get_routines"


def test_the_budget_of_replies_runs_out(ollama, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "planner_max_model_calls", 3)
    ollama([call("get_routines")] * 10)
    with pytest.raises(loop.AgentFailed, match="No finished plan after 3 model replies"):
        loop.run(BOARD, lambda step: None, "test-model")


def test_ollama_down_is_an_http_error_for_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(loop, "transport", httpx.MockTransport(refuse))
    with pytest.raises(httpx.ConnectError):
        loop.run(BOARD, lambda step: None, "test-model")
