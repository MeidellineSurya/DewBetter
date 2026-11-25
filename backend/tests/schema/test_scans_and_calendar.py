from datetime import date

from sqlalchemy.orm import Session

from app.models import CalendarSyncLog, Scan
from tests.schema.helpers import (
    assert_rejected,
    make_product,
    make_routine,
    make_user,
    new_rule,
)


def test_a_typed_ingredient_list_is_stored_without_a_product(db: Session) -> None:
    scan = Scan(user_id=make_user(db).id, input_method="typed", raw_text="Water, Glycerin")
    db.add(scan)
    db.flush()

    assert scan.product_id is None
    assert scan.cleaned_ingredients is None


def test_scan_input_method_must_be_an_allowed_value(db: Session) -> None:
    user = make_user(db)

    assert_rejected(
        db,
        "ck_scans_input_method_valid",
        Scan(user_id=user.id, input_method="camera", raw_text="Water"),
    )


def test_cleaned_ingredients_round_trip_as_a_json_list(db: Session) -> None:
    scan = Scan(
        user_id=make_user(db).id,
        input_method="photo_ocr",
        raw_text="WATER, GLYCER1N",
        cleaned_ingredients=["Water", "Glycerin"],
        cleanup_method="model",
    )
    db.add(scan)
    db.flush()
    db.expire_all()

    assert db.get(Scan, scan.id).cleaned_ingredients == ["Water", "Glycerin"]


def test_a_cleaned_list_must_say_how_it_was_made(db: Session) -> None:
    user = make_user(db)

    assert_rejected(
        db,
        "ck_scans_cleanup_recorded",
        Scan(
            user_id=user.id, input_method="typed", raw_text="Water", cleaned_ingredients=["Water"]
        ),
    )
    assert_rejected(
        db,
        "ck_scans_cleanup_recorded",
        Scan(user_id=user.id, input_method="typed", raw_text="Water", cleanup_method="splitter"),
    )


def test_cleanup_method_must_be_known(db: Session) -> None:
    assert_rejected(
        db,
        "ck_scans_cleanup_method_valid",
        Scan(
            user_id=make_user(db).id,
            input_method="typed",
            raw_text="Water",
            cleaned_ingredients=["Water"],
            cleanup_method="guessed",
        ),
    )


def test_deleting_a_product_keeps_its_scans(db: Session) -> None:
    user = make_user(db)
    product = make_product(db, user)
    scan = Scan(user_id=user.id, product_id=product.id, input_method="typed", raw_text="Water")
    db.add(scan)
    db.flush()

    db.delete(product)
    db.flush()
    db.refresh(scan)

    assert scan.product_id is None
    assert scan.user_id == user.id  # only product_id was cleared


def _log(user_id, **overrides) -> CalendarSyncLog:
    fields = {
        "google_calendar_id": "primary",
        "google_event_id": "evt1",
        "action": "create",
        "event_date": date(2026, 11, 5),
        "time_of_day": "pm",
        "status": "succeeded",
    } | overrides
    return CalendarSyncLog(user_id=user_id, **fields)


def test_a_failed_calendar_write_must_record_an_error(db: Session) -> None:
    user = make_user(db)

    assert_rejected(
        db,
        "ck_calendar_sync_log_failure_has_error",
        _log(user.id, status="failed", google_event_id=None),
    )


def test_a_calendar_event_is_morning_or_evening(db: Session) -> None:
    user = make_user(db)

    assert_rejected(db, "ck_calendar_sync_log_time_valid", _log(user.id, time_of_day="both"))


def test_deleting_a_rule_keeps_its_calendar_history(db: Session) -> None:
    user = make_user(db)
    rule = new_rule(user, make_routine(db, user), make_product(db, user))
    db.add(rule)
    db.flush()
    log = _log(user.id, schedule_rule_id=rule.id)
    db.add(log)
    db.flush()

    db.delete(rule)
    db.flush()
    db.refresh(log)

    assert log.schedule_rule_id is None
    assert log.user_id == user.id  # only schedule_rule_id was cleared


def test_a_scan_cannot_be_saved_to_another_users_product(db: Session) -> None:
    alice = make_user(db, "alice@example.com")
    bobs_product = make_product(db, make_user(db, "bob@example.com"))

    assert_rejected(
        db,
        "fk_scans_product_id_products",
        Scan(user_id=alice.id, product_id=bobs_product.id, input_method="typed", raw_text="Water"),
    )


def test_a_calendar_entry_cannot_reference_another_users_rule(db: Session) -> None:
    bob = make_user(db, "bob@example.com")
    bobs_rule = new_rule(bob, make_routine(db, bob), make_product(db, bob))
    db.add(bobs_rule)
    db.flush()
    alice = make_user(db, "alice@example.com")

    assert_rejected(
        db,
        "fk_calendar_sync_log_schedule_rule_id_product_schedule_rules",
        _log(alice.id, schedule_rule_id=bobs_rule.id),
    )
