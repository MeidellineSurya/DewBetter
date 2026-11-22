"""The OCR-cleanup model's input and output format (DECISION_LOG.md D-031).

The model reads noisy OCR text from a label and returns the ingredient list as JSON:
    {"ingredients": ["Aqua", "Glycerin", "Niacinamide"]}

Training (ml/) and serving (Phase 7) must use exactly the same prompt, so this module is the
single source of truth. It has no dependencies beyond the standard library, so the Colab
training bundle can copy it as it is.

The model only reads and cleans the list. It never decides what an ingredient *is*: the
deterministic matcher does that (D-027), so a model mistake can't silently become a match.
"""

import json
import re

SYSTEM_PROMPT = (
    "You read OCR text from a cosmetic product label and extract its ingredient list. "
    'Reply with JSON only, in the form {"ingredients": ["...", "..."]}. '
    "List every ingredient in label order, as written on the label, correcting obvious OCR "
    "errors in ingredient names. Leave out everything that is not an ingredient: headings, "
    "claims, directions, warnings, sizes, batch codes and addresses. Never add an ingredient "
    'that is not in the text. If the text has no ingredient list, reply {"ingredients": []}.'
)

# Longer OCR text is cut, so one huge photo can't make the prompt unbounded. A long label
# list is about 1,500 characters.
MAX_INPUT_CHARS = 3000


def build_messages(ocr_text: str) -> list[dict[str, str]]:
    """The chat messages for one label, ready for a chat template."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": ocr_text[:MAX_INPUT_CHARS]},
    ]


def format_target(ingredients: list[str]) -> str:
    """The exact reply the model is trained to give."""
    return json.dumps({"ingredients": ingredients}, ensure_ascii=False)


_FIRST_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def parse_reply(reply: str) -> list[str] | None:
    """The ingredient list from a model reply, or None if the reply isn't valid.

    Forgiving about what surrounds the JSON (a small model sometimes adds a sentence or a
    code fence), strict about the JSON itself: it must be an object whose "ingredients" is a
    list of strings. Blank entries are dropped and surrounding spaces trimmed.
    """
    found = _FIRST_OBJECT.search(reply)
    if found is None:
        return None
    try:
        data = json.loads(found.group(0))
    except json.JSONDecodeError:
        return None
    ingredients = data.get("ingredients") if isinstance(data, dict) else None
    if not isinstance(ingredients, list) or not all(isinstance(i, str) for i in ingredients):
        return None
    return [i.strip() for i in ingredients if i.strip()]
