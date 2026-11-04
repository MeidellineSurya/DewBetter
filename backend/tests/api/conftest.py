"""Fixtures for API tests: a client backed by the rolled-back test database, and two users.

Requests reuse the test's database session instead of opening their own, so everything an
endpoint commits is still undone when the test ends.
"""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_db

PASSWORD = "correct horse battery staple"


@pytest.fixture
def api(app: FastAPI, db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def register(api: TestClient, email: str = "user@example.com", password: str = PASSWORD) -> dict:
    response = api.post("/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    return response.json()


def bearer(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
def alice(api: TestClient) -> dict[str, str]:
    """Authorization headers for a registered user, Alice."""
    return bearer(register(api, "alice@example.com"))


@pytest.fixture
def bob(api: TestClient) -> dict[str, str]:
    """Authorization headers for a second user, Bob, for ownership tests."""
    return bearer(register(api, "bob@example.com"))
