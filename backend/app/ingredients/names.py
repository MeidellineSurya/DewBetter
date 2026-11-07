"""Normalizing ingredient names so a label entry and a database name can be compared.

The same normalize_name() is applied to both sides, the CosIng names when the index is built
and the label entries when they are matched. So it only has to make spelling variants
identical; it never has to produce the "official" form.
"""

import re
import unicodedata

# Typographic dashes and apostrophes that OCR and copy-paste produce.
_DASHES = re.compile(r"[‐-―−]")
_APOSTROPHES = re.compile(r"[‘’ʼ`]")
# Spaces next to a slash or hyphen. CosIng itself is inconsistent here: "BETA- CARYOPHYLLENE",
# "CITRUS LIMON /FUCUS SERRATUS EXTRACT".
_SPACE_AROUND_JOINERS = re.compile(r"\s*([/-])\s*")
# Label decoration that is never part of an INCI name: organic or "natural origin" markers
# such as "*" or "†", and a concentration such as "2%" or "(0.5 %)".
_MARKERS = re.compile(r"[*†‡§¹²³]+")
_PERCENTAGE = re.compile(r"\(?\s*\d+(?:[.,]\d+)?\s*%\s*\)?")
# Stripped from both ends only. Quote marks, ">" and "|" are frequent OCR noise at the edge
# of a line; brackets are kept, because some INCI names start with "(" or "[".
_EDGE_PUNCTUATION = " .,;:'\"|>"


def normalize_name(raw: str) -> str:
    """Upper case, single spaces, and none of the label decoration listed above.

    >>> normalize_name("  Retinol*  (0.3%) ")
    'RETINOL'
    >>> normalize_name("Beta- Caryophyllene")
    'BETA-CARYOPHYLLENE'
    """
    text = unicodedata.normalize("NFKC", raw)  # also turns non-breaking spaces into spaces
    text = _DASHES.sub("-", text)
    text = _APOSTROPHES.sub("'", text)
    text = _MARKERS.sub("", text)
    text = _PERCENTAGE.sub(" ", text)
    text = " ".join(text.split()).upper()
    text = _SPACE_AROUND_JOINERS.sub(r"\1", text)
    return text.strip(_EDGE_PUNCTUATION)


def name_candidates(raw: str) -> list[str]:
    """Normalized forms of one label entry to look up, most literal first.

    Labels often give one ingredient under several names: "Aqua/Water/Eau",
    "Water (Aqua)", "Parfum (Fragrance)". The whole entry is tried first, because slashes
    and brackets are also part of many real INCI names, such as
    "PYRUS MALUS (APPLE) PEEL POWDER". Then each part on its own.

    >>> name_candidates("Water (Aqua)")
    ['WATER (AQUA)', 'WATER', 'AQUA']
    >>> name_candidates("Aqua/Water/Eau")
    ['AQUA/WATER/EAU', 'AQUA', 'WATER', 'EAU']
    """
    whole = normalize_name(raw)
    candidates = [whole]
    bracketed = re.fullmatch(r"(.+?)\s*\((.+)\)", whole)
    if bracketed:
        candidates += [bracketed.group(1), bracketed.group(2)]
    elif "/" in whole:
        candidates += whole.split("/")
    # Drop empties and repeats, keeping the order.
    return [c for c in dict.fromkeys(c.strip(_EDGE_PUNCTUATION) for c in candidates) if c]
