"""People's notes, wishes and Google's tokens are stored encrypted, and nothing else gets in
(D-057, D-065)."""

import sys
from datetime import date, time
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AvoidedIngredient, GoogleConnection, Plan, Product, SkinProfile
from app.models.choices import PlanStatus
from app.security.crypto import UNREADABLE
from tests.schema.helpers import make_product, make_user

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from rotate_encryption_keys import rotate_all  # noqa: E402

PROFILE = {
    "skin_type": "dry",
    "avoided_ingredients": [{"name": "Fragrance", "reason": "gives me a rash"}],
}


def stored(db: Session, sql: str) -> str:
    """What the database itself holds, bypassing the models."""
    return db.execute(text(sql)).scalar_one()


def test_a_reason_is_shown_as_written_but_stored_encrypted(
    api: TestClient, alice: dict, db: Session
) -> None:
    api.put("/profile", json=PROFILE, headers=alice)
    shown = api.get("/profile", headers=alice).json()["avoided_ingredients"][0]["reason"]
    assert shown == "gives me a rash"

    raw = stored(db, "SELECT reason FROM avoided_ingredients")
    assert raw.startswith("gAAAAA") and "rash" not in raw


def test_product_notes_are_stored_encrypted(api: TestClient, alice: dict, db: Session) -> None:
    product = {"name": "Barrier cream", "notes": "Stings on the left cheek"}
    created = api.post("/products", json=product, headers=alice).json()
    assert created["notes"] == "Stings on the left cheek"
    assert "Stings" not in stored(db, "SELECT notes FROM products")


def test_the_database_refuses_plain_text_in_encrypted_columns(db: Session) -> None:
    """The models always encrypt; raw SQL, like a careless script or migration, is what could
    slip plain text in."""
    user = make_user(db)
    product = make_product(db, user)

    savepoint = db.begin_nested()
    with pytest.raises(IntegrityError) as info:
        db.execute(text("UPDATE products SET notes = 'plain' WHERE id = :id"), {"id": product.id})
    savepoint.rollback()
    assert info.value.orig.diag.constraint_name == "ck_products_notes_encrypted"

    savepoint = db.begin_nested()
    with pytest.raises(IntegrityError) as info:
        db.execute(
            text(
                "INSERT INTO google_connections (user_id, status, refresh_token) "
                "VALUES (:id, 'connected', 'a-plain-refresh-token')"
            ),
            {"id": user.id},
        )
    savepoint.rollback()
    assert info.value.orig.diag.constraint_name == "ck_google_connections_refresh_token_encrypted"

    plan = Plan(
        user_id=user.id,
        first_day=date(2026, 12, 28),
        status=PlanStatus.DRAFTING,
        time_zone="Europe/Paris",
        morning_time=time(7),
        evening_time=time(21),
    )
    db.add(plan)
    db.flush()
    savepoint = db.begin_nested()
    with pytest.raises(IntegrityError) as info:
        db.execute(
            text(
                "INSERT INTO plan_steps (plan_id, position, kind, text) "
                "VALUES (:plan, 1, 'note', 'Read the wishes: away on Tuesday')"
            ),
            {"plan": plan.id},
        )
    savepoint.rollback()
    assert info.value.orig.diag.constraint_name == "ck_plan_steps_text_encrypted"


def test_a_note_saved_with_a_retired_key_reads_as_unreadable(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = make_user(db)
    product = make_product(db, user)
    product.notes = "Patch test first"
    db.flush()

    monkeypatch.setattr(
        get_settings(), "encryption_keys", SecretStr(Fernet.generate_key().decode())
    )
    db.expire_all()
    assert db.get(Product, product.id).notes == UNREADABLE


def test_rotating_moves_every_value_to_the_new_key(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = get_settings().encryption_keys.get_secret_value()
    user = make_user(db)
    profile = SkinProfile(user_id=user.id)
    db.add(profile)
    db.flush()
    db.add(AvoidedIngredient(skin_profile_id=profile.id, raw_name="Fragrance", reason="rash"))
    db.add(GoogleConnection(user_id=user.id, status="disconnected"))
    db.flush()

    new = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "encryption_keys", SecretStr(f"{new},{old}"))
    counts = rotate_all(db)
    assert counts["avoided_ingredients.reason"] == (1, 0)

    monkeypatch.setattr(get_settings(), "encryption_keys", SecretStr(new))  # old key retired
    db.expire_all()
    assert db.query(AvoidedIngredient).one().reason == "rash"
