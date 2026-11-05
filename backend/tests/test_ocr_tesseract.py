import pytest

from app.config import get_settings
from app.ocr.image import prepare_image
from app.ocr.tesseract import (
    OcrFailedError,
    OcrTimeoutError,
    OcrUnavailableError,
    extract_text,
)
from tests.images import (
    EXPECTED_WORDS,
    label_png,
    requires_tesseract,
    sideways_phone_jpeg,
    transparent_label_png,
)

READABLE_INPUTS = {
    "upright label": label_png,
    "sideways phone photo with an EXIF orientation tag": sideways_phone_jpeg,
    "black text on a transparent background": transparent_label_png,
}


@requires_tesseract
@pytest.mark.parametrize("make_image", READABLE_INPUTS.values(), ids=READABLE_INPUTS.keys())
def test_reads_the_ingredient_words(make_image) -> None:
    text = extract_text(prepare_image(make_image())).lower()

    for word in EXPECTED_WORDS:
        assert word in text


def test_missing_binary_is_reported_as_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "tesseract_cmd", "/nonexistent/tesseract")

    with pytest.raises(OcrUnavailableError):
        extract_text(prepare_image(label_png()))


@requires_tesseract
def test_a_run_past_the_timeout_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ocr_timeout_seconds", 0.001)

    with pytest.raises(OcrTimeoutError):
        extract_text(prepare_image(label_png()))


def test_a_nonzero_exit_is_reported_as_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    # `false` accepts any arguments and exits with status 1.
    monkeypatch.setattr(get_settings(), "tesseract_cmd", "false")

    with pytest.raises(OcrFailedError):
        extract_text(prepare_image(label_png()))
