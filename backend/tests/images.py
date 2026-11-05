"""Test images, generated on the fly: label-like text drawn with Pillow's built-in font.

These are clean renders, far easier than real photos. They prove the pipeline works end to
end, not that OCR is accurate on real labels. That evaluation is Phase 6 and 7's job.
"""

import io
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.config import get_settings

LABEL_TEXT = "INGREDIENTS: Water, Glycerin, Niacinamide,\nSodium Hyaluronate, Retinol."
EXPECTED_WORDS = ["water", "glycerin", "niacinamide", "retinol"]

EXIF_ORIENTATION_TAG = 0x0112
# "Rotate 90 degrees clockwise to display": what a phone writes for a portrait shot taken
# with the sensor sideways.
ROTATE_90_CLOCKWISE = 6

requires_tesseract = pytest.mark.skipif(
    shutil.which(get_settings().tesseract_cmd) is None,
    reason="Tesseract is not installed (macOS: brew install tesseract)",
)


def render_label(text: str = LABEL_TEXT, mode: str = "L", background=255, ink=0) -> Image.Image:
    font = ImageFont.load_default(size=40)
    image = Image.new(mode, (1400, 220), background)
    ImageDraw.Draw(image).multiline_text((40, 40), text, fill=ink, font=font, spacing=20)
    return image


def encode(image: Image.Image, fmt: str = "PNG", **save_args) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **save_args)
    return buffer.getvalue()


def label_png() -> bytes:
    return encode(render_label())


def sideways_phone_jpeg() -> bytes:
    """A JPEG stored sideways with an EXIF tag saying how to turn it upright."""
    stored = render_label().rotate(90, expand=True)  # Pillow rotates counterclockwise
    exif = Image.Exif()
    exif[EXIF_ORIENTATION_TAG] = ROTATE_90_CLOCKWISE
    return encode(stored, "JPEG", quality=95, exif=exif)


def transparent_label_png() -> bytes:
    """Black text on a fully transparent background, like a screenshot or cut-out."""
    return encode(render_label(mode="RGBA", background=(0, 0, 0, 0), ink=(0, 0, 0, 255)))


def blank_png() -> bytes:
    return encode(Image.new("L", (800, 600), 255))
