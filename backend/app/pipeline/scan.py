"""Scan pipeline: photo -> prepared image -> OCR text -> ingredient list -> analysis.

Stages, each timed separately (app/observability/timing.py):
    preprocess     validate, orient, grayscale and shrink the photo (app/ocr/image.py)
    ocr            Tesseract (app/ocr/tesseract.py)
    llm_cleanup    the fine-tuned model, served by Ollama, turns the OCR text into the
                   ingredient list, with safeguards and a fallback (app/ingredients/cleanup.py).
                   Within it, llm_load and llm_inference are Ollama's own timings.
    matching       match the list to the ingredient database, then work out personalized flags
                   and never-together findings (app/ingredients/)
    total          the whole photo pipeline, end to end

Only stages that run are timed: an empty placeholder would put near-zero samples into
/metrics/latency and make the stage look fast. So llm_cleanup is timed only when the model is
in use (setting ocr_cleanup = "model"). Typed lists skip OCR and the model, since a person
typed them, and are not counted in "total", which describes photo scans only.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingredients.analysis import Analysis, analyze
from app.ingredients.cleanup import Cleanup, clean_ocr_text
from app.ingredients.splitter import split_ingredient_list
from app.models import Scan, User
from app.models.choices import CleanupMethod
from app.observability.timing import time_stage
from app.ocr.image import prepare_image
from app.ocr.tesseract import extract_text


@dataclass
class ScanResult:
    raw_text: str
    # Both None when OCR found no text: there is nothing to clean or analyse.
    cleanup: Cleanup | None
    analysis: Analysis | None


def _clean(raw_text: str) -> Cleanup:
    if get_settings().ocr_cleanup == "model":
        with time_stage("llm_cleanup"):
            return clean_ocr_text(raw_text)
    return clean_ocr_text(raw_text)  # the splitter; quick, so not a timed stage


def _analyze(db: Session, user: User, ingredients: list[str]) -> Analysis:
    with time_stage("matching"):
        return analyze(db, user, ingredients)


def run_photo_pipeline(db: Session, user: User, image_bytes: bytes) -> ScanResult:
    """Raises the errors of each stage: InvalidImageError, ImageTooLargeError,
    OcrUnavailableError, OcrTimeoutError, OcrFailedError. The cleanup step never raises: it
    falls back to the rule-based splitter."""
    with time_stage("total"):
        with time_stage("preprocess"):
            prepared = prepare_image(image_bytes)
        with time_stage("ocr"):
            raw_text = extract_text(prepared)
        if not raw_text:
            return ScanResult(raw_text="", cleanup=None, analysis=None)
        cleanup = _clean(raw_text)
        return ScanResult(raw_text, cleanup, _analyze(db, user, cleanup.ingredients))


def run_text_pipeline(db: Session, user: User, text: str) -> ScanResult:
    """A typed or pasted ingredient list: no image, so no OCR, and no model."""
    cleanup = Cleanup(split_ingredient_list(text), CleanupMethod.SPLITTER)
    return ScanResult(text, cleanup, _analyze(db, user, cleanup.ingredients))


def reanalyze(db: Session, user: User, scan: Scan) -> Analysis:
    """Analyse a saved scan again, against the user's current profile and products. Uses the
    stored list, so the model is never called twice for one photo. Not timed: it isn't a scan."""
    ingredients = scan.cleaned_ingredients
    if ingredients is None:  # saved before Phase 7
        ingredients = split_ingredient_list(scan.raw_text)
    return analyze(db, user, ingredients)
