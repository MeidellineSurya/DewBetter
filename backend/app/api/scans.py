"""Submitting ingredient lists: a label photo run through OCR, or typed text.

Only the text is stored, never the photo (DECISION_LOG.md D-015). The analysis (matches,
personalized flags, never-together findings) isn't stored either: it is worked out again
whenever a single scan is read, so it always reflects the user's current profile and
products (D-030).
"""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select

from app.api.errors import not_found
from app.auth.dependencies import CurrentUser, DbSession
from app.config import get_settings
from app.ingredients.analysis import Analysis
from app.models import Scan
from app.models.choices import ScanInputMethod
from app.ocr.image import ImageTooLargeError, InvalidImageError
from app.ocr.tesseract import OcrTimeoutError, OcrUnavailableError
from app.pipeline.scan import reanalyze, run_photo_pipeline, run_text_pipeline
from app.schemas.analysis import AnalysisOut
from app.schemas.scan import ScanOut, ScanWithAnalysisOut, TypedScanIn
from app.security import rate_limit

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/scans", tags=["scans"])


def _to_out(scan: Scan) -> ScanOut:
    return ScanOut(
        id=scan.id,
        input_method=scan.input_method,
        raw_text=scan.raw_text,
        cleaned_ingredients=scan.cleaned_ingredients,
        cleanup_method=scan.cleanup_method,
        product_id=scan.product_id,
        created_at=scan.created_at,
    )


def _with_analysis(scan: Scan, analysis: Analysis) -> ScanWithAnalysisOut:
    return ScanWithAnalysisOut(**_to_out(scan).model_dump(), analysis=AnalysisOut.of(analysis))


def _error(code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit.per_user(rate_limit.PHOTO_SCAN)],
)
def scan_photo(
    image: Annotated[UploadFile, File(description="A JPEG, PNG or WebP photo of the label")],
    user: CurrentUser,
    db: DbSession,
) -> ScanWithAnalysisOut:
    """Run OCR on a label photo, save the raw text, and return it with its analysis.

    Errors: 413 file or image too large, 415 not a JPEG, PNG or WebP image, 422 no text
    found, 503 OCR engine unavailable, 504 OCR took too long.
    """
    max_bytes = get_settings().max_upload_bytes
    # Read one byte past the limit: if it arrives, the file is too big.
    data = image.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise _error(413, f"Photo is larger than {max_bytes // (1024 * 1024)} MB")

    try:
        result = run_photo_pipeline(db, user, data)
    except InvalidImageError:
        raise _error(415, "Upload a JPEG, PNG or WebP photo") from None
    except ImageTooLargeError:
        raise _error(413, "Photo has too many pixels") from None
    except OcrUnavailableError:
        logger.exception("OCR engine unavailable")
        raise _error(503, "Text recognition is unavailable right now") from None
    except OcrTimeoutError:
        raise _error(
            504, "Text recognition took too long; try a smaller or clearer photo"
        ) from None
    # OcrFailedError is deliberately not caught: it means a bug or a broken install, so it
    # surfaces as a 500 with a full traceback in the logs.

    if not result.raw_text:
        # Nothing worth saving. Usually a blurry, dark or distant photo.
        raise _error(422, "No text found; try a closer, sharper photo of the ingredient list")

    scan = Scan(
        user_id=user.id,
        input_method=ScanInputMethod.PHOTO_OCR,
        raw_text=result.raw_text,
        cleaned_ingredients=result.cleanup.ingredients,
        cleanup_method=result.cleanup.method,
    )
    db.add(scan)
    db.commit()
    db.refresh(scan)
    return _with_analysis(scan, result.analysis)


@router.post(
    "/text",
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit.per_user(rate_limit.TYPED_SCAN)],
)
def scan_typed_text(body: TypedScanIn, user: CurrentUser, db: DbSession) -> ScanWithAnalysisOut:
    """Save an ingredient list the user typed or pasted, and return it with its analysis.
    No OCR runs."""
    result = run_text_pipeline(db, user, body.text)
    scan = Scan(
        user_id=user.id,
        input_method=ScanInputMethod.TYPED,
        raw_text=body.text,
        cleaned_ingredients=result.cleanup.ingredients,
        cleanup_method=result.cleanup.method,
    )
    db.add(scan)
    db.commit()
    db.refresh(scan)
    return _with_analysis(scan, result.analysis)


@router.get("")
def list_scans(
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ScanOut]:
    """The user's most recent scans, newest first, without analysis (read one scan for it)."""
    scans = db.scalars(
        select(Scan)
        .where(Scan.user_id == user.id)
        .order_by(Scan.created_at.desc(), Scan.id)
        .limit(limit)
    )
    return [_to_out(scan) for scan in scans]


@router.get("/{scan_id}")
def get_scan(scan_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ScanWithAnalysisOut:
    """The scan, analysed again against the user's current profile and products."""
    scan = db.scalar(select(Scan).where(Scan.id == scan_id, Scan.user_id == user.id))
    if scan is None:
        raise not_found("Scan")
    return _with_analysis(scan, reanalyze(db, user, scan))
