"""Turning a clean ingredient list into realistic noisy OCR text (DECISION_LOG.md D-032).

Two ways, both seeded so a run can be repeated exactly:

1. render_label() + real OCR (prepare_data.py runs it): the list is laid out as a label with
   packaging text around it, drawn as an image in one of several fonts, degraded (blur,
   low resolution, JPEG compression, a slight tilt, speckles), and read back by Tesseract
   through the same code the API uses. The mistakes are Tesseract's own.
2. add_typos(): character-level OCR-style errors applied straight to the text. Cheaper, and
   it reaches error patterns the renderer rarely produces.

compose_label() decides the label text both start from: an optional heading, packaging
lines before and after the list, and a separator style. Packaging lines are generic phrases
written for this project, with no brand names.
"""

import io
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HEADINGS = [
    "",
    "INGREDIENTS:",
    "Ingredients:",
    "INGREDIENTS / INGRÉDIENTS:",
    "Ingredients/Ingrédients:",
    "Ingredients (INCI):",
    "INGREDIENTS:\n",
]
BEFORE_LIST = [
    "For external use only.",
    "Apply to clean, dry skin morning and evening.",
    "50 ml e 1.7 fl. oz.",
    "Dermatologically tested.",
    "Avoid contact with eyes. If contact occurs, rinse thoroughly with water.",
    "Hydrating face cream for normal to dry skin",
    "Gentle daily cleanser",
    "Massage onto damp skin, then rinse.",
    "Store below 25°C.",
    "Net wt. 30 g",
]
AFTER_LIST = [
    "Made in France",
    "Made in the EU",
    "Batch: 2B45 EXP 03/2027",
    "LOT 41207",
    "Keep out of reach of children.",
    "Recyclable packaging",
    "PAO 12M",
    "Distributed by a cosmetics company, 10 Example Street, 75000 Paris.",
    "Not tested on animals.",
    "Discontinue use if irritation occurs.",
]
SEPARATORS = [", "] * 8 + [",", "; ", " • ", " - "]

# Fonts on a typical Mac. Missing ones are skipped, and Pillow's built-in font is always
# available, so this also runs elsewhere. The images are only intermediates, never shared.
FONT_FILES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Avenir Next Condensed.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Narrow.ttf",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/System/Library/Fonts/Supplemental/Futura.ttc",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Verdana.ttf",
]
AVAILABLE_FONTS = [path for path in FONT_FILES if Path(path).exists()]


def compose_label(ingredients: list[str], rng: random.Random) -> str:
    """The text printed on the label: the list, with what typically surrounds it."""
    separator = rng.choice(SEPARATORS)
    body = separator.join(ingredients) + rng.choice([".", "", ""])
    heading = rng.choice(HEADINGS)
    parts = rng.sample(BEFORE_LIST, rng.choice([0, 0, 1, 2]))
    parts.append(
        f"{heading} {body}".strip() if heading and not heading.endswith("\n") else heading + body
    )
    parts += rng.sample(AFTER_LIST, rng.choice([0, 1, 1, 2]))
    return "\n".join(parts)


def compose_non_label(rng: random.Random) -> str:
    """Packaging text with no ingredient list, e.g. a photo of the wrong side of a box."""
    return "\n".join(rng.sample(BEFORE_LIST + AFTER_LIST, rng.randint(2, 5)))


def _wrap(text: str, font: ImageFont.ImageFont, width_px: int) -> list[str]:
    """Break text into lines no wider than width_px, at spaces, keeping existing breaks."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            candidate = f"{line} {word}".strip()
            if line and font.getlength(candidate) > width_px:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return lines


def render_label(text: str, rng: random.Random) -> tuple[bytes, str]:
    """A degraded JPEG photo of the text, and a short description of how it was degraded."""
    size = rng.randint(16, 30)
    font_path = rng.choice(AVAILABLE_FONTS) if AVAILABLE_FONTS else None
    font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size=size)
    width_px = rng.randint(28, 60) * size // 2  # about 28 to 60 characters per line
    lines = _wrap(text, font, width_px)
    line_height = int(size * rng.uniform(1.15, 1.5))
    margin = size
    image = Image.new(
        "L", (width_px + 2 * margin, line_height * len(lines) + 2 * margin), rng.randint(215, 255)
    )
    draw = ImageDraw.Draw(image)
    ink = rng.randint(0, 70)
    for index, line in enumerate(lines):
        draw.text((margin, margin + index * line_height), line, fill=ink, font=font)

    blur = rng.choice([0, 0.4, 0.7, 1.0, 1.3])
    scale = rng.choice([1.0, 1.0, 0.8, 0.65, 0.5])
    angle = rng.uniform(-2.0, 2.0)
    quality = rng.choice([90, 60, 40, 25])
    image = image.rotate(angle, expand=True, fillcolor=255, resample=Image.BICUBIC)
    if scale != 1.0:
        image = image.resize(
            (max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.BILINEAR
        )
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    pixels = image.load()
    for _ in range(image.width * image.height // rng.choice([400, 1500, 10**9])):
        pixels[rng.randrange(image.width), rng.randrange(image.height)] = rng.randint(0, 255)

    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    font_name = Path(font_path).stem if font_path else "pillow-default"
    description = (
        f"{font_name} {size}px, blur {blur}, scale {scale}, tilt {angle:.1f}, jpeg {quality}"
    )
    return buffer.getvalue(), description


# Characters OCR commonly confuses, both ways, plus pairs of letters read as one.
_CONFUSIONS = {
    "O": "0Q",
    "0": "O",
    "I": "1l|",
    "l": "1I|t",
    "1": "Il",
    "S": "5",
    "5": "S",
    "B": "8",
    "8": "B",
    "e": "c",
    "c": "e",
    "a": "o",
    "o": "a",
    "u": "v",
    "n": "h",
    "h": "n",
    "i": "l",
    "f": "t",
    "t": "f",
    "E": "F",
    "C": "G",
    "G": "C",
}
_MULTI = [("rn", "m"), ("m", "rn"), ("cl", "d"), ("d", "cl"), ("vv", "w"), ("li", "h")]


def add_typos(text: str, rng: random.Random, rate: float) -> str:
    """Corrupt about `rate` of the characters with OCR-style mistakes."""
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if rng.random() >= rate:
            out.append(char)
            index += 1
            continue
        roll = rng.random()
        pair = next((p for p in _MULTI if text.startswith(p[0], index)), None)
        if pair and roll < 0.2:
            out.append(pair[1])
            index += len(pair[0])
            continue
        if char in _CONFUSIONS and roll < 0.7:
            out.append(rng.choice(_CONFUSIONS[char]))
        elif roll < 0.8:
            pass  # dropped
        elif roll < 0.9:
            out.append(char + rng.choice("abcdefghijklmnopqrstuvwxyz.,'"))  # an extra mark
        elif char == " ":
            pass  # two words run together
        else:
            out.append(char + " ")  # a word broken in two
        index += 1
    return "".join(out)
