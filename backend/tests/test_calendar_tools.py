"""The calendar tools the planner will use, against the fake Google (tests/google.py)."""

from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calendar import connection, google, tools
from app.calendar.tools import RoutineSession, ToolError, UnknownEvent
from app.models import CalendarPreferences, CalendarSyncLog, GoogleConnection, User
from app.models.choices import TimeOfDay
from tests.google import FakeGoogle, problem
from tests.schema.helpers import make_product, make_routine, make_user, new_rule

TOMORROW = datetime.now(UTC).date() + timedelta(days=2)  # in the future in every time zone


def connect(db: Session, user: User, fake_google: FakeGoogle) -> None:
    url = connection.start(db, user, "dewbetter://google-calendar")
    answer = parse_qs(urlsplit(fake_google.consent(url)).query)
    connection.complete(db, user, answer["state"][0], answer["code"][0])
    if db.get(CalendarPreferences, user.id) is None:
        db.add(CalendarPreferences(user_id=user.id, time_zone="Europe/Paris"))
    db.commit()
    db.refresh(db.get(CalendarPreferences, user.id))


@pytest.fixture
def user(db: Session, fake_google: FakeGoogle) -> User:
    user = make_user(db)
    connect(db, user, fake_google)
    return user


def session_on(day: date = TOMORROW, **changes) -> RoutineSession:
    fields = {
        "event_date": day,
        "time_of_day": TimeOfDay.PM,
        "routine_name": "Wind down",
        "product_names": ("AHA toner", "Barrier cream"),
    }
    return RoutineSession(**(fields | changes))


def log_of(db: Session, user: User) -> list[tuple]:
    rows = db.scalars(
        select(CalendarSyncLog)
        .where(CalendarSyncLog.user_id == user.id)
        .order_by(CalendarSyncLog.created_at)
    )
    return [(row.action, row.status, row.error_message) for row in rows]


def the_events(fake_google: FakeGoogle) -> dict[str, dict]:
    [events] = fake_google.calendars.values()
    return events


# --- creating ------------------------------------------------------------------------------------


def test_the_first_session_makes_the_dewbetter_calendar(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    event_id = tools.create_session(db, user, session_on())
    tools.create_session(db, user, session_on(TOMORROW + timedelta(days=1)))

    assert list(fake_google.calendar_names.values()) == ["DewBetter"]  # one, not two
    assert len(the_events(fake_google)) == 2
    event = the_events(fake_google)[event_id]
    assert event["summary"] == "Wind down"
    assert event["description"] == "1. AHA toner\n2. Barrier cream"
    assert event["start"] == {
        "dateTime": f"{TOMORROW.isoformat()}T22:00:00",
        "timeZone": "Europe/Paris",
    }
    assert event["end"]["dateTime"] == f"{TOMORROW.isoformat()}T22:15:00"
    # Doesn't make the person look busy, or show others what it is.
    assert event["transparency"] == "transparent" and event["visibility"] == "private"
    assert log_of(db, user) == [("create", "succeeded", None)] * 2


def test_morning_sessions_and_a_chosen_time(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    morning = tools.create_session(db, user, session_on(time_of_day=TimeOfDay.AM))
    late = tools.create_session(db, user, session_on(start_time=time(23, 50)))

    events = the_events(fake_google)
    assert events[morning]["start"]["dateTime"].endswith("T07:30:00")
    # A session that runs past midnight ends the next day.
    next_day = (TOMORROW + timedelta(days=1)).isoformat()
    assert events[late]["end"]["dateTime"] == f"{next_day}T00:05:00"


def test_one_log_row_per_rule_in_the_session(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    routine = make_routine(db, user)
    rules = [new_rule(user, routine, make_product(db, user, name)) for name in ("Toner", "Cream")]
    db.add_all(rules)
    db.flush()

    event_id = tools.create_session(
        db, user, session_on(schedule_rule_ids=tuple(rule.id for rule in rules))
    )

    rows = db.scalars(select(CalendarSyncLog)).all()
    assert {row.schedule_rule_id for row in rows} == {rule.id for rule in rules}
    assert {row.google_event_id for row in rows} == {event_id}


def test_a_lost_reply_does_not_make_a_second_event(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    tools.create_session(db, user, session_on())
    fake_google.lose_next_reply = True  # the event is made, but we never hear back

    tools.create_session(db, user, session_on(TOMORROW + timedelta(days=1)))

    assert len(the_events(fake_google)) == 2


def test_a_lost_reply_while_making_the_calendar_is_not_repeated(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    fake_google.lose_next_reply = True
    with pytest.raises(google.GoogleUnavailable):
        tools.create_session(db, user, session_on())
    assert fake_google.calls.count("POST /calendars") == 1


def test_a_calendar_the_person_deleted_is_made_again(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    tools.create_session(db, user, session_on())
    fake_google.calendars.clear()

    tools.create_session(db, user, session_on())

    assert len(the_events(fake_google)) == 1
    [calendar_id] = fake_google.calendars
    assert db.get(GoogleConnection, user.id).calendar_id == calendar_id


@pytest.mark.parametrize(
    "failure",
    [
        problem(429, "rateLimitExceeded"),
        problem(403, "userRateLimitExceeded"),
        problem(503, "backendError"),
        httpx.ConnectError("down"),
    ],
)
def test_a_busy_google_is_tried_again(
    db: Session, user: User, fake_google: FakeGoogle, failure
) -> None:
    tools.create_session(db, user, session_on())
    fake_google.next_calendar = [failure] * 3  # then it recovers
    tools.create_session(db, user, session_on())
    assert len(the_events(fake_google)) == 2


def test_a_failure_is_logged_and_raised(db: Session, user: User, fake_google: FakeGoogle) -> None:
    tools.create_session(db, user, session_on())
    fake_google.next_calendar = [problem(403, "forbidden")]

    with pytest.raises(google.GoogleRefused):
        tools.create_session(db, user, session_on())

    assert log_of(db, user)[-1] == ("create", "failed", "refused_forbidden")


def test_access_that_ended_is_logged_and_raised(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    tools.create_session(db, user, session_on())
    fake_google.end_access()

    with pytest.raises(connection.NotConnected) as info:
        tools.create_session(db, user, session_on())

    assert info.value.ended
    assert log_of(db, user)[-1] == ("create", "failed", "access_ended")


# --- changing and deleting -------------------------------------------------------------------


def test_moving_then_deleting_a_session(db: Session, user: User, fake_google: FakeGoogle) -> None:
    event_id = tools.create_session(db, user, session_on())

    tools.update_session(db, user, event_id, session_on(start_time=time(21, 30)))
    assert the_events(fake_google)[event_id]["start"]["dateTime"].endswith("T21:30:00")
    tools.delete_session(db, user, event_id)

    assert the_events(fake_google) == {}
    assert [row[0] for row in log_of(db, user)] == ["create", "update", "delete"]
    with pytest.raises(UnknownEvent):
        tools.delete_session(db, user, event_id)


def test_deleting_what_the_person_already_deleted_is_fine(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    event_id = tools.create_session(db, user, session_on())
    the_events(fake_google).clear()
    tools.delete_session(db, user, event_id)
    assert log_of(db, user)[-1] == ("delete", "succeeded", None)


def test_only_events_dewbetter_made_can_be_touched(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    tools.create_session(db, user, session_on())
    before = len(fake_google.calls)
    for action in (
        lambda: tools.delete_session(db, user, "dentistappointment"),
        lambda: tools.update_session(db, user, "dentistappointment", session_on()),
    ):
        with pytest.raises(UnknownEvent):
            action()
    assert len(fake_google.calls) == before  # Google was never asked


def test_another_persons_event_cannot_be_touched(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    event_id = tools.create_session(db, user, session_on())
    other = make_user(db, "other@example.com")
    connect(db, other, fake_google)
    with pytest.raises(UnknownEvent):
        tools.delete_session(db, other, event_id)
    assert event_id in the_events(fake_google)


# --- limits --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"time_of_day": TimeOfDay.BOTH},
        {"time_of_day": TimeOfDay.EITHER},
        {"event_date": date(2020, 1, 1)},
        {"event_date": datetime.now(UTC).date() + timedelta(days=90)},
        {"product_names": ()},
        {"product_names": tuple(f"P{n}" for n in range(21))},
        {"product_names": ("x" * 201,)},
        {"routine_name": "  "},
    ],
)
def test_what_a_session_may_not_be(
    db: Session, user: User, fake_google: FakeGoogle, changes: dict
) -> None:
    with pytest.raises(ToolError):
        tools.create_session(db, user, session_on(**changes))
    assert fake_google.calls == []


def test_a_session_cannot_name_another_persons_rule(
    db: Session, user: User, fake_google: FakeGoogle
) -> None:
    other = make_user(db, "other@example.com")
    rule = new_rule(other, make_routine(db, other), make_product(db, other))
    db.add(rule)
    db.flush()
    with pytest.raises(ToolError, match="Unknown schedule rule"):
        tools.create_session(db, user, session_on(schedule_rule_ids=(rule.id,)))


def test_nothing_is_written_without_a_connection(db: Session, fake_google: FakeGoogle) -> None:
    user = make_user(db)
    db.add(CalendarPreferences(user_id=user.id, time_zone="Europe/Paris"))
    db.flush()
    with pytest.raises(connection.NotConnected) as info:
        tools.create_session(db, user, session_on())
    assert not info.value.ended
    assert fake_google.calls == []
