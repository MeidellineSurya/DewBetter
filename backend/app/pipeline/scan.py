"""Scan pipeline: photo -> prepared image -> OCR text -> ingredient list -> analysis.

Stages, each timed separately (app/observability/timing.py):
    preprocess   Phase 4  validate, orient, grayscale and shrink the photo (app/ocr/image.py)
    ocr          Phase 4  Tesseract (app/ocr/tesseract.py)
    matching     Phase 5  split the text into entries, match them to the ingredient database,
                          and work out personalized flags and never-together findings
                          (app/ingredients/)
    total        the whole photo pipeline, end to end

Still to come:
    llm_cleanup  Phase 7  fine-tuned Qwen2.5-0.5B turns noisy OCR text into an ingredient
                          list, replacing the rule-based splitter between ocr and matching

Only stages that exist are run and timed: timing an empty placeholder would put near-zero
samples into /metrics/latency and make an unbuilt stage look fast. Typed lists skip OCR
and are not counted in "total", which describes photo scans only.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ingredients.analysis import Analysis, analyze
from app.ingredients.splitter import split_ingredient_list
from app.models import User
from app.observability.timing import time_stage
from app.ocr.image import prepare_image
from app.ocr.tesseract import extract_text


@dataclass
class ScanResult:
    raw_text: str
    # None when OCR found no text: there is nothing to analyse.
    analysis: Analysis | None


def _analyze_text(db: Session, user: User, text: str) -> Analysis:
    with time_stage("matching"):
        return analyze(db, user, split_ingredient_list(text))


def run_photo_pipeline(db: Session, user: User, image_bytes: bytes) -> ScanResult:
    """Raises the errors of each stage: InvalidImageError, ImageTooLargeError,
    OcrUnavailableError, OcrTimeoutError, OcrFailedError."""
    with time_stage("total"):
        with time_stage("preprocess"):
            prepared = prepare_image(image_bytes)
        with time_stage("ocr"):
            raw_text = extract_text(prepared)
        if not raw_text:
            return ScanResult(raw_text="", analysis=None)
        return ScanResult(raw_text=raw_text, analysis=_analyze_text(db, user, raw_text))


def run_text_pipeline(db: Session, user: User, text: str) -> ScanResult:
    """A typed or pasted ingredient list: no image, so no OCR."""
    return ScanResult(raw_text=text, analysis=_analyze_text(db, user, text))


def reanalyze(db: Session, user: User, raw_text: str) -> Analysis:
    """Analyse a saved scan again, against the user's current profile and products.
    Not timed: it isn't a scan."""
    return analyze(db, user, split_ingredient_list(raw_text))
