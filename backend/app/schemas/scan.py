import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.models.choices import CleanupMethod, ScanInputMethod
from app.schemas.analysis import AnalysisOut
from app.schemas.common import StrictInput

# Generous for one label: long ingredient lists run to about 1,500 characters.
MAX_TYPED_TEXT = 10_000


class TypedScanIn(StrictInput):
    """An ingredient list typed or pasted by the user instead of photographed."""

    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TYPED_TEXT)
    ]


class ScanOut(BaseModel):
    id: uuid.UUID
    input_method: ScanInputMethod
    # Tesseract's output for a photo, or the typed text, exactly as received.
    raw_text: str
    # The ingredient list taken from raw_text, by the cleanup model or the rule-based
    # splitter; null only for scans saved before Phase 7.
    cleaned_ingredients: list[str] | None
    # model, splitter (typed lists), or splitter_fallback (the model failed).
    cleanup_method: CleanupMethod | None
    product_id: uuid.UUID | None
    created_at: datetime


class ScanWithAnalysisOut(ScanOut):
    """A single scan: returned when one is created or read by ID."""

    analysis: AnalysisOut
