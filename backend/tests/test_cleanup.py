"""The cleanup step: calling the model through Ollama, its safeguards and its fallback."""

import httpx2 as httpx
import pytest

from app.config import get_settings
from app.ingredients.cleanup import ANSWER_TOKEN_SLACK, clean_ocr_text, token_limit
from app.ingredients.cleanup_format import build_messages
from app.models.choices import CleanupMethod
from app.observability.timing import latency_window
from tests.conftest import sample_value
from tests.ollama import FakeOllama

OCR = "Day cream INGREDIENTS: AQUA, GLYCERlN, NIACINAMIDE. Made in France"


def test_splitter_mode_never_calls_the_model(fake_ollama: FakeOllama, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "splitter")

    result = clean_ocr_text(OCR)

    assert result.method == CleanupMethod.SPLITTER
    assert result.ingredients == ["AQUA", "GLYCERlN", "NIACINAMIDE. Made in France"]
    assert fake_ollama.requests == []


def test_the_request_matches_the_training_prompt(fake_ollama: FakeOllama) -> None:
    clean_ocr_text(OCR)

    [request] = fake_ollama.requests
    settings = get_settings()
    assert request["model"] == settings.cleanup_model
    assert request["messages"] == build_messages(OCR)
    assert request["stream"] is False
    assert request["keep_alive"] == settings.cleanup_keep_alive
    assert request["options"] == {
        "temperature": 0,
        "num_predict": len(OCR) + ANSWER_TOKEN_SLACK,
        "repeat_penalty": 1.0,
    }


def test_a_valid_reply_is_used_and_timed(fake_ollama: FakeOllama) -> None:
    result = clean_ocr_text(OCR)

    assert result.method == CleanupMethod.MODEL
    assert result.ingredients == ["AQUA", "GLYCERIN", "NIACINAMIDE"]
    summary = latency_window.summary()
    assert summary["llm_load"]["p50_ms"] == pytest.approx(2)
    assert summary["llm_inference"]["p50_ms"] == pytest.approx(100)


def test_entries_not_readable_in_the_ocr_text_are_dropped(fake_ollama: FakeOllama) -> None:
    fake_ollama.reply = '{"ingredients": ["AQUA", "GLYCERIN", "TOCOPHEROL"]}'

    result = clean_ocr_text(OCR)

    assert result.ingredients == ["AQUA", "GLYCERIN"]
    assert result.model_ingredients == ["AQUA", "GLYCERIN", "TOCOPHEROL"]


def test_an_empty_list_from_the_model_is_kept(fake_ollama: FakeOllama) -> None:
    # The model was trained to answer [] when the photo has no ingredient list.
    fake_ollama.reply = '{"ingredients": []}'

    result = clean_ocr_text("Gentle cleanser 200 ml. Made in France")

    assert result.method == CleanupMethod.MODEL
    assert result.ingredients == []


FAILURES = {
    "not JSON": ({"reply": "AQUA, GLYCERIN"}, "invalid_reply"),
    "a repetition loop cut off": (
        {"reply": '{"ingredients": ["CI 77291", "CI 77291", "CI 77', "done_reason": "length"},
        "too_long",
    ),
    "Ollama not running": ({"error": httpx.ConnectError("refused")}, "unavailable"),
    "Ollama too slow": ({"error": httpx.ReadTimeout("timed out")}, "timeout"),
    "model missing in Ollama": ({"status": 404}, "unavailable"),
}


@pytest.mark.parametrize("setup, reason", FAILURES.values(), ids=FAILURES.keys())
def test_failures_fall_back_to_the_splitter(
    fake_ollama: FakeOllama, setup: dict, reason: str
) -> None:
    for name, value in setup.items():
        setattr(fake_ollama, name, value)
    before = sample_value("dewbetter_cleanup_fallbacks_total", {"reason": reason})

    result = clean_ocr_text(OCR)

    assert result.method == CleanupMethod.SPLITTER_FALLBACK
    assert result.fallback_reason == reason
    assert result.ingredients == ["AQUA", "GLYCERlN", "NIACINAMIDE. Made in France"]
    assert sample_value("dewbetter_cleanup_fallbacks_total", {"reason": reason}) == before + 1


def test_the_answer_length_follows_the_ocr_text(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "cleanup_max_tokens", 768)

    assert token_limit("x" * 100) == 100 + ANSWER_TOKEN_SLACK
    assert token_limit("x" * 5000) == 768
