from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.models import (
    AvoidedIngredient,
    CalendarSyncLog,
    GoogleConnection,
    Ingredient,
    Product,
    ProductConflict,
    ProductIngredient,
    ProductScheduleRule,
    Routine,
    Scan,
    SkinProfile,
    User,
)
from app.models.common import ordered_pair
from tests.schema.helpers import (
    assert_rejected,
    count,
    make_ingredient,
    make_product,
    make_routine,
    make_user,
    new_rule,
)


def test_email_must_be_stored_lowercase(db: Session) -> None:
    assert_rejected(
        db, "ck_users_email_lowercase", User(email="Mixed@Example.com", password_hash="x")
    )


def test_email_is_unique(db: Session) -> None:
    make_user(db, "same@example.com")

    assert_rejected(db, "uq_users_email", User(email="same@example.com", password_hash="x"))


def test_a_user_has_at_most_one_skin_profile(db: Session) -> None:
    user = make_user(db)
    db.add(SkinProfile(user_id=user.id))
    db.flush()

    assert_rejected(db, "uq_skin_profiles_user_id", SkinProfile(user_id=user.id))


def test_a_new_skin_profile_starts_empty(db: Session) -> None:
    profile = SkinProfile(user_id=make_user(db).id)
    db.add(profile)
    db.flush()
    db.refresh(profile)

    assert profile.skin_type is None
    assert profile.is_sensitive is False
    assert profile.concerns == []


def test_skin_type_must_be_an_allowed_value(db: Session) -> None:
    user = make_user(db)

    assert_rejected(
        db, "ck_skin_profiles_skin_type_valid", SkinProfile(user_id=user.id, skin_type="glowing")
    )


def test_concerns_must_all_be_allowed_values(db: Session) -> None:
    user = make_user(db)
    allowed = SkinProfile(user_id=user.id, concerns=["acne", "redness"])
    db.add(allowed)
    db.flush()
    db.delete(allowed)
    db.flush()

    assert_rejected(
        db,
        "ck_skin_profiles_concerns_valid",
        SkinProfile(user_id=user.id, concerns=["acne", "wrinkles"]),
    )


def test_deleting_a_user_deletes_everything_they_own(db: Session) -> None:
    owner = make_user(db, "owner@example.com")
    bystander = make_user(db, "bystander@example.com")
    bystander_product = make_product(db, bystander)
    retinol = make_ingredient(db, "Retinol")

    profile = SkinProfile(user_id=owner.id)
    db.add(profile)
    db.flush()
    db.add(AvoidedIngredient(skin_profile_id=profile.id, raw_name="Fragrance"))
    serum = make_product(db, owner, "Serum")
    toner = make_product(db, owner, "Toner")
    db.add(ProductIngredient(product_id=serum.id, position=1, raw_name="Retinol"))
    routine = make_routine(db, owner)
    rule = new_rule(owner, routine, serum)
    db.add(rule)
    a_id, b_id = ordered_pair(serum.id, toner.id)
    db.add(ProductConflict(user_id=owner.id, product_a_id=a_id, product_b_id=b_id, source="user"))
    db.add(Scan(user_id=owner.id, product_id=serum.id, input_method="typed", raw_text="Retinol"))
    db.flush()
    db.add(
        CalendarSyncLog(
            user_id=owner.id,
            schedule_rule_id=rule.id,
            google_calendar_id="primary",
            google_event_id="evt1",
            action="create",
            event_date=date(2026, 11, 5),
            time_of_day="pm",
            status="succeeded",
        )
    )
    db.flush()

    db.delete(owner)
    db.flush()

    for model in (
        SkinProfile,
        AvoidedIngredient,
        Routine,
        ProductScheduleRule,
        ProductIngredient,
        ProductConflict,
        Scan,
        CalendarSyncLog,
    ):
        assert count(db, model) == 0, model.__name__
    # Only the bystander's data and the shared ingredient database remain.
    assert count(db, User) == 1
    assert db.get(Product, bystander_product.id) is not None
    assert db.get(Ingredient, retinol.id) is not None


# --- Google connection -------------------------------------------------------------------------

# Shaped like encrypted values, so only the constraint under test can fail.
TOKEN, ACCESS = "gAAAAA-refresh", "gAAAAA-access"


@pytest.mark.parametrize(
    ("constraint", "fields"),
    [
        ("ck_google_connections_status_valid", {"status": "maybe"}),
        ("ck_google_connections_token_only_while_connected", {"status": "connected"}),
        (
            "ck_google_connections_token_only_while_connected",
            {"status": "disconnected", "refresh_token": TOKEN},
        ),
        (
            "ck_google_connections_access_token_has_expiry",
            {"status": "connected", "refresh_token": TOKEN, "access_token": ACCESS},
        ),
        (
            "ck_google_connections_refresh_token_encrypted",
            {"status": "connected", "refresh_token": "a-plain-token"},
        ),
    ],
)
def test_google_connection_shape(db: Session, constraint: str, fields: dict) -> None:
    user = make_user(db)
    assert_rejected(db, constraint, GoogleConnection(user_id=user.id, **fields))
