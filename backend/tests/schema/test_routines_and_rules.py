import pytest
from sqlalchemy.orm import Session

from app.models import Product, ProductScheduleRule, Routine
from tests.schema.helpers import (
    assert_rejected,
    count,
    make_product,
    make_routine,
    make_user,
    new_rule,
)


def test_a_user_can_have_several_routines_with_distinct_names(db: Session) -> None:
    user = make_user(db)
    make_routine(db, user, "Morning")
    make_routine(db, user, "Evening")

    assert_rejected(db, "uq_routines_user_id_name", Routine(user_id=user.id, name="Morning"))


def test_two_users_can_each_have_a_routine_with_the_same_name(db: Session) -> None:
    make_routine(db, make_user(db, "a@example.com"), "Evening")
    make_routine(db, make_user(db, "b@example.com"), "Evening")

    assert count(db, Routine) == 2


def test_a_product_can_be_in_several_routines_but_once_per_routine(db: Session) -> None:
    user = make_user(db)
    cleanser = make_product(db, user, "Cleanser")
    morning = make_routine(db, user, "Morning")
    evening = make_routine(db, user, "Evening")
    db.add_all([new_rule(user, morning, cleanser), new_rule(user, evening, cleanser)])
    db.flush()

    assert_rejected(
        db,
        "uq_product_schedule_rules_routine_id_product_id",
        new_rule(user, morning, cleanser, time_of_day="am"),
    )


def test_a_rule_cannot_put_another_users_product_in_a_routine(db: Session) -> None:
    alice = make_user(db, "alice@example.com")
    bob = make_user(db, "bob@example.com")
    alices_routine = make_routine(db, alice)
    bobs_product = make_product(db, bob)

    assert_rejected(
        db,
        "fk_product_schedule_rules_product_id_products",
        new_rule(alice, alices_routine, bobs_product),
    )


def test_a_rule_cannot_use_another_users_routine(db: Session) -> None:
    alice = make_user(db, "alice@example.com")
    bob = make_user(db, "bob@example.com")
    alices_routine = make_routine(db, alice)
    bobs_product = make_product(db, bob)

    assert_rejected(
        db,
        "fk_product_schedule_rules_routine_id_routines",
        new_rule(bob, alices_routine, bobs_product),
    )


VALID_FREQUENCIES = {
    "daily": {"frequency_kind": "daily"},
    "every other day": {"frequency_kind": "every_n_days", "every_n_days": 2},
    "three times a week": {"frequency_kind": "times_per_week", "times_per_week": 3},
    "Monday and Thursday": {"frequency_kind": "weekdays", "weekdays": [0, 3]},
}


@pytest.mark.parametrize("frequency", VALID_FREQUENCIES.values(), ids=VALID_FREQUENCIES.keys())
def test_valid_frequency_shapes_are_accepted(db: Session, frequency: dict) -> None:
    user = make_user(db)
    rule = new_rule(user, make_routine(db, user), make_product(db, user), **frequency)
    db.add(rule)
    db.flush()

    assert rule.id is not None


INVALID_FREQUENCIES = {
    "daily with an interval": {"frequency_kind": "daily", "every_n_days": 2},
    # The three "without" cases guard against SQL's NULL-means-unknown CHECK loophole.
    "every_n_days without the interval": {"frequency_kind": "every_n_days"},
    "times_per_week without the count": {"frequency_kind": "times_per_week"},
    "weekdays without the list": {"frequency_kind": "weekdays"},
    "every 1 day, which is just daily": {"frequency_kind": "every_n_days", "every_n_days": 1},
    "8 times a week": {"frequency_kind": "times_per_week", "times_per_week": 8},
    "weekdays with an empty list": {"frequency_kind": "weekdays", "weekdays": []},
    "two shapes at once": {
        "frequency_kind": "times_per_week",
        "times_per_week": 2,
        "weekdays": [1],
    },
}


@pytest.mark.parametrize("frequency", INVALID_FREQUENCIES.values(), ids=INVALID_FREQUENCIES.keys())
def test_malformed_frequency_shapes_are_rejected(db: Session, frequency: dict) -> None:
    user = make_user(db)
    rule = new_rule(user, make_routine(db, user), make_product(db, user), **frequency)

    assert_rejected(db, "ck_product_schedule_rules_frequency_shape", rule)


def test_unknown_frequency_kind_is_reported_by_its_own_constraint(db: Session) -> None:
    # Postgres checks CHECK constraints in name order, so "frequency_kind_valid" fires
    # before "frequency_shape" and the error names the real problem.
    user = make_user(db)
    rule = new_rule(user, make_routine(db, user), make_product(db, user), frequency_kind="hourly")

    assert_rejected(db, "ck_product_schedule_rules_frequency_kind_valid", rule)


def test_weekdays_must_be_0_to_6(db: Session) -> None:
    user = make_user(db)
    rule = new_rule(
        user,
        make_routine(db, user),
        make_product(db, user),
        frequency_kind="weekdays",
        weekdays=[7],
    )

    assert_rejected(db, "ck_product_schedule_rules_weekdays_valid", rule)


def test_time_of_day_must_be_an_allowed_value(db: Session) -> None:
    user = make_user(db)
    rule = new_rule(user, make_routine(db, user), make_product(db, user), time_of_day="noon")

    assert_rejected(db, "ck_product_schedule_rules_time_of_day_valid", rule)


def test_deleting_a_routine_removes_its_rules_but_keeps_the_products(db: Session) -> None:
    user = make_user(db)
    routine = make_routine(db, user)
    product = make_product(db, user)
    db.add(new_rule(user, routine, product))
    db.flush()

    db.delete(routine)
    db.flush()

    assert count(db, ProductScheduleRule) == 0
    assert db.get(Product, product.id) is not None


def test_rule_loads_its_routine_and_product(db: Session) -> None:
    user = make_user(db)
    routine = make_routine(db, user, "Evening")
    product = make_product(db, user, "Retinol serum")
    rule = new_rule(user, routine, product, frequency_kind="every_n_days", every_n_days=2)
    db.add(rule)
    db.flush()
    db.expire_all()

    loaded = db.get(ProductScheduleRule, rule.id)
    assert loaded.routine.name == "Evening"
    assert loaded.product.name == "Retinol serum"
    assert [r.id for r in db.get(Routine, routine.id).schedule_rules] == [rule.id]
