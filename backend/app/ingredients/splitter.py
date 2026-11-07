"""Cutting a label's text into ingredient entries (DECISION_LOG.md D-028).

A deliberately simple, rule-based splitter. Phase 7 puts a small language model in front
of it to clean up OCR text; until then these rules handle the common cases:

- Text before the first "Ingredients:" is dropped (brand names, marketing copy). Later
  headings such as "Inactive ingredients:" become separators.
- Line breaks are joined. A line ending in a hyphen joins without a space, so
  "PEG-\\n100 Stearate" becomes "PEG-100 Stearate".
- Entries are separated by commas, semicolons and bullets, but not commas inside brackets
  or between digits, which are part of names like "1,2-Hexanediol".
- "May contain" markers (+/-) and unbalanced brackets around such lists are removed.

What it can't do: tell a stray non-ingredient line ("Made in France") from an ingredient.
Those come out as entries, and the matcher leaves them unmatched.
"""

import re

from app.schemas.product import MAX_INGREDIENTS

_HEADING = re.compile(r"\b(?:(?:active|inactive|other)\s+)?ingr[eé]dients?\s*:", re.IGNORECASE)
_MAY_CONTAIN = re.compile(r"\+\s*/\s*-|±|\bmay\s+contain\b:?", re.IGNORECASE)
# A bracketed "may contain" list, "[+/- CI 77891, CI 77491]": its contents are ordinary
# entries, so the brackets are removed before splitting.
_MAY_CONTAIN_LIST = re.compile(
    r"[\[(]\s*(?:\+\s*/\s*-|±|may\s+contain\b:?)\s*([^\])]*)[\])]", re.IGNORECASE
)
_SEPARATORS = ",;•·"
_OPENING, _CLOSING = "([{", ")]}"


def _join_lines(text: str) -> str:
    text = re.sub(r"-\s*\n\s*", "-", text)  # a hyphen at a line end continues the word
    return re.sub(r"\s*\n\s*", " ", text)


def _split_top_level(text: str) -> list[str]:
    """Split on separators that are outside brackets and not a comma between digits."""
    entries, current, depth = [], [], 0
    for index, char in enumerate(text):
        if char in _OPENING:
            depth += 1
        elif char in _CLOSING:
            depth = max(depth - 1, 0)
        between_digits = (
            char == ","
            and 0 < index < len(text) - 1
            and text[index - 1].isdigit()
            and text[index + 1].isdigit()
        )
        if char in _SEPARATORS and depth == 0 and not between_digits:
            entries.append("".join(current))
            current = []
        else:
            current.append(char)
    entries.append("".join(current))
    return entries


def _clean(entry: str) -> str:
    entry = _MAY_CONTAIN.sub(" ", entry)
    entry = " ".join(entry.split()).strip(" .:")
    # A bracket left open or closed by a "may contain" list: "[CI 77891" or "CI 77491]".
    if entry.count("[") != entry.count("]"):
        entry = entry.replace("[", "").replace("]", "")
    if entry.count("(") != entry.count(")"):
        entry = entry.strip("()")
    return entry.strip(" .:")


def split_ingredient_list(text: str) -> list[str]:
    """Ingredient entries in label order, as written (not normalized). At most 150."""
    headings = list(_HEADING.finditer(text))
    if headings:
        text = text[headings[0].end() :]
        text = _HEADING.sub(",", text)
    text = _MAY_CONTAIN_LIST.sub(r", \1", _join_lines(text))
    entries = [_clean(entry) for entry in _split_top_level(text)]
    return [entry for entry in entries if entry][:MAX_INGREDIENTS]
