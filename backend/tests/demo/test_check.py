"""The demo's check: a photo or a pasted list in, the flags out, saying who read it (D-071).

Uses the real CosIng sample and rules.toml (the ingredient_db fixture), the real Tesseract on
rendered labels, and a fake Ollama (the fake_ollama fixture).
"""

import threading
import time

import httpx2 as httpx
import pytest
from sqlalchemy.orm import Session

from app.config import get_settings
from app.demo import check
from app.demo.check import (
    LabelName,
    NoIngredientsFound,
    NoTextFound,
    Profile,
    check_photo,
    check_text,
)
from app.mcp_server.checks import check_ingredients, check_names
from app.models.choices import SkinType
from app.ocr.image import InvalidImageError
from tests.images import blank_png, label_png, requires_tesseract
from tests.ollama import FakeOllama

pytestmark = pytest.mark.usefixtures("ingredient_db")

TONER = "Aqua, Glycolic Acid, Parfum, Linalool"
SENSITIVE_DRY = Profile(sensitive=True, skin_type=SkinType.DRY)


def test_a_pasted_list_is_read_by_the_splitter_and_checked(db: Session) -> None:
    answer = check_text(db, TONER, SENSITIVE_DRY)
    assert answer.read_by == "splitter"
    assert answer.why_splitter == check.WHY_SPLITTER["pasted"]
    assert answer.check == check_ingredients(db, TONER, sensitive=True, skin_type=SkinType.DRY)
    assert answer.check["flags"]


def test_the_answer_lists_every_name_in_label_order_and_marks_the_guesses(db: Session) -> None:
    answer = check_text(db, "Aqua, GLYCERlN, Moonpetal Oil, Parfum", Profile())
    assert answer.label == [
        LabelName("Aqua", "AQUA", guess=False),
        LabelName("GLYCERlN", "GLYCERIN", guess=True),  # an OCR-style misread
        LabelName("Moonpetal Oil", None, guess=False),
        LabelName("Parfum", "PARFUM", guess=False),
    ]


def test_a_pasted_list_with_no_ingredients_is_refused(db: Session) -> None:
    with pytest.raises(NoIngredientsFound):
        check_text(db, "Ingredients:", Profile())


@requires_tesseract
def test_a_photo_is_read_by_the_model(db: Session, fake_ollama: FakeOllama) -> None:
    # Names on the rendered label: the app drops model entries it can't read in the photo.
    fake_ollama.reply = '{"ingredients": ["WATER", "GLYCERIN", "NIACINAMIDE", "RETINOL"]}'
    answer = check_photo(db, label_png(), SENSITIVE_DRY)
    assert answer.read_by == "model"
    assert answer.why_splitter is None
    names = ["WATER", "GLYCERIN", "NIACINAMIDE", "RETINOL"]
    assert answer.check == check_names(db, names, sensitive=True, skin_type=SkinType.DRY)


@requires_tesseract
@pytest.mark.parametrize(
    ("error", "why"),
    [
        (httpx.ConnectError("refused"), "unavailable"),
        (httpx.ReadTimeout("slow"), "timeout"),
    ],
)
def test_when_the_model_fails_the_splitter_reads_the_photo(
    db: Session, fake_ollama: FakeOllama, error: Exception, why: str
) -> None:
    fake_ollama.error = error
    answer = check_photo(db, label_png(), Profile())
    assert answer.read_by == "splitter"
    assert answer.why_splitter == check.WHY_SPLITTER[why]
    assert answer.check["recognised"]


@requires_tesseract
def test_on_a_server_without_the_model_the_splitter_reads_the_photo_and_says_why(
    db: Session, fake_ollama: FakeOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OCR_CLEANUP=splitter, as on the free 1 GB server (D-073): no model call at all."""
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "splitter")
    answer = check_photo(db, label_png(), Profile())
    assert answer.read_by == "splitter"
    assert answer.why_splitter == (
        "This server runs without the model, so the rule-based splitter read the label."
    )
    assert not fake_ollama.requests
    assert answer.check["recognised"]


def test_on_a_server_without_the_model_the_text_after_the_list_is_left_out(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real label's ending, as Tesseract read it: the list's last names after a full stop,
    then a footnote and the maker's address (D-074)."""
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "splitter")
    ocr_text = (
        "INGREDIENTS: Aqua, Glycerin, Ethyl Acetate. Citral, Limonene,\nLinalool\n\n"
        "*Naturally occurring in essential oils\n\nMade in USA\nDist. by Beautycounter\n\n"
        "Santa Monica, CA 90401"
    )
    monkeypatch.setattr(check, "extract_text", lambda png: ocr_text)
    answer = check_photo(db, label_png(), Profile())
    assert [name.on_label for name in answer.label] == [
        "Aqua",
        "Glycerin",
        "Ethyl Acetate",
        "Citral",
        "Limonene",
        "Linalool",
    ]


@requires_tesseract
def test_while_the_model_is_busy_the_splitter_reads_the_photo(
    db: Session, fake_ollama: FakeOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check, "MODEL_WAIT_SECONDS", 0.05)
    with check.model_turn.taken(wait_seconds=0) as got_it:  # another photo has the model
        assert got_it
        answer = check_photo(db, label_png(), Profile())
    assert answer.read_by == "splitter"
    assert answer.why_splitter == check.WHY_SPLITTER["busy"]
    assert fake_ollama.requests == []


@requires_tesseract
def test_the_model_reads_one_photo_at_a_time(
    db: Session, fake_ollama: FakeOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    running, most = 0, 0
    counting = threading.Lock()
    answer_slowly = fake_ollama.handle

    def slow(request: httpx.Request) -> httpx.Response:
        nonlocal running, most
        with counting:
            running += 1
            most = max(most, running)
        time.sleep(0.2)
        with counting:
            running -= 1
        return answer_slowly(request)

    monkeypatch.setattr(check.cleanup, "transport", httpx.MockTransport(slow))
    photo = label_png()
    readers = []
    threads = [
        threading.Thread(target=lambda: readers.append(check_photo(db, photo, Profile()).read_by))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == 1
    assert readers == ["model", "model"]  # the second waited its turn, within MODEL_WAIT_SECONDS


@requires_tesseract
def test_a_photo_with_no_text_is_refused(db: Session) -> None:
    with pytest.raises(NoTextFound):
        check_photo(db, blank_png(), Profile())


@requires_tesseract
def test_a_photo_whose_list_is_empty_is_refused(db: Session, fake_ollama: FakeOllama) -> None:
    fake_ollama.reply = '{"ingredients": []}'
    with pytest.raises(NoIngredientsFound):
        check_photo(db, label_png(), Profile())


def test_a_file_that_isnt_an_image_is_refused(db: Session) -> None:
    with pytest.raises(InvalidImageError):
        check_photo(db, b"not an image", Profile())
