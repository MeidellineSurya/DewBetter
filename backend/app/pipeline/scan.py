"""STUB scan pipeline: image -> OCR -> LLM cleanup -> ingredient matching.

Every stage body below is a placeholder that returns empty data. The timing wrappers are real,
so the instrumentation points are fixed now and later phases only replace stage bodies:

    run_ocr            Phase 4  Tesseract
    match_ingredients  Phase 5  deterministic matching engine (will also take the skin profile)
    clean_with_llm     Phase 7  fine-tuned Qwen2.5-0.5B

No endpoint calls this yet. POST /scan arrives in Phase 4.
"""

from dataclasses import dataclass, field

from app.observability.timing import time_stage


@dataclass
class ScanResult:
    raw_text: str
    ingredients: list[str]
    flags: list[str] = field(default_factory=list)


def run_ocr(image_bytes: bytes) -> str:
    # STUB (Phase 4): Tesseract extracts raw text from the label photo.
    return ""


def clean_with_llm(raw_text: str) -> list[str]:
    # STUB (Phase 7): fine-tuned model turns noisy OCR text into a clean ingredient list.
    return []


def match_ingredients(ingredients: list[str]) -> list[str]:
    # STUB (Phase 5): deterministic matching against the curated ingredient database.
    return []


def run_scan_pipeline(image_bytes: bytes) -> ScanResult:
    with time_stage("total"):
        with time_stage("ocr"):
            raw_text = run_ocr(image_bytes)
        with time_stage("llm_cleanup"):
            ingredients = clean_with_llm(raw_text)
        with time_stage("matching"):
            flags = match_ingredients(ingredients)
    return ScanResult(raw_text=raw_text, ingredients=ingredients, flags=flags)
