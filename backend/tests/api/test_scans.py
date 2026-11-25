import uuid
from datetime import UTC, datetime, timedelta

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Scan, User
from app.observability.timing import latency_window
from tests.images import (
    EXPECTED_WORDS,
    blank_png,
    encode,
    label_png,
    render_label,
    requires_tesseract,
    sideways_phone_jpeg,
)
from tests.ollama import FakeOllama


def upload(api: TestClient, headers: dict, data: bytes, content_type: str = "image/png"):
    return api.post("/scans", files={"image": ("label", data, content_type)}, headers=headers)


def scan_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Scan))


# --- photo scans -----------------------------------------------------------------------------


@requires_tesseract
def test_a_photo_scan_saves_the_ocr_text(api: TestClient, alice: dict, db: Session) -> None:
    response = upload(api, alice, label_png())

    assert response.status_code == 201
    scan = response.json()
    assert scan["input_method"] == "photo_ocr"
    # The autouse rule_based_cleanup fixture keeps tests off a real model.
    assert scan["cleanup_method"] == "splitter"
    assert scan["cleaned_ingredients"] == [e["name"] for e in scan["analysis"]["ingredients"]]
    assert scan["product_id"] is None
    for word in EXPECTED_WORDS:
        assert word in scan["raw_text"].lower()
    assert db.get(Scan, uuid.UUID(scan["id"])).raw_text == scan["raw_text"]
    assert api.get(f"/scans/{scan['id']}", headers=alice).json() == scan


@requires_tesseract
def test_a_sideways_phone_photo_is_read_correctly(api: TestClient, alice: dict) -> None:
    response = upload(api, alice, sideways_phone_jpeg(), "image/jpeg")

    assert response.status_code == 201
    assert "niacinamide" in response.json()["raw_text"].lower()


@requires_tesseract
def test_a_photo_scan_records_per_stage_latency(api: TestClient, alice: dict) -> None:
    upload(api, alice, label_png())

    summary = latency_window.summary()
    assert [summary[s]["count"] for s in ("preprocess", "ocr", "matching", "total")] == [1] * 4
    assert summary["llm_cleanup"]["count"] == 0


@requires_tesseract
def test_the_declared_content_type_is_ignored(api: TestClient, alice: dict) -> None:
    # A real PNG labelled as text still works: the bytes decide, not the header.
    assert upload(api, alice, label_png(), "text/plain").status_code == 201


NOT_IMAGES = {
    "plain text": b"Water, Glycerin",
    "empty file": b"",
    "GIF dressed up as a PNG": encode(render_label(), "GIF"),
}


@pytest.mark.parametrize("data", NOT_IMAGES.values(), ids=NOT_IMAGES.keys())
def test_non_images_are_415(api: TestClient, alice: dict, db: Session, data: bytes) -> None:
    assert upload(api, alice, data).status_code == 415
    assert scan_count(db) == 0


def test_an_upload_over_the_byte_limit_is_413(
    api: TestClient, alice: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 100)

    assert upload(api, alice, label_png()).status_code == 413


def test_an_image_over_the_pixel_limit_is_413(
    api: TestClient, alice: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_image_pixels", 1_000)

    response = upload(api, alice, encode(Image.new("L", (100, 100), 255)))

    assert response.status_code == 413


def test_a_request_without_a_file_is_422(api: TestClient, alice: dict) -> None:
    assert api.post("/scans", headers=alice).status_code == 422


@requires_tesseract
def test_a_photo_with_no_text_is_422_and_not_saved(
    api: TestClient, alice: dict, db: Session
) -> None:
    response = upload(api, alice, blank_png())

    assert response.status_code == 422
    assert "No text found" in response.json()["detail"]
    assert scan_count(db) == 0


def test_ocr_engine_missing_is_503_and_nothing_saved(
    api: TestClient, alice: dict, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "tesseract_cmd", "/nonexistent/tesseract")

    assert upload(api, alice, label_png()).status_code == 503
    assert scan_count(db) == 0


@requires_tesseract
def test_ocr_timeout_is_504(api: TestClient, alice: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ocr_timeout_seconds", 0.001)

    assert upload(api, alice, label_png()).status_code == 504


# --- typed scans -----------------------------------------------------------------------------


def test_a_typed_ingredient_list_is_saved_without_ocr(api: TestClient, alice: dict) -> None:
    response = api.post("/scans/text", json={"text": "  Water, Glycerin  "}, headers=alice)

    assert response.status_code == 201
    scan = response.json()
    assert scan["input_method"] == "typed"
    assert scan["raw_text"] == "Water, Glycerin"
    assert [entry["name"] for entry in scan["analysis"]["ingredients"]] == ["Water", "Glycerin"]
    assert latency_window.summary()["ocr"]["count"] == 0


INVALID_TYPED = {
    "blank": {"text": "   "},
    "over 10,000 characters": {"text": "x" * 10_001},
    "missing text": {},
    "unknown field": {"text": "Water", "language": "en"},
}


@pytest.mark.parametrize("body", INVALID_TYPED.values(), ids=INVALID_TYPED.keys())
def test_invalid_typed_scans_are_422(api: TestClient, alice: dict, body: dict) -> None:
    assert api.post("/scans/text", json=body, headers=alice).status_code == 422


# --- reading scans ---------------------------------------------------------------------------


def _add_scan(db: Session, email: str, text: str, minutes_ago: int) -> None:
    # Inserted directly with explicit times: inside one test transaction, Postgres's now()
    # is the same for every row, so creation order can't be observed through the API.
    user = db.scalar(select(User).where(User.email == email))
    db.add(
        Scan(
            user_id=user.id,
            input_method="typed",
            raw_text=text,
            created_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
        )
    )
    db.flush()


def test_list_is_newest_first_and_only_mine(
    api: TestClient, alice: dict, bob: dict, db: Session
) -> None:
    _add_scan(db, "alice@example.com", "oldest", minutes_ago=30)
    _add_scan(db, "alice@example.com", "newest", minutes_ago=1)
    _add_scan(db, "alice@example.com", "middle", minutes_ago=10)
    _add_scan(db, "bob@example.com", "bob's", minutes_ago=5)

    texts = [s["raw_text"] for s in api.get("/scans", headers=alice).json()]

    assert texts == ["newest", "middle", "oldest"]


def test_list_limit(api: TestClient, alice: dict, db: Session) -> None:
    for minutes in (1, 2, 3):
        _add_scan(db, "alice@example.com", f"scan {minutes}", minutes_ago=minutes)

    assert len(api.get("/scans?limit=2", headers=alice).json()) == 2
    assert api.get("/scans?limit=0", headers=alice).status_code == 422
    assert api.get("/scans?limit=101", headers=alice).status_code == 422


def test_another_users_scan_is_404(api: TestClient, alice: dict, bob: dict) -> None:
    bobs_scan = api.post("/scans/text", json={"text": "Water"}, headers=bob).json()

    assert api.get(f"/scans/{bobs_scan['id']}", headers=alice).status_code == 404


# --- the cleanup model (Phase 7) -------------------------------------------------------------


@requires_tesseract
def test_a_photo_scan_uses_the_model_and_stores_its_list(
    api: TestClient, alice: dict, fake_ollama: FakeOllama
) -> None:
    # The test label lists Water, Glycerin, Niacinamide, Sodium Hyaluronate and Retinol.
    # "AQUA" isn't on it, so the readability safeguard must drop it.
    fake_ollama.reply = '{"ingredients": ["Water", "Glycerin", "Niacinamide", "AQUA"]}'

    scan = upload(api, alice, label_png()).json()

    assert scan["cleanup_method"] == "model"
    assert scan["cleaned_ingredients"] == ["Water", "Glycerin", "Niacinamide"]
    assert [e["name"] for e in scan["analysis"]["ingredients"]] == scan["cleaned_ingredients"]
    assert fake_ollama.requests[0]["messages"][1]["content"] == scan["raw_text"]
    summary = latency_window.summary()
    for stage in ("preprocess", "ocr", "llm_cleanup", "llm_load", "llm_inference", "matching"):
        assert summary[stage]["count"] == 1, stage


@requires_tesseract
def test_reading_a_scan_reuses_the_stored_list(
    api: TestClient, alice: dict, fake_ollama: FakeOllama
) -> None:
    scan = upload(api, alice, label_png()).json()

    again = api.get(f"/scans/{scan['id']}", headers=alice).json()

    assert len(fake_ollama.requests) == 1  # not asked a second time
    assert again["analysis"]["ingredients"] == scan["analysis"]["ingredients"]


@requires_tesseract
def test_a_scan_still_works_when_the_model_is_down(
    api: TestClient, alice: dict, fake_ollama: FakeOllama
) -> None:
    fake_ollama.error = httpx.ConnectError("Ollama is not running")

    response = upload(api, alice, label_png())

    assert response.status_code == 201
    assert response.json()["cleanup_method"] == "splitter_fallback"
    assert response.json()["cleaned_ingredients"]


def test_a_typed_list_never_goes_to_the_model(
    api: TestClient, alice: dict, fake_ollama: FakeOllama
) -> None:
    scan = api.post("/scans/text", json={"text": "Water, Glycerin"}, headers=alice).json()

    assert scan["cleanup_method"] == "splitter"
    assert scan["cleaned_ingredients"] == ["Water", "Glycerin"]
    assert fake_ollama.requests == []
