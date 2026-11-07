import pytest
from sqlalchemy.orm import Session

from app.observability.timing import latency_window
from app.ocr.image import InvalidImageError
from app.pipeline.scan import run_photo_pipeline, run_text_pipeline
from tests.conftest import sample_value
from tests.images import blank_png, label_png, requires_tesseract
from tests.schema.helpers import make_user


@requires_tesseract
def test_photo_pipeline_times_only_the_stages_that_exist(db: Session) -> None:
    result = run_photo_pipeline(db, make_user(db), label_png())

    assert "glycerin" in result.raw_text.lower()
    assert [e.name for e in result.analysis.entries][:3] == ["Water", "Glycerin", "Niacinamide"]
    summary = latency_window.summary()
    for stage in ("preprocess", "ocr", "matching", "total"):
        assert summary[stage]["count"] == 1, stage
    # Not built yet, so never timed: an unbuilt stage must not look fast.
    assert summary["llm_cleanup"]["count"] == 0
    # "total" wraps the others, so it can't be shorter than any of them.
    for stage in ("preprocess", "ocr", "matching"):
        assert summary["total"]["p50_ms"] >= summary[stage]["p50_ms"], stage


@requires_tesseract
def test_a_photo_with_no_text_is_not_analysed(db: Session) -> None:
    result = run_photo_pipeline(db, make_user(db), blank_png())

    assert result.raw_text == ""
    assert result.analysis is None
    assert latency_window.summary()["matching"]["count"] == 0


def test_a_typed_list_times_matching_but_not_total(db: Session) -> None:
    result = run_text_pipeline(db, make_user(db), "Water, Glycerin")

    assert [e.name for e in result.analysis.entries] == ["Water", "Glycerin"]
    summary = latency_window.summary()
    assert summary["matching"]["count"] == 1
    # "total" describes photo scans end to end; typed lists would drag its percentiles down.
    assert [summary[s]["count"] for s in ("preprocess", "ocr", "total")] == [0, 0, 0]


def test_a_bad_photo_counts_as_a_preprocess_error_and_never_reaches_ocr(db: Session) -> None:
    errors_before = sample_value("dewbetter_stage_errors_total", {"stage": "preprocess"})

    with pytest.raises(InvalidImageError):
        run_photo_pipeline(db, make_user(db), b"not an image")

    assert sample_value("dewbetter_stage_errors_total", {"stage": "preprocess"}) == (
        errors_before + 1
    )
    assert latency_window.summary()["ocr"]["count"] == 0
