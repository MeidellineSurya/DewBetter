import base64
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.tokens import create_access_token
from app.config import get_settings
from app.models import RefreshToken, User
from tests.api.conftest import PASSWORD, bearer, register

# --- registration ----------------------------------------------------------------------------


def test_register_returns_tokens_and_stores_only_a_hash(api: TestClient, db: Session) -> None:
    tokens = register(api, "  New.User@Example.COM ")

    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 15 * 60
    user = db.scalar(select(User))
    assert user.email == "new.user@example.com"
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


def test_register_rejects_an_email_in_use_whatever_its_case(api: TestClient) -> None:
    register(api, "taken@example.com")

    response = api.post("/auth/register", json={"email": "TAKEN@example.com", "password": PASSWORD})

    assert response.status_code == 409


INVALID_REGISTRATIONS = {
    "not an email": {"email": "not-an-email", "password": PASSWORD},
    "11-character password": {"email": "a@example.com", "password": "elevenchars"},
    "129-character password": {"email": "a@example.com", "password": "x" * 129},
    "missing email": {"password": PASSWORD},
    "unknown field": {"email": "a@example.com", "password": PASSWORD, "is_admin": True},
}


@pytest.mark.parametrize("body", INVALID_REGISTRATIONS.values(), ids=INVALID_REGISTRATIONS.keys())
def test_register_rejects_invalid_input(api: TestClient, body: dict) -> None:
    assert api.post("/auth/register", json=body).status_code == 422


def test_a_12_character_password_is_accepted(api: TestClient) -> None:
    register(api, "edge@example.com", password="twelve chars")


# --- login -----------------------------------------------------------------------------------


def test_login_accepts_any_capitalization_of_the_email(api: TestClient) -> None:
    register(api, "login@example.com")

    response = api.post("/auth/login", json={"email": "LOGIN@Example.com", "password": PASSWORD})

    assert response.status_code == 200
    assert api.get("/auth/me", headers=bearer(response.json())).status_code == 200


def test_wrong_password_and_unknown_email_look_identical(api: TestClient) -> None:
    register(api, "real@example.com")

    wrong_password = api.post(
        "/auth/login", json={"email": "real@example.com", "password": "not the password"}
    )
    unknown_email = api.post(
        "/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_login_upgrades_a_hash_made_with_weaker_settings(api: TestClient, db: Session) -> None:
    register(api, "old@example.com")
    user = db.scalar(select(User))
    weak_hash = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(PASSWORD)
    user.password_hash = weak_hash
    db.flush()

    response = api.post("/auth/login", json={"email": "old@example.com", "password": PASSWORD})

    assert response.status_code == 200
    assert user.password_hash != weak_hash
    assert user.password_hash.startswith("$argon2id$v=19$m=65536,t=3,p=4$")


# --- access tokens ---------------------------------------------------------------------------


def test_me_returns_the_current_user(api: TestClient) -> None:
    response = api.get("/auth/me", headers=bearer(register(api, "me@example.com")))

    assert response.status_code == 200
    assert response.json()["email"] == "me@example.com"


def test_missing_token_is_401_with_a_bearer_challenge(api: TestClient) -> None:
    response = api.get("/auth/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def _user_id(api: TestClient, tokens: dict) -> str:
    return api.get("/auth/me", headers=bearer(tokens)).json()["id"]


def _claims(user_id: str, **overrides) -> dict:
    now = datetime.now(UTC)
    return {"sub": user_id, "type": "access", "iat": now, "exp": now + timedelta(minutes=5)} | (
        overrides
    )


def _unsigned_token(claims: dict) -> str:
    """A token with "alg": "none" and no signature, built by hand."""

    def encode(part: dict) -> str:
        raw = json.dumps(part, default=lambda value: int(value.timestamp())).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{encode({'alg': 'none', 'typ': 'JWT'})}.{encode(claims)}."


def _secret() -> str:
    return get_settings().jwt_secret.get_secret_value()


# Each forged token belongs to a real, existing user, so the flaw itself is the only
# reason it can be rejected.
FORGED_TOKENS = {
    "expired": lambda uid: create_access_token(uuid.UUID(uid), ttl=timedelta(seconds=-1)),
    "signed with another secret": lambda uid: jwt.encode(
        _claims(uid), "some-other-secret-that-is-long-enough-1234", algorithm="HS256"
    ),
    "alg none, no signature": lambda uid: _unsigned_token(_claims(uid)),
    "wrong token type": lambda uid: jwt.encode(
        _claims(uid, type="refresh"), _secret(), algorithm="HS256"
    ),
    "subject not a uuid": lambda uid: jwt.encode(
        _claims("not-a-uuid"), _secret(), algorithm="HS256"
    ),
    "not a jwt at all": lambda uid: "garbage",
}


@pytest.mark.parametrize("forge", FORGED_TOKENS.values(), ids=FORGED_TOKENS.keys())
def test_forged_or_expired_access_tokens_are_rejected(api: TestClient, forge) -> None:
    user_id = _user_id(api, register(api, "victim@example.com"))
    token = forge(user_id)

    response = api.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_a_refresh_token_cannot_be_used_as_an_access_token(api: TestClient) -> None:
    tokens = register(api)

    response = api.get("/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})

    assert response.status_code == 401


def test_a_valid_token_for_a_deleted_account_is_rejected(api: TestClient, db: Session) -> None:
    tokens = register(api, "gone@example.com")
    db.delete(db.scalar(select(User)))
    db.flush()

    assert api.get("/auth/me", headers=bearer(tokens)).status_code == 401


# --- refresh and logout ----------------------------------------------------------------------


def _refresh(api: TestClient, refresh_token: str):
    return api.post("/auth/refresh", json={"refresh_token": refresh_token})


def test_refresh_returns_a_new_working_pair(api: TestClient) -> None:
    tokens = register(api)

    response = _refresh(api, tokens["refresh_token"])

    assert response.status_code == 200
    new_tokens = response.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]
    assert api.get("/auth/me", headers=bearer(new_tokens)).status_code == 200


def test_reusing_a_refresh_token_ends_every_session(api: TestClient) -> None:
    first = register(api, "reuse@example.com")
    second = _refresh(api, first["refresh_token"]).json()
    other_device = api.post(
        "/auth/login", json={"email": "reuse@example.com", "password": PASSWORD}
    ).json()

    # The already-used first token comes back: treat it as stolen.
    assert _refresh(api, first["refresh_token"]).status_code == 401

    # Every session is now gone, including ones the attacker never had.
    assert _refresh(api, second["refresh_token"]).status_code == 401
    assert _refresh(api, other_device["refresh_token"]).status_code == 401


def test_an_expired_refresh_token_is_rejected(api: TestClient, db: Session) -> None:
    tokens = register(api)
    stored = db.scalar(select(RefreshToken))
    stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.flush()

    assert _refresh(api, tokens["refresh_token"]).status_code == 401


def test_an_unknown_refresh_token_is_rejected(api: TestClient) -> None:
    assert _refresh(api, "made-up-token").status_code == 401


def test_logout_revokes_the_refresh_token(api: TestClient) -> None:
    tokens = register(api)

    response = api.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    assert response.status_code == 204
    assert _refresh(api, tokens["refresh_token"]).status_code == 401


def test_logout_with_an_unknown_token_still_succeeds(api: TestClient) -> None:
    assert api.post("/auth/logout", json={"refresh_token": "made-up-token"}).status_code == 204


def test_logout_does_not_cut_off_an_access_token_already_issued(api: TestClient) -> None:
    """Known trade-off of stateless access tokens (DECISION_LOG.md D-017): after logout, the
    current access token keeps working until it expires, at most 15 minutes. The app should
    discard it on logout."""
    tokens = register(api)
    api.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    assert api.get("/auth/me", headers=bearer(tokens)).status_code == 200


# --- every protected endpoint ----------------------------------------------------------------

PROTECTED = [
    ("GET", "/auth/me"),
    ("GET", "/profile"),
    ("PUT", "/profile"),
    ("GET", "/products"),
    ("POST", "/products"),
    ("GET", f"/products/{uuid.uuid4()}"),
    ("PATCH", f"/products/{uuid.uuid4()}"),
    ("DELETE", f"/products/{uuid.uuid4()}"),
    ("GET", "/routines"),
    ("POST", "/routines"),
    ("GET", f"/routines/{uuid.uuid4()}"),
    ("PATCH", f"/routines/{uuid.uuid4()}"),
    ("DELETE", f"/routines/{uuid.uuid4()}"),
    ("PUT", f"/routines/{uuid.uuid4()}/products/{uuid.uuid4()}"),
    ("DELETE", f"/routines/{uuid.uuid4()}/products/{uuid.uuid4()}"),
    ("POST", "/scans"),
    ("POST", "/scans/text"),
    ("GET", "/scans"),
    ("GET", f"/scans/{uuid.uuid4()}"),
]


@pytest.mark.parametrize(("method", "path"), PROTECTED, ids=[f"{m} {p}" for m, p in PROTECTED])
def test_every_protected_endpoint_requires_a_token(api: TestClient, method: str, path: str) -> None:
    assert api.request(method, path).status_code == 401
