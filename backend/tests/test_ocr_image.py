import io
import struct
import zlib
from pathlib import Path

import pytest
from PIL import Image

from app.config import get_settings
from app.ocr.image import ImageTooLargeError, InvalidImageError, prepare_image
from tests.images import (
    encode,
    label_png,
    render_label,
    sideways_phone_jpeg,
    transparent_label_png,
)


def _decode(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png))


def test_output_is_a_grayscale_png_at_300_dpi() -> None:
    prepared = _decode(prepare_image(encode(render_label(mode="RGB", background="white"), "JPEG")))

    assert prepared.format == "PNG"
    assert prepared.mode == "L"
    assert prepared.info["dpi"] == pytest.approx((300, 300), abs=1)


def test_a_sideways_phone_photo_is_turned_upright() -> None:
    stored = Image.open(io.BytesIO(sideways_phone_jpeg()))
    assert stored.size == (220, 1400)  # tall, as stored

    prepared = _decode(prepare_image(sideways_phone_jpeg()))

    assert prepared.size == (1400, 220)  # wide, as the label reads


def test_a_transparent_background_becomes_white_not_black() -> None:
    prepared = _decode(prepare_image(transparent_label_png()))

    assert prepared.getpixel((0, 0)) == 255


def test_a_huge_photo_is_shrunk_keeping_its_shape() -> None:
    prepared = _decode(prepare_image(encode(Image.new("L", (6000, 150), 255))))

    assert prepared.size == (4000, 100)


def test_a_small_photo_is_not_enlarged() -> None:
    prepared = _decode(prepare_image(label_png()))

    assert prepared.size == (1400, 220)


REJECTED = {
    "empty file": b"",
    "plain text": b"Water, Glycerin, Niacinamide",
    "GIF, a format Pillow reads but we don't accept": encode(render_label(), "GIF"),
    "BMP": encode(render_label(), "BMP"),
    "TIFF": encode(render_label(), "TIFF"),
}


@pytest.mark.parametrize("data", REJECTED.values(), ids=REJECTED.keys())
def test_anything_but_jpeg_png_or_webp_is_rejected(data: bytes) -> None:
    with pytest.raises(InvalidImageError):
        prepare_image(data)


def test_webp_is_accepted() -> None:
    assert prepare_image(encode(render_label(), "WEBP"))


def test_a_truncated_jpeg_is_rejected() -> None:
    whole = encode(render_label(mode="RGB", background="white"), "JPEG")

    with pytest.raises(InvalidImageError):
        prepare_image(whole[: len(whole) // 2])


def test_too_many_pixels_is_rejected_before_decoding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_image_pixels", 1_000)

    with pytest.raises(ImageTooLargeError):
        prepare_image(encode(Image.new("L", (100, 100), 255)))


def _png_header_only(width: int, height: int) -> bytes:
    """A PNG that declares a size in its header but contains no pixel data at all."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(kind + payload).to_bytes(4, "big")
        return len(payload).to_bytes(4, "big") + kind + payload + crc

    # Width, height, 8-bit depth, grayscale, default compression, filter and interlace.
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IEND", b"")


def test_a_tiny_file_claiming_200_megapixels_is_rejected_without_decoding() -> None:
    # A decompression bomb: well under 100 bytes, but it claims 20,000 x 10,000 pixels.
    # Pillow's own guard trips on opening, before any memory is allocated for pixels.
    bomb = _png_header_only(20_000, 10_000)
    assert len(bomb) < 100

    with pytest.raises(ImageTooLargeError):
        prepare_image(bomb)


def test_pillow_imagemath_is_never_used() -> None:
    """CI skips CVE-2026-137940, a crash in Pillow's ImageMath divide and modulo, because
    DewBetter never calls ImageMath (docs/security.md, "Scanners"). This keeps that true."""
    backend = Path(__file__).resolve().parents[1]
    users = [
        path.relative_to(backend)
        for folder in ("app", "scripts")
        for path in (backend / folder).rglob("*.py")
        if "ImageMath" in path.read_text()
    ]
    assert users == []
