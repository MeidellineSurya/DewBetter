"""Planning a week through the API: drafting, questions, approval and the copy in Google.

The rules planner drafts unless a test scripts the model (tests/agent/script.py). The
planner's background task runs inside the request in TestClient, on the test's own session.
"""

import json
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text as text_sql
from sqlalchemy.orm import Session

from app.agent import loop, planning, wishes
from app.config import get_settings
from tests.agent.script import ScriptedOllama, call
from tests.api.test_calendar import connect
from tests.google import FakeGoogle

PARIS = ZoneInfo("Europe/Paris")
TOMORROW = datetime.now(UTC).astimezone(PARIS).date() + timedelta(days=1)


@pytest.fixture(autouse=True)
def planning_on_the_test_session(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    @contextmanager
    def same_session():
        yield db

    monkeypatch.setattr(planning, "session_factory", same_session)


def evenings(first: date = TOMORROW, days: range = range(7)) -> list[str]:
    return [f"{(first + timedelta(days=n)).isoformat()} pm" for n in days]


@pytest.fixture
def week(api: TestClient, alice: dict) -> dict:
    """Alice's "Wind down": a cream every evening, a serum every other evening, and a toner
    three times a week, which she has marked never-together with the serum."""
    routine = api.post("/routines", json={"name": "Wind down"}, headers=alice).json()
    ids = {}
    for name, frequency in [
        ("Barrier cream", {"kind": "daily"}),
        ("Night serum", {"kind": "every_n_days", "every_n_days": 2}),
        ("AHA toner", {"kind": "times_per_week", "times_per_week": 3}),
    ]:
        product = api.post("/products", json={"name": name}, headers=alice).json()
        rule = {"time_of_day": "pm", "frequency": frequency}
        response = api.put(
            f"/routines/{routine['id']}/products/{product['id']}", json=rule, headers=alice
        )
        assert response.status_code == 201, response.text
        ids[name] = product["id"]
    pair = {"product_ids": [ids["Night serum"], ids["AHA toner"]]}
    assert api.post("/conflicts", json=pair, headers=alice).status_code == 201
    return {"routine": routine["id"], **ids}


def plan(api: TestClient, headers: dict, first_day: date | None = TOMORROW) -> dict:
    body = {"time_zone": "Europe/Paris"}
    if first_day:
        body["first_day"] = first_day.isoformat()
    response = api.post("/plans", json=body, headers=headers)
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "drafting"
    return api.get(f"/plans/{response.json()['id']}", headers=headers).json()


def evening_products(result: dict) -> list[list[str]]:
    return [
        [use["product_name"] for s in day["sessions"] if s["part"] == "pm" for use in s["products"]]
        for day in result["days"]
    ]


# --- drafting ----------------------------------------------------------------------------------


def test_a_week_is_drafted_for_review(api: TestClient, alice: dict, week: dict) -> None:
    result = plan(api, alice)
    assert result["status"] == "review", result["note"]
    assert result["planned_by"] == "rules"
    assert (result["first_day"], result["last_day"]) == (
        TOMORROW.isoformat(),
        (TOMORROW + timedelta(days=6)).isoformat(),
    )
    assert result["summary"] == {
        "sessions": 7,
        "open_questions": 0,
        "kept_apart": ["AHA toner & Night serum"],
    }
    products = evening_products(result)
    assert all("Barrier cream" in day for day in products)
    for day in products:
        assert not ("Night serum" in day and "AHA toner" in day)
    assert sum("Night serum" in day for day in products) == 4
    assert sum("AHA toner" in day for day in products) == 3
    assert result["calendar_checked"] is True  # no Google: nothing to check, nothing missed


def test_the_model_plans_when_it_works(
    api: TestClient, alice: dict, week: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    serum_days, toner_days = evenings(days=range(0, 7, 2)), evenings(days=range(1, 7, 2))
    script = ScriptedOllama(
        [
            call("get_routines", why="See what to plan"),
            call("get_busy_times"),
            call("schedule", rule="r1", slots=evenings()),
            call("schedule", rule="r2", slots=serum_days),
            call("schedule", rule="r3", slots=toner_days),
            call("check_plan"),
            call("finish", why="Nothing left to fix"),
        ]
    )
    monkeypatch.setattr(get_settings(), "planner", "assistant")
    monkeypatch.setattr(get_settings(), "planner_model", "test-model")
    monkeypatch.setattr(loop, "transport", httpx.MockTransport(script.handle))

    result = plan(api, alice)
    assert (result["status"], result["planned_by"], result["model"]) == (
        "review",
        "assistant",
        "test-model",
    )
    trace = api.get(f"/plans/{result['id']}/trace", headers=alice).json()
    kinds = [step["kind"] for step in trace]
    assert kinds[:3] == ["note", "note", "model"]  # the calendar, the model's name, a reply
    first_call = next(step for step in trace if step["kind"] == "tool")
    assert first_call["tool"] == "get_routines"
    assert first_call["arguments"]["why"] == "See what to plan"
    assert first_call["result"]["ok"] is True


def test_when_the_model_fails_the_rules_plan_the_week(
    api: TestClient, alice: dict, week: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(get_settings(), "planner", "assistant")
    monkeypatch.setattr(loop, "transport", httpx.MockTransport(down))
    result = plan(api, alice)
    assert (result["status"], result["planned_by"]) == ("review", "rules")
    assert (
        result["note"]
        == "The assistant didn't finish (Ollama didn't answer), so the rules planned it."
    )


def test_nothing_to_plan_fails_with_a_reason(api: TestClient, alice: dict) -> None:
    result = plan(api, alice)
    assert (result["status"], result["note"]) == (
        "failed",
        "Add products to an active routine first",
    )


def test_a_new_draft_replaces_the_old_one(api: TestClient, alice: dict, week: dict) -> None:
    first = plan(api, alice)
    plan(api, alice)
    assert api.get(f"/plans/{first['id']}", headers=alice).json()["status"] == "discarded"


def test_a_plan_starts_within_the_next_54_days(api: TestClient, alice: dict, week: dict) -> None:
    late = {"time_zone": "Europe/Paris", "first_day": (TOMORROW + timedelta(days=60)).isoformat()}
    assert api.post("/plans", json=late, headers=alice).status_code == 409


def test_other_peoples_plans_are_not_found(
    api: TestClient, alice: dict, bob: dict, week: dict
) -> None:
    result = plan(api, alice)
    assert api.get(f"/plans/{result['id']}", headers=bob).status_code == 404
    assert api.get(f"/plans/{result['id']}/trace", headers=bob).status_code == 404
    assert api.post(f"/plans/{result['id']}/approve", headers=bob).status_code == 404


# --- approving ---------------------------------------------------------------------------------


def test_approving_makes_it_the_schedule(api: TestClient, alice: dict, week: dict) -> None:
    result = plan(api, alice, first_day=None)  # from today
    approved = api.post(f"/plans/{result['id']}/approve", headers=alice).json()
    assert approved["status"] == "approved" and approved["copy_status"] == "not_copied"
    assert api.get("/plans/current", headers=alice).json()["id"] == result["id"]

    trace = api.get(f"/plans/{result['id']}/trace", headers=alice).json()
    assert trace[-1] == trace[-1] | {"kind": "person", "text": "Approved the plan."}


def test_no_current_plan_before_one_is_approved(api: TestClient, alice: dict, week: dict) -> None:
    plan(api, alice, first_day=None)
    assert api.get("/plans/current", headers=alice).status_code == 404


def test_a_plan_made_before_the_routines_changed_must_be_made_again(
    api: TestClient, alice: dict, week: dict
) -> None:
    result = plan(api, alice)
    weekly = {"time_of_day": "pm", "frequency": {"kind": "times_per_week", "times_per_week": 2}}
    api.put(f"/routines/{week['routine']}/products/{week['AHA toner']}", json=weekly, headers=alice)
    response = api.post(f"/plans/{result['id']}/approve", headers=alice)
    assert response.status_code == 409
    assert (
        response.json()["detail"]
        == "Your routines changed since this plan was drafted. Plan again."
    )


# --- with Google Calendar ----------------------------------------------------------------------


def busy_thursday(fake_google: FakeGoogle, day: date) -> None:
    """Busy 19:00 to 23:45, Paris time, on that day: nothing free near 22:00."""
    start = datetime.combine(day, datetime.min.time().replace(hour=19), PARIS)
    end = datetime.combine(day, datetime.min.time().replace(hour=23, minute=45), PARIS)
    fake_google.busy = [{"start": start.isoformat(), "end": end.isoformat()}]


def test_a_full_evening_becomes_a_question(
    api: TestClient, alice: dict, week: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    full = TOMORROW + timedelta(days=3)
    busy_thursday(fake_google, full)
    result = plan(api, alice)

    assert result["summary"]["open_questions"] == 1
    assert result["days"][3]["busy"] == ["19:00–23:45"]
    assert result["days"][3]["open_questions"] == ["pm"]
    [question] = result["questions"]
    assert question["title"].endswith("evening is full. Where should Wind down go?")
    labels = [choice["label"] for choice in question["choices"]]
    assert labels[0] == "Later, at 23:45" and labels[-1] == "I’ll pick a time"

    refused = api.post(f"/plans/{result['id']}/approve", headers=alice)
    assert refused.status_code == 409 and refused.json()["detail"] == "Answer every question first"


def test_answering_then_approving_copies_the_week_to_google(
    api: TestClient, alice: dict, week: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    busy_thursday(fake_google, TOMORROW + timedelta(days=3))
    result = plan(api, alice)
    [question] = result["questions"]
    later = 0  # "Later, at 23:45"

    answered = api.post(
        f"/plans/{result['id']}/answers",
        json={"question_id": question["id"], "choice": later},
        headers=alice,
    ).json()
    assert answered["summary"]["open_questions"] == 0
    thursday = answered["days"][3]["sessions"][0]
    assert (thursday["start_time"], thursday["time_set_by"]) == ("23:45:00", "person")

    approved = api.post(f"/plans/{result['id']}/approve", headers=alice).json()
    assert approved["copy_status"] == "copying"  # the copy runs after the response
    copied = api.get(f"/plans/{result['id']}", headers=alice).json()
    assert copied["copy_status"] == "copied"
    [events] = fake_google.calendars.values()
    assert len(events) == 7
    late = next(e for e in events.values() if e["start"]["dateTime"].endswith("T23:45:00"))
    assert late["description"].startswith("1. ")


def test_picking_a_time_needs_the_time(
    api: TestClient, alice: dict, week: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    busy_thursday(fake_google, TOMORROW + timedelta(days=3))
    result = plan(api, alice)
    [question] = result["questions"]
    pick = len(question["choices"]) - 1
    url = f"/plans/{result['id']}/answers"

    without = {"question_id": question["id"], "choice": pick}
    assert api.post(url, json=without, headers=alice).json()["detail"] == "Pick a time"
    too_early = without | {"picked_time": "16:00"}
    assert api.post(url, json=too_early, headers=alice).json()["detail"] == (
        "Pick a time from 17:00 to 23:45"
    )
    during = without | {"picked_time": "20:30"}  # inside the busy time: the person's call
    response = api.post(url, json=during, headers=alice)
    assert response.status_code == 200, response.text
    assert response.json()["days"][3]["sessions"][0]["start_time"] == "20:30:00"


def test_planning_again_replaces_the_events_in_google(
    api: TestClient, alice: dict, week: dict, fake_google: FakeGoogle
) -> None:
    connect(api, alice, fake_google)
    first = plan(api, alice)
    api.post(f"/plans/{first['id']}/approve", headers=alice)
    [events] = fake_google.calendars.values()
    first_ids = set(events)
    assert len(first_ids) == 7

    second = plan(api, alice)
    api.post(f"/plans/{second['id']}/approve", headers=alice)
    assert len(events) == 7 and not set(events) & first_ids
    assert fake_google.deleted_events == first_ids


# --- wishes ------------------------------------------------------------------------------------


def weekday(day: date) -> str:
    return day.strftime("%A")


def test_wishes_are_read_applied_and_shown(
    api: TestClient, alice: dict, week: dict, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = TOMORROW + timedelta(days=2)
    reading = {
        "wishes": [
            {
                "words": f"I'm away on {weekday(away)}",
                "kind": "away",
                "product": "",
                "days": [weekday(away)],
            }
        ],
        "not_understood": ["no fragrance please"],
    }

    def read(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"content": json.dumps(reading)}})

    def planning_model_down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(get_settings(), "planner", "assistant")
    monkeypatch.setattr(wishes, "transport", httpx.MockTransport(read))
    monkeypatch.setattr(loop, "transport", httpx.MockTransport(planning_model_down))
    text = f"I'm away on {weekday(away)}. No fragrance please."
    body = {"time_zone": "Europe/Paris", "first_day": TOMORROW.isoformat(), "wishes": text}
    plan_id = api.post("/plans", json=body, headers=alice).json()["id"]

    result = api.get(f"/plans/{plan_id}", headers=alice).json()
    assert result["planned_by"] == "rules"  # the planning model was down; the wishes still count
    assert result["wishes"] == text
    assert result["wishes_read"]["understood"] == [f"Away {weekday(away)}: no sessions then"]
    assert result["wishes_read"]["unread"] == ["no fragrance please"]
    assert result["days"][2]["sessions"] == []  # nothing on the day away
    assert all(day["sessions"] for i, day in enumerate(result["days"]) if i != 2)

    stored = db.execute(text_sql("SELECT wishes, wishes_read FROM plans")).one()
    assert all(value.startswith("gAAAAA") for value in stored)  # encrypted (D-057)

    # The trace quotes the wishes too, so its text is encrypted as well (D-065), and the app
    # still shows it as written.
    trace = api.get(f"/plans/{plan_id}/trace", headers=alice).json()
    shown = " ".join(step["text"] or "" for step in trace)
    assert f"I'm away on {weekday(away)}" in shown and "no fragrance please" in shown
    steps = db.scalars(text_sql("SELECT text FROM plan_steps WHERE text IS NOT NULL")).all()
    assert steps and all(value.startswith("gAAAAA") for value in steps)
    assert not any("fragrance" in value or weekday(away) in value for value in steps)


def test_without_the_model_wishes_are_shown_as_not_used(
    api: TestClient, alice: dict, week: dict
) -> None:
    body = {"time_zone": "Europe/Paris", "wishes": "Keep weekends light"}
    plan_id = api.post("/plans", json=body, headers=alice).json()["id"]
    result = api.get(f"/plans/{plan_id}", headers=alice).json()
    assert result["wishes_read"] == {
        "understood": [],
        "unread": ["Keep weekends light"],
        "not_kept": [],
    }
    trace = api.get(f"/plans/{plan_id}/trace", headers=alice).json()
    assert any("Your wishes need the planning model" in (step["text"] or "") for step in trace)
