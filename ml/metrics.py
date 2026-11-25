"""Scoring a predicted ingredient list against the correct one (DECISION_LOG.md D-034).

Three views, from strictest to the one the app cares about most:

- list exact: the whole list is right, in order, after normalizing spelling and spacing.
- entries: precision, recall and F1 over entries, counted as multisets (order ignored).
  Entries are compared after the matcher's normalize_name(), so "Aqua" equals "AQUA".
- ingredients: the same, but after both lists go through the API's matcher, comparing the
  CosIng ingredients they resolve to. This is what decides the flags a user sees: writing
  "Glycerine" for "Glycerin" costs an entry but not an ingredient.

Plus the reply-level numbers: how often the reply was valid JSON, and the "OCR ceiling":
the share of correct entries still readable in the OCR text, which no cleanup step can beat.
"""

from collections import Counter
from dataclasses import dataclass, field

from common import cosing_matcher

from app.ingredients.names import normalize_name
from app.ingredients.visibility import ingredients_visible


@dataclass
class Counts:
    true_positive: int = 0
    false_positive: int = 0
    false_negative: int = 0

    def add(self, predicted: list[str], gold: list[str]) -> None:
        predicted_counts, gold_counts = Counter(predicted), Counter(gold)
        overlap = sum((predicted_counts & gold_counts).values())
        self.true_positive += overlap
        self.false_positive += len(predicted) - overlap
        self.false_negative += len(gold) - overlap

    @property
    def precision(self) -> float:
        found = self.true_positive + self.false_positive
        return self.true_positive / found if found else 1.0

    @property
    def recall(self) -> float:
        expected = self.true_positive + self.false_negative
        return self.true_positive / expected if expected else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass
class Scores:
    examples: int = 0
    valid_replies: int = 0
    exact_lists: int = 0
    entries: Counts = field(default_factory=Counts)
    ingredients: Counts = field(default_factory=Counts)
    gold_entries: int = 0
    gold_entries_visible: int = 0

    def summary(self) -> dict[str, float]:
        n = self.examples or 1
        return {
            "examples": self.examples,
            "valid_reply_rate": self.valid_replies / n,
            "exact_list_rate": self.exact_lists / n,
            "entry_precision": self.entries.precision,
            "entry_recall": self.entries.recall,
            "entry_f1": self.entries.f1,
            "ingredient_precision": self.ingredients.precision,
            "ingredient_recall": self.ingredients.recall,
            "ingredient_f1": self.ingredients.f1,
            "ocr_ceiling": self.gold_entries_visible / (self.gold_entries or 1),
        }


def _normalized(entries: list[str]) -> list[str]:
    return [n for n in (normalize_name(e) for e in entries) if n]


def _resolved(entries: list[str]) -> list[str]:
    """The CosIng names the matcher finds; unmatched entries are left out."""
    return [m.inci_name for m in cosing_matcher().match_many(entries) if m is not None]


def score(scores: Scores, predicted: list[str] | None, gold: list[str], ocr_text: str) -> None:
    """Add one example. A reply that wasn't valid JSON counts as an empty prediction."""
    scores.examples += 1
    scores.valid_replies += predicted is not None
    predicted = predicted or []
    scores.exact_lists += _normalized(predicted) == _normalized(gold)
    scores.entries.add(_normalized(predicted), _normalized(gold))
    scores.ingredients.add(_resolved(predicted), _resolved(gold))
    scores.gold_entries += len(gold)
    scores.gold_entries_visible += sum(ingredients_visible(ocr_text, [entry]) for entry in gold)
