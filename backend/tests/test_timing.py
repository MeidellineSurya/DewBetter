import pytest
from fastapi.testclient import TestClient

from app.observability.timing import (
    STAGES,
    LatencyWindow,
    latency_window,
    nearest_rank_percentile,
    time_stage,
)
from tests.conftest import sample_value

# --- percentile math ---------------------------------------------------------------------------


def test_nearest_rank_percentile_on_1_to_100() -> None:
    values = [float(i) for i in range(1, 101)]

    assert nearest_rank_percentile(values, 50) == 50.0
    assert nearest_rank_percentile(values, 95) == 95.0
    assert nearest_rank_percentile(values, 100) == 100.0


def test_nearest_rank_percentile_rounds_rank_up_on_small_samples() -> None:
    # 3 samples: p50 rank = ceil(1.5) = 2, p95 rank = ceil(2.85) = 3.
    values = [0.1, 0.2, 0.9]

    assert nearest_rank_percentile(values, 50) == 0.2
    assert nearest_rank_percentile(values, 95) == 0.9


def test_nearest_rank_percentile_with_one_sample_returns_that_sample() -> None:
    assert nearest_rank_percentile([0.42], 50) == 0.42
    assert nearest_rank_percentile([0.42], 95) == 0.42


def test_nearest_rank_percentile_with_no_samples_returns_none() -> None:
    assert nearest_rank_percentile([], 95) is None


@pytest.mark.parametrize("bad_q", [0, -5, 100.1])
def test_nearest_rank_percentile_rejects_out_of_range_q(bad_q: float) -> None:
    with pytest.raises(ValueError):
        nearest_rank_percentile([1.0], bad_q)


# --- rolling window ----------------------------------------------------------------------------


def test_window_keeps_only_the_most_recent_samples() -> None:
    window = LatencyWindow(size=3)
    for seconds in [1.0, 2.0, 3.0, 4.0, 5.0]:
        window.add("ocr", seconds)

    ocr = window.summary()["ocr"]

    # Only 3.0, 4.0, 5.0 remain. p50 rank = ceil(1.5) = 2, so 4.0 s.
    assert ocr["count"] == 3
    assert ocr["p50_ms"] == 4000.0
    assert ocr["p95_ms"] == 5000.0


def test_window_summary_lists_every_stage_even_without_samples() -> None:
    summary = LatencyWindow(size=10).summary()

    assert set(summary) == set(STAGES)
    assert summary["matching"] == {"count": 0, "p50_ms": None, "p95_ms": None}


# --- time_stage --------------------------------------------------------------------------------


def test_time_stage_records_a_successful_run() -> None:
    count_before = sample_value("dewbetter_stage_duration_seconds_count", {"stage": "ocr"})

    with time_stage("ocr"):
        pass

    assert sample_value("dewbetter_stage_duration_seconds_count", {"stage": "ocr"}) == (
        count_before + 1
    )
    assert latency_window.summary()["ocr"]["count"] == 1


def test_time_stage_counts_a_failure_without_recording_its_duration() -> None:
    count_before = sample_value("dewbetter_stage_duration_seconds_count", {"stage": "matching"})
    errors_before = sample_value("dewbetter_stage_errors_total", {"stage": "matching"})

    with pytest.raises(RuntimeError, match="boom"):
        with time_stage("matching"):
            raise RuntimeError("boom")

    assert sample_value("dewbetter_stage_errors_total", {"stage": "matching"}) == (
        errors_before + 1
    )
    assert sample_value("dewbetter_stage_duration_seconds_count", {"stage": "matching"}) == (
        count_before
    )
    assert latency_window.summary()["matching"]["count"] == 0


def test_time_stage_rejects_an_unknown_stage_name() -> None:
    with pytest.raises(ValueError, match="Unknown stage"):
        with time_stage("orc"):  # typo on purpose
            pass


# --- HTTP middleware ---------------------------------------------------------------------------


def test_middleware_labels_requests_by_route_template(client: TestClient) -> None:
    labels = {"method": "GET", "route": "/health", "status": "200"}
    before = sample_value("dewbetter_http_request_duration_seconds_count", labels)

    client.get("/health")

    assert sample_value("dewbetter_http_request_duration_seconds_count", labels) == before + 1


def test_middleware_groups_404s_under_one_unmatched_label(client: TestClient) -> None:
    labels = {"method": "GET", "route": "unmatched", "status": "404"}
    before = sample_value("dewbetter_http_request_duration_seconds_count", labels)

    client.get("/no-such-page/123")
    client.get("/another-missing-page")

    assert sample_value("dewbetter_http_request_duration_seconds_count", labels) == before + 2


def test_middleware_does_not_time_the_metrics_endpoints(client: TestClient) -> None:
    client.get("/metrics")
    client.get("/metrics/latency")

    for route in ("/metrics", "/metrics/latency"):
        labels = {"method": "GET", "route": route, "status": "200"}
        assert sample_value("dewbetter_http_request_duration_seconds_count", labels) == 0.0
