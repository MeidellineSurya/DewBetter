"""The real cleanup model in the local Ollama. Skipped when Ollama or the model isn't there.

Everything else tests the cleanup step against a fake (tests/ollama.py). This checks that the
exported model, its chat template and the API's request really fit together.
"""

import httpx2 as httpx
import pytest

from app.config import get_settings
from app.ingredients.cleanup import clean_ocr_text
from app.models.choices import CleanupMethod


def _model_available() -> bool:
    settings = get_settings()
    try:
        tags = httpx.get(f"{settings.ollama_url}/api/tags", timeout=2).json()
    except httpx.HTTPError:
        return False
    return any(model["name"] == settings.cleanup_model for model in tags.get("models", []))


pytestmark = pytest.mark.skipif(
    not _model_available(),
    reason="Ollama isn't running with the cleanup model (see ml/README.md, export_model.py)",
)


def test_the_real_model_reads_a_noisy_label(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "model")

    result = clean_ocr_text(
        "Hydrating cream INGREDIENTS: AQUA, GLYCERlN, CETEARY: ALCOHOL, PARFUM. Made in France"
    )

    assert result.method == CleanupMethod.MODEL
    assert result.ingredients == ["AQUA", "GLYCERIN", "CETEARYL ALCOHOL", "PARFUM"]


def test_the_real_model_finds_no_list_where_there_is_none(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "model")

    result = clean_ocr_text("Dermatologically tested. Recyclable packaging. Made in the EU")

    assert result.method == CleanupMethod.MODEL
    assert result.ingredients == []
