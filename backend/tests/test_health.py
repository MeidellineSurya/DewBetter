from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.db import get_engine


def test_liveness_returns_ok_without_touching_the_database(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_is_ok_when_the_database_answers(app: FastAPI, client: TestClient) -> None:
    # In-memory SQLite stands in for Postgres: all we need is something that answers SELECT 1.
    working_engine = create_engine("sqlite://")
    app.dependency_overrides[get_engine] = lambda: working_engine

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_readiness_is_503_when_the_database_is_unreachable(
    app: FastAPI, client: TestClient
) -> None:
    # Port 1 on localhost refuses connections immediately.
    dead_engine = create_engine(
        "postgresql+psycopg://nobody:nopass@127.0.0.1:1/none",
        connect_args={"connect_timeout": 1},
    )
    app.dependency_overrides[get_engine] = lambda: dead_engine

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable"}
