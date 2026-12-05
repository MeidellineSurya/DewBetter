"""Rate limits, body size limits, redacted logs and hidden docs, through the API (D-058)."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from app.security.middleware import RedactQueryStrings
from tests.api.conftest import PASSWORD, register


def login(api: TestClient, email: str, password: str = PASSWORD):
    return api.post("/auth/login", json={"email": email, "password": password})


def test_guessing_one_account_is_stopped_after_ten_tries(api: TestClient) -> None:
    register(api, "alice@example.com")
    register(api, "bob@example.com")
    for _ in range(10):
        assert login(api, "alice@example.com", "wrong password guess").status_code == 401

    refused = login(api, "alice@example.com")  # even the right password waits now
    assert refused.status_code == 429
    assert refused.json()["detail"].startswith("Too many requests. Try again in")
    assert int(refused.headers["Retry-After"]) > 0

    assert login(api, "bob@example.com").status_code == 200  # other accounts are unaffected


def test_many_accounts_from_one_address_are_stopped(api: TestClient) -> None:
    for n in range(10):
        register(api, f"person{n}@example.com")
    response = api.post(
        "/auth/register", json={"email": "one-more@example.com", "password": PASSWORD}
    )
    assert response.status_code == 429


def test_limits_can_be_turned_off(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limits_enabled", False)
    for n in range(12):
        register(api, f"person{n}@example.com")


def test_a_body_too_large_is_refused_before_it_is_read(api: TestClient, alice: dict) -> None:
    huge = {"name": "x", "notes": "x" * (300 * 1024)}
    response = api.post("/products", json=huge, headers=alice)
    assert response.status_code == 413
    assert response.json()["detail"] == "The request body is too large (at most 256 KB)."


def test_a_body_sent_in_chunks_is_cut_off_at_the_limit(api: TestClient, alice: dict) -> None:
    def chunks():
        yield b'{"name": "x", "notes": "'
        for _ in range(40):
            yield b"x" * 8192
        yield b'"}'

    headers = alice | {"Content-Type": "application/json"}
    response = api.post("/products", content=chunks(), headers=headers)
    assert response.status_code == 413


def test_google_sign_in_codes_are_kept_out_of_the_access_log() -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/calendar/google/callback?state=s&code=4/secret", "1.1", 303),
        None,
    )
    RedactQueryStrings().filter(record)
    assert record.getMessage() == (
        '127.0.0.1:1 - "GET /calendar/google/callback?[redacted] HTTP/1.1" 303'
    )


def test_other_paths_are_logged_as_they_are() -> None:
    args = ("127.0.0.1:1", "GET", "/scans?limit=20", "1.1", 200)
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s %s %s %s %d", args, None)
    RedactQueryStrings().filter(record)
    assert record.args == args


def test_the_api_docs_are_only_served_while_developing(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    with TestClient(create_app()) as deployed:
        assert deployed.get("/docs").status_code == 404
        assert deployed.get("/openapi.json").status_code == 404
