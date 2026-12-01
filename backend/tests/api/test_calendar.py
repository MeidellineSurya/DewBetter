"""Connecting to Google Calendar through the API, with Google replaced by tests/google.py."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import GoogleConnectAttempt, GoogleConnection
from tests.google import SCOPES, FakeGoogle, problem

RETURN_URL = "exp://127.0.0.1:8081/--/google-calendar"


def start(api: TestClient, headers: dict, return_url: str = RETURN_URL) -> str:
    response = api.post("/calendar/google/start", json={"return_url": return_url}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["authorization_url"]


def follow_callback(api: TestClient, callback_url: str) -> dict[str, str]:
    """Google sends the browser to our callback, which sends it on to the app."""
    parts = urlsplit(callback_url)
    response = api.get(f"{parts.path}?{parts.query}", follow_redirects=False)
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    assert location.startswith(f"{RETURN_URL}?")
    return {key: value[0] for key, value in parse_qs(urlsplit(location).query).items()}


def complete(api: TestClient, headers: dict, answer: dict) -> httpx.Response:
    body = {"state": answer["state"], "code": answer["code"], "time_zone": "Europe/Paris"}
    return api.post("/calendar/google/complete", json=body, headers=headers)


def connect(api: TestClient, headers: dict, google: FakeGoogle) -> None:
    answer = follow_callback(api, google.consent(start(api, headers)))
    response = complete(api, headers, answer)
    assert response.status_code == 200, response.text
    assert response.json()["google"] == "connected"


# --- connecting ------------------------------------------------------------------------------


def test_connecting(api: TestClient, alice: dict, fake_google: FakeGoogle) -> None:
    before = api.get("/calendar", headers=alice).json()
    assert before["google"] == "not_connected"
    assert before["preferences"] == {
        "morning_time": "07:30:00",
        "evening_time": "22:00:00",
        "time_zone": None,
    }

    connect(api, alice, fake_google)

    after = api.get("/calendar", headers=alice).json()
    assert after["google"] == "connected" and after["connected_at"] is not None
    assert after["has_calendar"] is False  # made when the first session is written
    assert after["preferences"]["time_zone"] == "Europe/Paris"


def test_only_the_two_promised_permissions_are_asked_for(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    query = parse_qs(urlsplit(start(api, alice)).query)
    assert set(query["scope"][0].split()) == SCOPES


def test_tokens_are_encrypted_in_the_database(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    connect(api, alice, fake_google)

    row = db.execute(text("SELECT * FROM google_connections")).mappings().one()
    [refresh_token] = fake_google.refresh_tokens
    [access_token] = fake_google.access_tokens
    stored = " ".join(str(value) for value in row.values())
    assert refresh_token not in stored and access_token not in stored
    assert row["refresh_token"].startswith("gAAAA")  # a Fernet token


def test_someone_elses_answer_cannot_be_attached_to_my_account(
    api: TestClient, alice: dict, bob: dict, fake_google: FakeGoogle, db: Session
) -> None:
    """Alice starts connecting and sends the consent link to Bob, hoping his calendar ends up
    on her account. His phone gets Google's answer, and his account didn't start it."""
    answer = follow_callback(api, fake_google.consent(start(api, alice)))

    response = complete(api, bob, answer)

    assert response.status_code == 400
    assert db.scalars(select(GoogleConnection)).all() == []


def test_a_sign_in_can_be_finished_once(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    url = start(api, alice)
    answer = follow_callback(api, fake_google.consent(url))
    # A second code Google would accept for the same sign-in, so only our own check can refuse.
    second_code = parse_qs(urlsplit(fake_google.consent(url)).query)["code"][0]

    assert complete(api, alice, answer).status_code == 200
    assert complete(api, alice, answer | {"code": second_code}).status_code == 400
    assert second_code in fake_google.codes  # Google was never asked


def test_a_code_from_another_sign_in_is_refused(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    """PKCE: a stolen code only works with the sign-in it was made for."""
    stolen = follow_callback(api, fake_google.consent(start(api, alice)))["code"]
    mine = follow_callback(api, fake_google.consent(start(api, alice)))

    response = complete(api, alice, {"state": mine["state"], "code": stolen})

    assert response.status_code == 400
    assert api.get("/calendar", headers=alice).json()["google"] == "not_connected"


def test_starting_again_replaces_the_first_sign_in(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    start(api, alice)
    start(api, alice)
    assert len(db.scalars(select(GoogleConnectAttempt)).all()) == 1


def test_an_expired_sign_in_is_refused(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    url = start(api, alice)
    callback = urlsplit(fake_google.consent(url))
    db.execute(
        update(GoogleConnectAttempt).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )

    response = api.get(f"{callback.path}?{callback.query}", follow_redirects=False)

    assert response.status_code == 400 and "expired" in response.text


def test_saying_no_goes_back_to_the_app(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    answer = follow_callback(api, fake_google.deny(start(api, alice)))
    assert answer["error"] == "denied" and "code" not in answer


def test_unticking_a_permission_is_explained_and_undone(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    only_one = {"https://www.googleapis.com/auth/calendar.freebusy"}
    answer = follow_callback(api, fake_google.consent(start(api, alice), granted=only_one))

    response = complete(api, alice, answer)

    assert response.status_code == 422
    assert "Both permissions are needed" in response.json()["detail"]
    assert len(fake_google.revoked) == 1  # nothing half-granted is left behind
    assert api.get("/calendar", headers=alice).json()["google"] == "not_connected"


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/steal",
        "javascript:alert(1)",
        "//evil.example",
        "exp://127.0.0.1:8081/--/x?next=https://evil.example",
        "exp://127.0.0.1:8081/ x",
        "exp://127.0.0.1:8081/#x",
        "notdewbetter://x",
    ],
)
def test_googles_answer_only_ever_goes_to_the_app(
    api: TestClient, alice: dict, fake_google: FakeGoogle, url: str
) -> None:
    response = api.post("/calendar/google/start", json={"return_url": url}, headers=alice)
    assert response.status_code == 422


def test_expo_go_addresses_are_refused_in_production(
    api: TestClient, alice: dict, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "app_env", "production")
    body = {"return_url": RETURN_URL}
    assert api.post("/calendar/google/start", json=body, headers=alice).status_code == 422
    body = {"return_url": "dewbetter://google-calendar"}
    assert api.post("/calendar/google/start", json=body, headers=alice).status_code == 200


def test_without_a_google_client_the_feature_is_off(api: TestClient, alice: dict) -> None:
    assert api.get("/calendar", headers=alice).json()["google"] == "unavailable"
    response = api.post("/calendar/google/start", json={"return_url": RETURN_URL}, headers=alice)
    assert response.status_code == 503


def test_everything_but_the_callback_needs_signing_in(
    api: TestClient, fake_google: FakeGoogle
) -> None:
    assert api.get("/calendar").status_code == 401
    assert api.post("/calendar/google/start", json={"return_url": RETURN_URL}).status_code == 401
    assert api.get("/calendar/busy?first=2026-12-01&last=2026-12-02").status_code == 401
    assert api.get("/calendar/google/callback?state=made-up&code=x").status_code == 400


# --- usual times -------------------------------------------------------------------------------


def test_usual_times(api: TestClient, alice: dict) -> None:
    body = {"morning_time": "06:45", "evening_time": "23:15", "time_zone": "Asia/Jakarta"}
    response = api.put("/calendar/preferences", json=body, headers=alice)
    assert response.json()["preferences"] == {
        "morning_time": "06:45:00",
        "evening_time": "23:15:00",
        "time_zone": "Asia/Jakarta",
    }


@pytest.mark.parametrize(
    "change",
    [{"time_zone": "Mars/Olympus"}, {"morning_time": "07:30:30"}, {"evening_time": "22:00Z"}],
)
def test_bad_usual_times_are_refused(api: TestClient, alice: dict, change: dict) -> None:
    body = {"morning_time": "06:45", "evening_time": "23:15", "time_zone": "Asia/Jakarta"}
    assert api.put("/calendar/preferences", json=body | change, headers=alice).status_code == 422


# --- busy times --------------------------------------------------------------------------------


def test_busy_times_come_back_in_the_persons_time_zone(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    fake_google.busy = [{"start": "2026-12-03T18:00:00Z", "end": "2026-12-03T22:30:00Z"}]

    response = api.get("/calendar/busy?first=2026-12-01&last=2026-12-07", headers=alice)

    assert response.json() == [
        {"start": "2026-12-03T19:00:00+01:00", "end": "2026-12-03T23:30:00+01:00"}
    ]


@pytest.mark.parametrize(
    "query", ["first=2026-12-07&last=2026-12-01", "first=2026-12-01&last=2027-02-01"]
)
def test_bad_ranges_are_refused(
    api: TestClient, alice: dict, fake_google: FakeGoogle, query: str
) -> None:
    connect(api, alice, fake_google)
    assert api.get(f"/calendar/busy?{query}", headers=alice).status_code == 422


def test_an_expired_access_token_is_renewed_without_bothering_anyone(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    fake_google.expire_access_tokens()

    response = api.get("/calendar/busy?first=2026-12-01&last=2026-12-01", headers=alice)

    assert response.status_code == 200 and fake_google.refreshes == 1


def test_when_google_ends_access_the_person_is_asked_to_reconnect(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    connect(api, alice, fake_google)
    fake_google.end_access()

    response = api.get("/calendar/busy?first=2026-12-01&last=2026-12-01", headers=alice)

    assert response.status_code == 409 and "Reconnect" in response.json()["detail"]
    assert api.get("/calendar", headers=alice).json()["google"] == "needs_reconnect"
    row = db.scalars(select(GoogleConnection)).one()
    assert row.refresh_token is None and row.access_token is None
    connect(api, alice, fake_google)  # and reconnecting works


def test_a_google_outage_is_not_mistaken_for_lost_access(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    fake_google.next_calendar = [problem(503, "backendError")] * 4

    response = api.get("/calendar/busy?first=2026-12-01&last=2026-12-01", headers=alice)

    assert response.status_code == 503
    assert api.get("/calendar", headers=alice).json()["google"] == "connected"


def test_the_status_notices_that_google_ended_access(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    fake_google.expires_in = 1  # due for renewal at once
    connect(api, alice, fake_google)
    assert api.get("/calendar", headers=alice).json()["google"] == "connected"

    fake_google.end_access()

    assert api.get("/calendar", headers=alice).json()["google"] == "needs_reconnect"


def test_the_status_asks_google_only_when_a_token_is_due(
    api: TestClient, alice: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    for _ in range(3):
        api.get("/calendar", headers=alice)
    assert fake_google.refreshes == 0


# --- disconnecting -----------------------------------------------------------------------------


def give_a_calendar(db: Session, google: FakeGoogle) -> str:
    google.calendars["dew@group"] = {}
    db.execute(update(GoogleConnection).values(calendar_id="dew@group"))
    return "dew@group"


@pytest.mark.parametrize("remove", [True, False])
def test_disconnecting(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session, remove: bool
) -> None:
    connect(api, alice, fake_google)
    calendar_id = give_a_calendar(db, fake_google)

    response = api.post(
        "/calendar/google/disconnect", json={"remove_calendar": remove}, headers=alice
    )

    assert response.json() == {"calendar_removed": remove, "access_ended": True}
    assert (calendar_id in fake_google.calendars) is not remove
    assert fake_google.refresh_tokens == {}  # revoked at Google too
    after = api.get("/calendar", headers=alice).json()
    assert after["google"] == "not_connected"
    assert after["has_calendar"] is not remove


def test_if_the_calendar_cannot_be_removed_the_connection_is_kept(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    connect(api, alice, fake_google)
    give_a_calendar(db, fake_google)
    fake_google.next_calendar = [httpx.ConnectError("down")] * 4

    response = api.post(
        "/calendar/google/disconnect", json={"remove_calendar": True}, headers=alice
    )

    assert response.status_code == 503
    assert api.get("/calendar", headers=alice).json()["google"] == "connected"


def test_disconnecting_after_google_ended_access(
    api: TestClient, alice: dict, fake_google: FakeGoogle, db: Session
) -> None:
    connect(api, alice, fake_google)
    give_a_calendar(db, fake_google)
    fake_google.end_access()
    api.get("/calendar/busy?first=2026-12-01&last=2026-12-01", headers=alice)

    response = api.post(
        "/calendar/google/disconnect", json={"remove_calendar": True}, headers=alice
    )

    # Too late to remove anything: the app tells the person how to do it themselves.
    assert response.json() == {"calendar_removed": False, "access_ended": True}


def test_disconnecting_twice_is_409(api: TestClient, alice: dict, fake_google: FakeGoogle) -> None:
    connect(api, alice, fake_google)
    body = {"remove_calendar": False}
    assert api.post("/calendar/google/disconnect", json=body, headers=alice).status_code == 200
    assert api.post("/calendar/google/disconnect", json=body, headers=alice).status_code == 409
