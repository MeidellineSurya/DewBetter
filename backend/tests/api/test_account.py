"""Your data: the export, and deleting the account (D-060)."""

import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Plan, Product, Scan, User
from tests.api.conftest import PASSWORD
from tests.api.test_calendar import connect, give_a_calendar
from tests.google import FakeGoogle, problem

TOMORROW = (datetime.now(UTC).astimezone(ZoneInfo("Europe/Paris")) + timedelta(days=1)).date()


@pytest.fixture
def alices_things(api: TestClient, alice: dict) -> None:
    """A bit of everything: a profile with a reason, two products with notes and a clash, a
    routine, a typed scan and a plan."""
    profile = {
        "skin_type": "dry",
        "is_sensitive": True,
        "avoided_ingredients": [{"name": "Fragrance", "reason": "gives me a rash"}],
    }
    api.put("/profile", json=profile, headers=alice)
    serum = api.post(
        "/products",
        json={
            "name": "Night serum",
            "notes": "Patch test first",
            "ingredients": ["Aqua", "Retinol"],
        },
        headers=alice,
    ).json()
    toner = api.post("/products", json={"name": "AHA toner"}, headers=alice).json()
    api.post(
        "/conflicts",
        json={"product_ids": [serum["id"], toner["id"]], "note": "they sting together"},
        headers=alice,
    )
    routine = api.post("/routines", json={"name": "Wind down"}, headers=alice).json()
    rule = {"time_of_day": "pm", "frequency": {"kind": "every_n_days", "every_n_days": 2}}
    api.put(f"/routines/{routine['id']}/products/{serum['id']}", json=rule, headers=alice)
    api.post("/scans/text", json={"text": "Aqua, Glycerin"}, headers=alice)
    api.post(
        "/plans",
        json={"time_zone": "Europe/Paris", "first_day": TOMORROW.isoformat()},
        headers=alice,
    )


@pytest.fixture(autouse=True)
def planning_on_the_test_session(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    from contextlib import contextmanager

    from app.agent import planning

    @contextmanager
    def same_session():
        yield db

    monkeypatch.setattr(planning, "session_factory", same_session)


# --- the export --------------------------------------------------------------------------------


def test_the_export_has_everything_readable(
    api: TestClient, alice: dict, alices_things: None
) -> None:
    response = api.get("/account/export", headers=alice)
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="dewbetter-export-'
    )
    data = response.json()
    assert data["account"]["email"] == "alice@example.com"
    assert data["skin_profile"]["avoided_ingredients"][0]["reason"] == "gives me a rash"
    serum = next(p for p in data["products"] if p["name"] == "Night serum")
    assert serum["notes"] == "Patch test first"
    assert [line["name"] for line in serum["ingredients"]] == ["Aqua", "Retinol"]
    assert data["never_together"][0]["note"] == "they sting together"
    assert data["routines"][0]["products"][0]["frequency"] == {
        "kind": "every_n_days",
        "every_n_days": 2,
    }
    assert data["scans"][0]["text"] == "Aqua, Glycerin"
    [plan] = data["plans"]
    assert plan["sessions"] and plan["trace"]
    assert data["signed_in_sessions"] == 1


def test_the_export_holds_no_secrets(api: TestClient, alice: dict, alices_things: None) -> None:
    text = json.dumps(api.get("/account/export", headers=alice).json())
    assert "argon2" not in text  # no password hash
    assert "gAAAAA" not in text  # nothing still encrypted
    assert alice["Authorization"].removeprefix("Bearer ") not in text  # no session token


def test_the_export_holds_only_your_own_things(
    api: TestClient, alice: dict, bob: dict, alices_things: None
) -> None:
    data = api.get("/account/export", headers=bob).json()
    assert data["account"]["email"] == "bob@example.com"
    assert data["products"] == [] and data["plans"] == [] and data["skin_profile"] is None


# --- deleting the account ----------------------------------------------------------------------


def delete(api: TestClient, headers: dict, password: str = PASSWORD, remove: bool = True):
    body = {"password": password, "remove_google_calendar": remove}
    return api.request("DELETE", "/account", json=body, headers=headers)


def owned(db: Session, model, user_id) -> int:
    return db.scalar(select(func.count()).select_from(model).where(model.user_id == user_id))


def test_deleting_needs_the_password(
    api: TestClient, alice: dict, alices_things: None, db: Session
) -> None:
    response = delete(api, alice, password="not my password at all")
    assert response.status_code == 403
    assert api.get("/auth/me", headers=alice).status_code == 200


def test_deleting_removes_everything_and_nothing_of_anyone_else(
    api: TestClient, alice: dict, bob: dict, alices_things: None, db: Session
) -> None:
    alice_id = db.scalar(select(User.id).where(User.email == "alice@example.com"))
    api.post("/products", json={"name": "Bob's cream"}, headers=bob)

    response = delete(api, alice)
    assert response.status_code == 200
    assert response.json() == {"google_calendar_removed": False}

    for model in (Product, Scan, Plan):
        assert owned(db, model, alice_id) == 0
    assert api.get("/auth/me", headers=alice).status_code == 401
    assert [p["name"] for p in api.get("/products", headers=bob).json()] == ["Bob's cream"]
    login = {"email": "alice@example.com", "password": PASSWORD}
    assert api.post("/auth/login", json=login).status_code == 401


def test_deleting_removes_the_google_calendar_and_ends_access_first(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    connect(api, alice, fake_google)
    calendar_id = give_a_calendar(db, fake_google)

    assert delete(api, alice).json() == {"google_calendar_removed": True}
    assert calendar_id not in fake_google.calendars
    assert fake_google.refresh_tokens == {}  # revoked at Google


def test_if_google_cant_remove_the_calendar_nothing_is_deleted(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    connect(api, alice, fake_google)
    give_a_calendar(db, fake_google)
    fake_google.next_calendar = [problem(503, "backendError")] * 4

    response = delete(api, alice)
    assert response.status_code == 503
    assert api.get("/auth/me", headers=alice).status_code == 200
