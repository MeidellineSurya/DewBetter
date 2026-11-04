from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import create_app
from app.observability.timing import REGISTRY, latency_window


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def empty_latency_window() -> Iterator[None]:
    """The rolling window is process-global; start every test with it empty."""
    latency_window.clear()
    yield
    latency_window.clear()


def sample_value(name: str, labels: dict[str, str]) -> float:
    """Current value of one Prometheus sample, treating a missing series as 0.

    Prometheus counters can't be reset, so tests compare before/after values instead.
    """
    return REGISTRY.get_sample_value(name, labels) or 0.0
