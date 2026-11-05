"""Validate an uploaded photo and prepare it for Tesseract (DECISION_LOG.md D-023)."""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings

# Only these decoders are ever run on uploads. Pillow can read dozens of formats, and every
# extra decoder is extra attack surface for a file a stranger sent us.
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")

# Phone photos carry no meaningful DPI. Without one, Tesseract guesses 70 and warns, which
# skews its layout analysis. 300 is the conventional scanning resolution it's tuned for.
OCR_DPI = 300


class InvalidImageError(Exception):
    """Not a decodable JPEG, PNG or WebP image."""


class ImageTooLargeError(Exception):
    """The image has more pixels than we are willing to decode."""


def prepare_image(data: bytes) -> bytes:
    """Return a grayscale PNG of the upload, upright and at most ocr_max_side_px on its
    longest side. Raises InvalidImageError or ImageTooLargeError.

    Steps:
    1. Open with only the allowed decoders. This reads just the header, not the pixels.
    2. Check the pixel count before decoding, so a tiny file that expands to gigabytes
       (a "decompression bomb") is rejected cheaply.
    3. Apply the EXIF orientation tag. Phones often store a sideways photo plus a tag saying
       "rotate me"; Tesseract ignores the tag and would read sideways text.
    4. Flatten transparency onto white, so transparent areas don't turn black.
    5. Convert to grayscale. Color doesn't help Tesseract, and one channel is a third the work.
    6. Shrink very large photos. Text stays well above the size Tesseract needs.
    """
    settings = get_settings()
    try:
        image = Image.open(io.BytesIO(data), formats=ALLOWED_FORMATS)
    except UnidentifiedImageError as error:
        raise InvalidImageError("Not a JPEG, PNG or WebP image") from error
    except Image.DecompressionBombError as error:
        raise ImageTooLargeError(str(error)) from error

    with image:
        if image.width * image.height > settings.max_image_pixels:
            raise ImageTooLargeError(
                f"{image.width}x{image.height} is more than {settings.max_image_pixels:,} pixels"
            )
        try:
            prepared = ImageOps.exif_transpose(image)
            prepared = _flatten_transparency(prepared)
            prepared = prepared.convert("L")
            # thumbnail() only ever shrinks, and keeps the aspect ratio.
            prepared.thumbnail((settings.ocr_max_side_px, settings.ocr_max_side_px))
        except OSError as error:
            # Raised for truncated or corrupt pixel data once decoding actually starts.
            raise InvalidImageError("The image data is corrupt or incomplete") from error

    output = io.BytesIO()
    prepared.save(output, format="PNG", dpi=(OCR_DPI, OCR_DPI))
    return output.getvalue()


def _flatten_transparency(image: Image.Image) -> Image.Image:
    has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
    if not has_alpha:
        return image
    rgba = image.convert("RGBA")
    white = Image.new("RGBA", rgba.size, "white")
    return Image.alpha_composite(white, rgba)
