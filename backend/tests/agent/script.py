"""A scripted stand-in for Ollama's chat API: each request gets the next reply in the script.

    chat = ScriptedOllama([call("get_routines"), text("I'll think about it"), ...])

The real model's choices can't be unit-tested (D-054); this tests what the loop does with them.
"""

import json

import httpx2 as httpx

from tests.agent.factories import busy, clash, problem, rule

CREAM = rule("r1", "Barrier cream", position=1)
SERUM = rule("r2", "Night serum", kind="every_n_days", every=2)
TONER = rule("r3", "AHA toner", kind="times_per_week", times=3)
# The design board's week: a full Thursday evening.
BOARD = problem(
    CREAM, SERUM, TONER, clashes=(clash(SERUM, TONER),), busy_times=(busy("Thu", "19:00", "23:45"),)
)
EVENINGS = [f"2026-12-{day:02d} pm" for day in range(7, 14)]


def call(name: str, **arguments) -> dict:
    """A reply with one tool call, the way Ollama returns it."""
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": name, "arguments": arguments}}],
    }


def text(content: str) -> dict:
    return {"role": "assistant", "content": content}


# A good run on the board's week: what a model following the hints does.
BOARD_RUN = [
    call("get_routines", why="See what to plan"),
    call("get_busy_times"),
    call("suggest_days", rule="r1"),
    call("schedule", rule="r1", slots=EVENINGS),
    call("suggest_days", rule="r3"),
    call("schedule", rule="r3", slots=["2026-12-08 pm", "2026-12-10 pm", "2026-12-12 pm"]),
    call("suggest_days", rule="r2"),
    call(
        "schedule",
        rule="r2",
        slots=["2026-12-07 pm", "2026-12-09 pm", "2026-12-11 pm", "2026-12-13 pm"],
    ),
    call("check_plan"),
    call("ask_person", slot="2026-12-10 pm", why="Thursday evening is full"),
    call("finish"),
]


class ScriptedOllama:
    def __init__(self, replies: list[dict]) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        if not self.replies:
            return httpx.Response(200, json={"message": text("I have nothing more to say.")})
        return httpx.Response(
            200,
            json={
                "message": self.replies.pop(0),
                "done": True,
                "prompt_eval_count": 1000,
                "eval_count": 20,
            },
        )
