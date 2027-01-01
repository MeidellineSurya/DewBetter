"""The demo's one job: a label photo or a pasted list in, the flags and their sources out.

Everything is the app's own code, reused and never copied (DECISION_LOG.md D-071):
- A photo is read by prepare_image and extract_text (Tesseract). clean_ocr_text turns the text
  into a list with the fine-tuned model, or with the rule-based splitter if the model fails,
  times out or is turned off.
- A pasted list is split by the splitter first. The names, from either, go to match_names and
  then check_entries: check_names in two steps, so the page can also show how each name
  matched. They need no user: the profile is whatever the visitor picked, used for this
  answer only.

The model reads one photo at a time (ModelTurn). A photo that can't have it within a few seconds
is read by the splitter, and the answer says so. Nothing here is stored or logged.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingredients import cleanup
from app.ingredients.cleanup import Cleanup
from app.ingredients.flags import Entry
from app.ingredients.list_end import tidy_for_splitter
from app.ingredients.splitter import split_ingredient_list
from app.mcp_server.checks import CheckError, check_entries, match_names
from app.models.choices import CleanupMethod, MatchMethod, SkinConcern, SkinType
from app.ocr.image import prepare_image
from app.ocr.tesseract import extract_text

# How long a photo waits for the model while another photo has it.
MODEL_WAIT_SECONDS = 5.0

# Why the splitter read the label, in words for the page and the bot. The keys are
# clean_ocr_text's fallback reasons, plus the demo's own.
WHY_SPLITTER = {
    "pasted": "You pasted a list, so the rule-based splitter read it. No model is needed.",
    "busy": "The model was reading another photo, so the rule-based splitter read this one.",
    "timeout": "The model took too long, so the rule-based splitter read the label.",
    # Any failed request: the model stopped, or it refused the request.
    "unavailable": "The model couldn't answer just now, so the rule-based splitter read it.",
    "too_long": "The model's answer ran on too long, so the rule-based splitter read the label.",
    "invalid_reply": "The model's answer couldn't be used, so the rule-based splitter read it.",
    # OCR_CLEANUP=splitter: the free 1 GB server runs no model at all (D-073).
    "off": "This server runs without the model, so the rule-based splitter read the label.",
}


class NoTextFound(Exception):
    """Tesseract found no text in the photo."""


class NoIngredientsFound(Exception):
    """The text holds no ingredient list."""


@dataclass(frozen=True)
class Profile:
    """The visitor's skin profile, for one answer. Never stored."""

    sensitive: bool = False
    skin_type: SkinType | None = None
    concerns: tuple[SkinConcern, ...] = ()


@dataclass(frozen=True)
class LabelName:
    """One name as read from the label, and what it was matched to."""

    on_label: str
    inci_name: str | None  # None: not in the database, so not checked
    # Matched by spelling alone, as an OCR misread would be: the page asks "Read as X?",
    # the same as the app does.
    guess: bool


@dataclass(frozen=True)
class Answer:
    read_by: str  # "model" or "splitter"
    why_splitter: str | None  # why the splitter read it; None when the model did
    check: dict[str, Any]  # what check_entries found: the same as check_names
    label: list[LabelName]  # every name read, in label order
    seconds: float  # the whole check, for the page and for measuring the server


class ModelTurn:
    """One model call at a time. On the server's two CPU cores, two photos at once would each
    take twice as long, and both could miss the model's timeout."""

    def __init__(self) -> None:
        self._lock = Lock()

    @contextmanager
    def taken(self, wait_seconds: float) -> Iterator[bool]:
        """Yields True if this call has the model, False if it waited and didn't get it."""
        got_it = self._lock.acquire(timeout=wait_seconds)
        try:
            yield got_it
        finally:
            if got_it:
                self._lock.release()


model_turn = ModelTurn()


def check_text(db: Session, text: str, profile: Profile) -> Answer:
    """A pasted list: the splitter reads it, then the check. Raises NoIngredientsFound."""
    started = time.perf_counter()
    found, label = _check(db, split_ingredient_list(text), profile)
    return Answer("splitter", WHY_SPLITTER["pasted"], found, label, time.perf_counter() - started)


def check_photo(db: Session, photo: bytes, profile: Profile) -> Answer:
    """A label photo: OCR, the model or the splitter, then the check. Raises the OCR stage's
    errors (InvalidImageError, ImageTooLargeError and the Ocr*Errors), NoTextFound and
    NoIngredientsFound."""
    started = time.perf_counter()
    ocr_text = extract_text(prepare_image(photo))
    if not ocr_text:
        raise NoTextFound
    read = _read_list(ocr_text)
    found, label = _check(db, read.ingredients, profile)
    if read.method == CleanupMethod.MODEL:
        return Answer("model", None, found, label, time.perf_counter() - started)
    why = read.fallback_reason or "off"
    return Answer("splitter", WHY_SPLITTER[why], found, label, time.perf_counter() - started)


def _check(
    db: Session, names: list[str], profile: Profile
) -> tuple[dict[str, Any], list[LabelName]]:
    """check_names, in its two steps. Raises NoIngredientsFound."""
    try:
        entries = match_names(db, names)
    except CheckError as error:
        raise NoIngredientsFound from error
    return check_entries(db, entries, **_profile_arguments(profile)), _label(entries)


def _label(entries: list[Entry]) -> list[LabelName]:
    return [
        LabelName(
            on_label=entry.name,
            inci_name=entry.match.inci_name if entry.match else None,
            guess=entry.match is not None and entry.match.method == MatchMethod.FUZZY,
        )
        for entry in entries
    ]


def _read_list(ocr_text: str) -> Cleanup:
    """The list in a photo's text: the model when it's free, otherwise the splitter."""
    if get_settings().ocr_cleanup == "splitter":
        # The splitter, with no model to wait for. The text is tidied first: a full stop
        # between two names becomes a comma, and the text after the list is dropped (D-074).
        return cleanup.clean_ocr_text(tidy_for_splitter(ocr_text))
    with model_turn.taken(MODEL_WAIT_SECONDS) as got_it:
        if got_it:
            return cleanup.clean_ocr_text(ocr_text)
    return Cleanup(
        split_ingredient_list(ocr_text), CleanupMethod.SPLITTER_FALLBACK, fallback_reason="busy"
    )


def _profile_arguments(profile: Profile) -> dict[str, Any]:
    return {
        "sensitive": profile.sensitive,
        "skin_type": profile.skin_type,
        "concerns": profile.concerns,
    }
