"""Is an ingredient name actually readable in a piece of OCR text?

Used in two places, with the same rule:
- ml/prepare_data.py drops training examples whose answer contains an ingredient the noisy
  input lost, so the model is never taught to invent one (DECISION_LOG.md D-032).
- The scan pipeline drops entries the cleanup model returns that aren't readable in the OCR
  text, a guard against the inventions it still occasionally makes (D-037).

The rule: at least half of the name's 3-letter sequences (letters and digits only, case and
spacing ignored) appear somewhere in the text. One or two OCR errors keep a name above that; a
name cut off, or never there, falls below it.
"""

import re

MIN_VISIBLE_COVERAGE = 0.5


def _trigrams(text: str) -> set[str]:
    letters = re.sub(r"[^A-Z0-9]", "", text.upper())
    return {letters[i : i + 3] for i in range(len(letters) - 2)}


def ingredients_visible(text: str, ingredients: list[str]) -> bool:
    """True if every ingredient is readable in the text, allowing for a few OCR errors."""
    available = _trigrams(text)
    for ingredient in ingredients:
        grams = _trigrams(ingredient)
        if grams and len(grams & available) / len(grams) < MIN_VISIBLE_COVERAGE:
            return False
    return True
