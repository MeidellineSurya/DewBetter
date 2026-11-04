from fastapi.testclient import TestClient

from app.observability.timing import STAGES, time_stage


def test_prometheus_endpoint_serves_text_format_with_stage_histograms(client: TestClient) -> None:
    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    body = response.text
    assert "dewbetter_stage_duration_seconds_bucket" in body
    assert "dewbetter_stage_errors_total" in body
    for stage in STAGES:
        assert f'stage="{stage}"' in body


def test_latency_endpoint_reports_every_stage_with_no_samples(client: TestClient) -> None:
    response = client.get("/metrics/latency")

    assert response.status_code == 200
    report = response.json()
    assert report["window_size"] == 1000
    assert set(report["stages"]) == set(STAGES)
    for stage in STAGES:
        assert report["stages"][stage] == {"count": 0, "p50_ms": None, "p95_ms": None}


def test_latency_endpoint_reports_percentiles_after_samples(client: TestClient) -> None:
    for _ in range(2):
        with time_stage("ocr"):
            pass

    ocr = client.get("/metrics/latency").json()["stages"]["ocr"]

    assert ocr["count"] == 2
    assert ocr["p50_ms"] is not None
    assert ocr["p95_ms"] >= ocr["p50_ms"]
