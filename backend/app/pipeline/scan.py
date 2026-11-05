"""Scan pipeline: photo -> prepared image -> OCR text, with each stage timed.

Built so far:
    preprocess   Phase 4  validate, orient, grayscale and shrink the photo (app/ocr/image.py)
    ocr          Phase 4  Tesseract (app/ocr/tesseract.py)

Still to come, slotting in after OCR:
    matching     Phase 5  deterministic matching against the curated ingredient database
    llm_cleanup  Phase 7  fine-tuned Qwen2.5-0.5B turns noisy OCR text into an ingredient list

Only stages that exist are run and timed. Timing an empty placeholder would put near-zero
samples into /metrics/latency and make an unbuilt stage look fast.
"""

from dataclasses import dataclass

from app.observability.timing import time_stage
from app.ocr.image import prepare_image
from app.ocr.tesseract import extract_text


@dataclass
class PhotoScanResult:
    raw_text: str


def run_photo_pipeline(image_bytes: bytes) -> PhotoScanResult:
    """Raises the errors of each stage: InvalidImageError, ImageTooLargeError,
    OcrUnavailableError, OcrTimeoutError, OcrFailedError."""
    with time_stage("total"):
        with time_stage("preprocess"):
            prepared = prepare_image(image_bytes)
        with time_stage("ocr"):
            raw_text = extract_text(prepared)
    return PhotoScanResult(raw_text=raw_text)
