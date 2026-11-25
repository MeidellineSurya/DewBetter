"""A fake Ollama server for tests: answers /api/chat like Ollama does, and records requests."""

import json

import httpx2 as httpx


class FakeOllama:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        # What the model "says". Change it in a test to simulate other replies.
        self.reply = '{"ingredients": ["AQUA", "GLYCERIN", "NIACINAMIDE"]}'
        self.done_reason = "stop"
        # Set to an exception (e.g. httpx.ConnectError) to simulate Ollama failing.
        self.error: Exception | None = None
        self.status = 200

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        if self.error is not None:
            raise self.error
        return httpx.Response(
            self.status,
            json={
                "message": {"role": "assistant", "content": self.reply},
                "done": True,
                "done_reason": self.done_reason,
                # Nanoseconds, as Ollama reports them: 2 ms load, 30 + 70 ms inference.
                "load_duration": 2_000_000,
                "prompt_eval_duration": 30_000_000,
                "eval_duration": 70_000_000,
            },
        )
