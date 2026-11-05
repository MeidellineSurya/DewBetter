"""Run the Tesseract command-line tool on a prepared image (DECISION_LOG.md D-022).

The image goes in on stdin and the text comes back on stdout, so no temporary files are
written. The command is a list of arguments, never a shell string, so nothing in it can be
interpreted by a shell.
"""

import subprocess

from app.config import get_settings
from app.ocr.image import OCR_DPI


class OcrUnavailableError(Exception):
    """Tesseract isn't installed, or isn't where the settings say."""


class OcrTimeoutError(Exception):
    """Tesseract took longer than ocr_timeout_seconds and was stopped."""


class OcrFailedError(Exception):
    """Tesseract ran but exited with an error."""


def extract_text(png: bytes) -> str:
    """Return the text Tesseract finds in a PNG, with surrounding whitespace removed."""
    settings = get_settings()
    command = [
        settings.tesseract_cmd,
        "stdin",
        "stdout",
        "-l",
        settings.ocr_language,
        "--psm",
        str(settings.ocr_page_segmentation_mode),
        "--dpi",
        str(OCR_DPI),
    ]
    try:
        completed = subprocess.run(
            command,
            input=png,
            capture_output=True,
            timeout=settings.ocr_timeout_seconds,
            check=False,
        )
    except FileNotFoundError as error:
        raise OcrUnavailableError(f"Tesseract not found at {settings.tesseract_cmd!r}") from error
    except subprocess.TimeoutExpired as error:
        # subprocess.run has already killed the process at this point.
        raise OcrTimeoutError(
            f"Tesseract took longer than {settings.ocr_timeout_seconds} s"
        ) from error

    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        raise OcrFailedError(f"Tesseract exited with {completed.returncode}: {stderr}")
    return completed.stdout.decode("utf-8", errors="replace").strip()
