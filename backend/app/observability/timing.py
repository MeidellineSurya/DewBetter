"""Latency timing for the scan pipeline stages and for HTTP requests.

Two outputs, both fed by the same measurements:

1. Prometheus histograms, served at GET /metrics in the standard text format.
   Durable, aggregatable, and scrapeable by a Prometheus server if one is ever added.
2. A rolling window of the most recent samples per stage, from which GET /metrics/latency
   computes exact p50/p95 directly.

Why both: the Python Prometheus client's Summary type does not compute quantiles, and turning
histogram buckets into percentiles needs a Prometheus server running histogram_quantile().
The window answers "what is p95 right now?" with no extra infrastructure. It is per-process and
resets on restart, so run uvicorn with a single worker when benchmarking. See DECISION_LOG.md D-007.

Usage inside a pipeline:

    with time_stage("ocr"):
        raw_text = run_tesseract(image)
"""

import math
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager

from fastapi import Request, Response
from prometheus_client import CollectorRegistry, Counter, Histogram

from app.config import get_settings

# The pipeline stages we time. "total" wraps the whole photo pipeline.
# "preprocess" (image decoding and resizing) is separate from "ocr", to tell whether time goes
# to image handling or to Tesseract itself.
# "llm_cleanup" is the whole call to the cleanup model, as the API waits for it. Inside it,
# Ollama reports how long it spent loading the model ("llm_load", near zero once it is in
# memory) and running it ("llm_inference": reading the prompt plus writing the answer). Those
# two are recorded with record_stage(), from Ollama's own measurements (D-038).
STAGES = (
    "preprocess",
    "ocr",
    "llm_cleanup",
    "llm_load",
    "llm_inference",
    "matching",
    "total",
)

# 5 ms to 60 s. Matching should land at the low end; CPU LLM inference may land at the high end.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0)

# Our own registry instead of the global default, so metrics are registered exactly once
# no matter how many times tests build a new app.
REGISTRY = CollectorRegistry()

STAGE_DURATION = Histogram(
    "dewbetter_stage_duration_seconds",
    "Duration of each scan pipeline stage. Successful runs only.",
    labelnames=["stage"],
    buckets=LATENCY_BUCKETS,
    registry=REGISTRY,
)

# prometheus_client appends "_total" to counter names, so this is exposed as
# dewbetter_stage_errors_total.
STAGE_ERRORS = Counter(
    "dewbetter_stage_errors",
    "Scan pipeline stage runs that raised an exception.",
    labelnames=["stage"],
    registry=REGISTRY,
)

HTTP_DURATION = Histogram(
    "dewbetter_http_request_duration_seconds",
    "HTTP request duration by method, route template, and status code.",
    labelnames=["method", "route", "status"],
    buckets=LATENCY_BUCKETS,
    registry=REGISTRY,
)

# prometheus_client appends "_total": exposed as dewbetter_cleanup_fallbacks_total.
CLEANUP_FALLBACKS = Counter(
    "dewbetter_cleanup_fallbacks",
    "Photo scans where the cleanup model failed and the rule-based splitter was used instead.",
    labelnames=["reason"],
    registry=REGISTRY,
)

# Create every stage's series up front so /metrics lists them with zero counts from the start.
for _stage in STAGES:
    STAGE_DURATION.labels(stage=_stage)
    STAGE_ERRORS.labels(stage=_stage)


def nearest_rank_percentile(sorted_values: list[float], q: float) -> float | None:
    """Return the q-th percentile of already-sorted values, using the nearest-rank method.

    Nearest rank means: the smallest sample such that at least q% of samples are <= it.
    With 100 samples, p95 is the 95th smallest. No interpolation, so the answer is always a
    latency that actually happened. Returns None when there are no samples.
    """
    if not 0 < q <= 100:
        raise ValueError(f"q must be in (0, 100], got {q}")
    if not sorted_values:
        return None
    # q * n / 100 keeps whole-number ranks exact in floating point (q / 100 * n can drift).
    rank = math.ceil(q * len(sorted_values) / 100)  # 1-based
    return sorted_values[rank - 1]


def _seconds_to_ms(seconds: float | None) -> float | None:
    return None if seconds is None else round(seconds * 1000, 3)


class LatencyWindow:
    """Keeps the most recent `size` durations, in seconds, for each pipeline stage."""

    def __init__(self, size: int) -> None:
        self.size = size
        # deque(maxlen=...) drops the oldest sample automatically once full.
        self._samples: dict[str, deque[float]] = {s: deque(maxlen=size) for s in STAGES}
        # Sync endpoints run in FastAPI's threadpool, so two requests can record at once.
        self._lock = threading.Lock()

    def add(self, stage: str, seconds: float) -> None:
        with self._lock:
            self._samples[stage].append(seconds)

    def summary(self) -> dict[str, dict[str, int | float | None]]:
        """Per-stage sample count plus p50 and p95 in milliseconds."""
        # Copy under the lock, then sort outside it so recording is never blocked by sorting.
        with self._lock:
            snapshot = {stage: list(values) for stage, values in self._samples.items()}

        result: dict[str, dict[str, int | float | None]] = {}
        for stage, values in snapshot.items():
            values.sort()
            result[stage] = {
                "count": len(values),
                "p50_ms": _seconds_to_ms(nearest_rank_percentile(values, 50)),
                "p95_ms": _seconds_to_ms(nearest_rank_percentile(values, 95)),
            }
        return result

    def clear(self) -> None:
        with self._lock:
            for values in self._samples.values():
                values.clear()


latency_window = LatencyWindow(size=get_settings().latency_window_size)


@contextmanager
def time_stage(stage: str) -> Iterator[None]:
    """Time the wrapped block as one pipeline stage.

    On success the duration goes to the Prometheus histogram and the rolling window.
    On exception the stage's error counter goes up, no duration is recorded, and the
    exception propagates. Failed runs usually end early, so counting them would make
    the stage look faster than it really is.
    """
    if stage not in STAGES:
        raise ValueError(f"Unknown stage {stage!r}; expected one of {STAGES}")

    start = time.perf_counter()
    try:
        yield
    except Exception:
        STAGE_ERRORS.labels(stage=stage).inc()
        raise
    elapsed = time.perf_counter() - start

    STAGE_DURATION.labels(stage=stage).observe(elapsed)
    latency_window.add(stage, elapsed)


def record_stage(stage: str, seconds: float) -> None:
    """Record a duration measured somewhere else, such as the timings Ollama reports."""
    if stage not in STAGES:
        raise ValueError(f"Unknown stage {stage!r}; expected one of {STAGES}")
    STAGE_DURATION.labels(stage=stage).observe(seconds)
    latency_window.add(stage, seconds)


def _route_label(request: Request) -> str:
    """The matched route's path template, like "/scans/{scan_id}", not the raw URL.

    Raw URLs would create one metric series per ID. Requests that matched no route
    (404s) share a single "unmatched" label for the same reason.
    """
    route = request.scope.get("route")
    return route.path if route is not None else "unmatched"


async def http_timing_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Record the duration of every HTTP request except the metrics endpoints themselves."""
    if request.url.path.startswith("/metrics"):
        return await call_next(request)

    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        # Unhandled errors become a 500 further up the stack; record them as such.
        HTTP_DURATION.labels(
            method=request.method, route=_route_label(request), status="500"
        ).observe(time.perf_counter() - start)
        raise

    HTTP_DURATION.labels(
        method=request.method, route=_route_label(request), status=str(response.status_code)
    ).observe(time.perf_counter() - start)
    return response
