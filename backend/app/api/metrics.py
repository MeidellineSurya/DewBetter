"""Metrics endpoints.

GET /metrics          Prometheus text format: stage and HTTP histograms, stage error counters.
GET /metrics/latency  JSON: p50/p95 per pipeline stage over the most recent samples.
"""

from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from app.observability.timing import REGISTRY, latency_window

router = APIRouter(tags=["metrics"])


class StageLatency(BaseModel):
    count: int
    p50_ms: float | None
    p95_ms: float | None


class LatencyReport(BaseModel):
    window_size: int
    stages: dict[str, StageLatency]


@router.get("/metrics")
def prometheus_metrics() -> Response:
    return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)


@router.get("/metrics/latency")
def latency_percentiles() -> LatencyReport:
    return LatencyReport(window_size=latency_window.size, stages=latency_window.summary())
