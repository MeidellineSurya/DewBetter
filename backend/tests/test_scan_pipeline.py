import pytest

from app.observability.timing import latency_window
from app.ocr.image import InvalidImageError
from app.pipeline.scan import run_photo_pipeline
from tests.conftest import sample_value
from tests.images import label_png, requires_tesseract


@requires_tesseract
def test_photo_pipeline_times_only_the_stages_that_exist() -> None:
    result = run_photo_pipeline(label_png())

    assert "glycerin" in result.raw_text.lower()
    summary = latency_window.summary()
    for stage in ("preprocess", "ocr", "total"):
        assert summary[stage]["count"] == 1, stage
    # Not built yet, so never timed: an unbuilt stage must not look fast.
    for stage in ("llm_cleanup", "matching"):
        assert summary[stage]["count"] == 0, stage
    # "total" wraps the others, so it can't be shorter than either.
    assert summary["total"]["p50_ms"] >= summary["ocr"]["p50_ms"]
    assert summary["total"]["p50_ms"] >= summary["preprocess"]["p50_ms"]


def test_a_bad_photo_counts_as_a_preprocess_error_and_never_reaches_ocr() -> None:
    errors_before = sample_value("dewbetter_stage_errors_total", {"stage": "preprocess"})

    with pytest.raises(InvalidImageError):
        run_photo_pipeline(b"not an image")

    assert sample_value("dewbetter_stage_errors_total", {"stage": "preprocess"}) == (
        errors_before + 1
    )
    assert latency_window.summary()["ocr"]["count"] == 0
