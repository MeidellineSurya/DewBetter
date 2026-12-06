"""The exported model's chat format must equal the one used in training (export_model.py)."""

import httpx2 as httpx
import pytest

from export_model import CHAT_TEMPLATE, modelfile

from app.config import get_settings
from app.ingredients.cleanup_format import build_messages

OCR = "Day cream INGREDIENTS: AQUA, GLYCERlN, NIACINAMIDE. Made in France"


def render_like_ollama(messages: list[dict]) -> str:
    """What CHAT_TEMPLATE produces: one ChatML block per message, then the assistant opening."""
    blocks = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages)
    return blocks + "<|im_start|>assistant\n"


def _training_prompt(messages: list[dict]) -> str:
    # Without the ML environment (ml/requirements.txt), as in CI, there's nothing to compare.
    transformers = pytest.importorskip("transformers")
    try:
        tokenizer = transformers.AutoTokenizer.from_pretrained(
            "Qwen/Qwen2.5-0.5B-Instruct", local_files_only=True
        )
    except OSError:
        pytest.skip("Qwen tokenizer not downloaded yet")
    return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)


def test_the_template_has_the_chatml_pieces() -> None:
    assert "{{- range .Messages }}<|im_start|>{{ .Role }}\n" in CHAT_TEMPLATE
    assert CHAT_TEMPLATE.endswith("<|im_start|>assistant\n")
    assert 'PARAMETER stop "<|im_end|>"' in modelfile("x.gguf")


def test_the_ollama_format_equals_the_training_format() -> None:
    messages = build_messages(OCR)

    assert render_like_ollama(messages) == _training_prompt(messages)


def _ollama_model() -> str | None:
    settings = get_settings()
    try:
        tags = httpx.get(f"{settings.ollama_url}/api/tags", timeout=2).json()
    except httpx.HTTPError:
        return None
    names = [model["name"] for model in tags.get("models", [])]
    return settings.cleanup_model if settings.cleanup_model in names else None


def test_ollama_answers_the_chat_exactly_as_the_raw_training_prompt() -> None:
    model = _ollama_model()
    if model is None:
        pytest.skip("Ollama isn't running with the cleanup model")
    messages = build_messages(OCR)
    url = get_settings().ollama_url
    options = {"temperature": 0, "num_predict": 128}

    chat = httpx.post(
        f"{url}/api/chat",
        json={"model": model, "messages": messages, "stream": False, "options": options},
        timeout=60,
    ).json()["message"]["content"]
    raw = httpx.post(
        f"{url}/api/generate",
        json={
            "model": model,
            "prompt": _training_prompt(messages),
            "raw": True,
            "stream": False,
            "options": options,
        },
        timeout=60,
    ).json()["response"]

    assert chat == raw
    assert '"ingredients"' in chat
