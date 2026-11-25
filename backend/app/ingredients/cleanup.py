"""Turning a photo's OCR text into an ingredient list (DECISION_LOG.md D-037).

The fine-tuned cleanup model (ml/, Phase 6) runs in Ollama, a separate local server, so the
API itself never loads a model. Each photo's OCR text goes to Ollama's /api/chat with the same
prompt the model was trained on (cleanup_format.py), and two safeguards measured in Phase 6
(ml/results/README.md) are applied to the reply:

- fallback: if the model can't be reached, takes too long, runs out of tokens (a repetition
  loop), or replies with something that isn't the JSON list, the rule-based splitter's list is
  used instead. A scan never fails because of the model.
- readable only: entries that aren't readable anywhere in the OCR text are dropped, since the
  model occasionally invents one (visibility.py).

Ollama's reported model-load and inference times are recorded as the "llm_load" and
"llm_inference" stages, so the benchmark can tell where cleanup time goes.
"""

import logging
from dataclasses import dataclass

import httpx2 as httpx

from app.config import get_settings
from app.ingredients.cleanup_format import build_messages, parse_reply
from app.ingredients.splitter import split_ingredient_list
from app.ingredients.visibility import ingredients_visible
from app.models.choices import CleanupMethod
from app.observability.timing import CLEANUP_FALLBACKS, record_stage

logger = logging.getLogger(__name__)

NANOSECONDS = 1e9  # Ollama reports durations in nanoseconds
# Tests swap in a fake Ollama here (an httpx MockTransport); None means real network calls.
transport: httpx.BaseTransport | None = None
# A correct answer is never longer, in tokens, than its OCR text is in characters: across the
# 4,448 training and real-photo answers the most was 0.85 tokens per character (median 0.38).
# So each answer may use the text's length plus this many tokens (capped at
# cleanup_max_tokens). A repetition loop then stops after a few hundred tokens instead of 768,
# and its scan falls back to the splitter sooner (D-038).
ANSWER_TOKEN_SLACK = 32


def token_limit(ocr_text: str) -> int:
    return min(get_settings().cleanup_max_tokens, len(ocr_text) + ANSWER_TOKEN_SLACK)


@dataclass(frozen=True)
class Cleanup:
    ingredients: list[str]
    method: CleanupMethod
    # The model's own list, before unreadable entries were dropped; None if it wasn't used.
    model_ingredients: list[str] | None = None
    # Why the splitter was used instead of the model, for SPLITTER_FALLBACK.
    fallback_reason: str | None = None


def _ask_model(ocr_text: str) -> dict:
    """One /api/chat call to Ollama. Raises httpx errors on failure or timeout."""
    settings = get_settings()
    payload = {
        "model": settings.cleanup_model,
        "messages": build_messages(ocr_text),
        "stream": False,
        "keep_alive": settings.cleanup_keep_alive,
        "options": {
            "temperature": 0,
            "num_predict": token_limit(ocr_text),
            "repeat_penalty": settings.cleanup_repeat_penalty,
        },
    }
    with httpx.Client(timeout=settings.cleanup_timeout_seconds, transport=transport) as client:
        response = client.post(f"{settings.ollama_url}/api/chat", json=payload)
    response.raise_for_status()
    return response.json()


def _fallback(ocr_text: str, reason: str) -> Cleanup:
    CLEANUP_FALLBACKS.labels(reason=reason).inc()
    logger.warning("Cleanup model not used (%s); falling back to the rule-based splitter", reason)
    return Cleanup(
        ingredients=split_ingredient_list(ocr_text),
        method=CleanupMethod.SPLITTER_FALLBACK,
        fallback_reason=reason,
    )


def clean_ocr_text(ocr_text: str) -> Cleanup:
    """The ingredient list in a photo's OCR text, by the model or, failing that, the splitter."""
    if get_settings().ocr_cleanup == "splitter":
        return Cleanup(split_ingredient_list(ocr_text), CleanupMethod.SPLITTER)

    try:
        reply = _ask_model(ocr_text)
    except httpx.TimeoutException:
        return _fallback(ocr_text, "timeout")
    except httpx.HTTPError as error:
        logger.warning("Ollama request failed: %s", error)
        return _fallback(ocr_text, "unavailable")

    record_stage("llm_load", reply.get("load_duration", 0) / NANOSECONDS)
    record_stage(
        "llm_inference",
        (reply.get("prompt_eval_duration", 0) + reply.get("eval_duration", 0)) / NANOSECONDS,
    )

    entries = parse_reply(reply.get("message", {}).get("content", ""))
    if entries is None:
        # "length" means it hit the token limit, almost always a repetition loop.
        reason = "too_long" if reply.get("done_reason") == "length" else "invalid_reply"
        return _fallback(ocr_text, reason)

    readable = [entry for entry in entries if ingredients_visible(ocr_text, [entry])]
    return Cleanup(readable, CleanupMethod.MODEL, model_ingredients=entries)
