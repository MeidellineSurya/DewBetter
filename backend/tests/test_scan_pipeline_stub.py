from app.observability.timing import STAGES, latency_window
from app.pipeline.scan import run_scan_pipeline


def test_stub_pipeline_times_every_stage_once() -> None:
    result = run_scan_pipeline(b"not a real image")

    summary = latency_window.summary()
    for stage in STAGES:
        assert summary[stage]["count"] == 1, stage
    # "total" wraps the other three, so it can't be shorter than any of them.
    for stage in ("ocr", "llm_cleanup", "matching"):
        assert summary["total"]["p50_ms"] >= summary[stage]["p50_ms"]

    # Stage bodies are stubs until Phases 4, 5 and 7.
    assert result.raw_text == ""
    assert result.ingredients == []
    assert result.flags == []
