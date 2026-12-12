"""The agent loop: a hand-rolled ReAct loop over Ollama's chat API (D-009, D-054).

    1. Send the conversation so far, and the list of tools, to the model.
    2. The model replies with a short thought and one or more tool calls.
    3. Run each call (tools.py checks it) and add its result to the conversation.
    4. Repeat until the model calls finish, or the budget runs out.

Every model reply and every tool call goes to `record`, which saves it as a step of the plan's
trace, so the planning can be inspected afterwards, step by step.

The model runs locally in Ollama, like the scan's cleanup model. No paid API is called.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

import httpx2 as httpx

from app.agent.problem import Problem
from app.agent.prompt import NUDGE, SYSTEM, opening
from app.agent.tools import SPECS, PlannerTools
from app.config import get_settings

# Tests swap in a fake Ollama here (an httpx MockTransport); None means real network calls.
transport: httpx.BaseTransport | None = None

MAX_NUDGES = 3  # replies in a row with no tool call before giving up
MAX_REFUSALS_IN_A_ROW = 6  # refused tool calls in a row before giving up
# Temperature 0: the same week gives the same plan, which makes it testable. The planner
# evaluation raises it, with several seeds, to see how much a result depends on that one path.
TEMPERATURE = 0.0
SEED = 1
TOOLS = [{"type": "function", "function": spec} for spec in SPECS]


@dataclass
class Step:
    """One entry of the trace."""

    kind: str  # "model": a reply; "tool": a call and its result; "nudge": a reminder sent
    text: str | None = None  # what the model wrote, or the reminder
    tool: str | None = None
    arguments: dict | None = None
    result: dict | None = None
    duration_ms: int | None = None
    prompt_tokens: int | None = None
    output_tokens: int | None = None


class AgentFailed(Exception):
    """The model didn't produce a finished plan. The message says why, for the trace."""


def run(problem: Problem, record: Callable[[Step], None], model: str) -> PlannerTools:
    """Plan the week with the model. Returns the tools, holding the finished draft and its
    questions. Raises AgentFailed, or httpx errors if Ollama can't be reached."""
    settings = get_settings()
    tools = PlannerTools(problem)
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": opening(problem)},
    ]
    nudges = refusals = 0
    for _ in range(settings.planner_max_model_calls):
        started = perf_counter()
        reply = _chat(messages, model)
        message = reply.get("message", {})
        thought = (message.get("content") or "").strip()
        calls = _tool_calls(message)
        record(
            Step(
                kind="model",
                text=thought or None,
                duration_ms=round((perf_counter() - started) * 1000),
                prompt_tokens=reply.get("prompt_eval_count"),
                output_tokens=reply.get("eval_count"),
            )
        )
        messages.append(
            {"role": "assistant", "content": thought, "tool_calls": message.get("tool_calls", [])}
        )

        if not calls:
            nudges += 1
            if nudges > MAX_NUDGES:
                raise AgentFailed(f"The model replied {nudges} times in a row without a tool call")
            record(Step(kind="nudge", text=NUDGE))
            messages.append({"role": "user", "content": NUDGE})
            continue
        nudges = 0

        for name, arguments in calls:
            started = perf_counter()
            result = tools.call(name, arguments)
            record(
                Step(
                    kind="tool",
                    tool=name,
                    arguments=arguments,
                    result=result,
                    duration_ms=round((perf_counter() - started) * 1000),
                )
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_name": name,
                    "content": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                }
            )
            refusals = 0 if result.get("ok") else refusals + 1
            if tools.finished:
                return tools
        if refusals >= MAX_REFUSALS_IN_A_ROW:
            raise AgentFailed(f"{refusals} tool calls in a row were refused")
    raise AgentFailed(f"No finished plan after {settings.planner_max_model_calls} model replies")


def _chat(messages: list[dict], model: str) -> dict:
    """One /api/chat call to Ollama, with the tools. Raises httpx errors on failure."""
    settings = get_settings()
    payload = {
        "model": model,
        "messages": messages,
        "tools": TOOLS,
        "stream": False,
        "keep_alive": settings.planner_keep_alive,
        "options": {
            "temperature": TEMPERATURE,
            "seed": SEED,
            "num_ctx": settings.planner_context_tokens,
            "num_predict": settings.planner_max_reply_tokens,
        },
    }
    with httpx.Client(timeout=settings.planner_timeout_seconds, transport=transport) as client:
        response = client.post(f"{settings.ollama_url}/api/chat", json=payload)
    response.raise_for_status()
    return response.json()


def _tool_calls(message: dict) -> list[tuple[str, dict]]:
    """The calls in a reply: Ollama's tool_calls, or, failing that, a call the model wrote out
    as JSON in its text (small models sometimes do)."""
    calls = []
    for call in message.get("tool_calls") or []:
        function = call.get("function", {})
        arguments = function.get("arguments") or {}
        if isinstance(arguments, str):  # some models send the arguments as a JSON string
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}
        calls.append((function.get("name", ""), arguments if isinstance(arguments, dict) else {}))
    if calls:
        return calls
    return _calls_in_text(message.get("content") or "")


_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def _calls_in_text(text: str) -> list[tuple[str, dict]]:
    """A single {"name": ..., "arguments": ...} written in the reply's text, if there is one."""
    match = _JSON_OBJECT.search(text)
    if match is None:
        return []
    written = None
    for candidate in (match.group(), match.group() + "}"):  # small models drop the last brace
        try:
            written = json.loads(candidate)
            break
        except json.JSONDecodeError:
            continue
    if not isinstance(written, dict) or not isinstance(written.get("name"), str):
        return []
    arguments = written.get("arguments", written.get("parameters", {}))
    return [(written["name"], arguments if isinstance(arguments, dict) else {})]
