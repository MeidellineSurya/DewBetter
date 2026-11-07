"""The matcher on a small hand-built index: no database. Real-data behaviour is covered by
tests/test_ingredient_import.py and the API tests; accuracy by scripts/evaluate_matching.py."""

import uuid

import pytest

from app.ingredients.matcher import IndexedIngredient, IngredientMatcher, levenshtein
from app.models.choices import MatchMethod


def ingredient(name: str, *aliases: str) -> IndexedIngredient:
    return IndexedIngredient(uuid.uuid5(uuid.NAMESPACE_OID, name), name, aliases)


INDEX = [
    ingredient("AQUA", "WATER"),
    ingredient("GLYCERIN", "glycerol"),
    ingredient("NIACINAMIDE", "nicotinamide"),
    ingredient("METHYLPARABEN"),
    ingredient("ETHYLPARABEN"),
    ingredient("PARFUM", "FRAGRANCE"),
    ingredient("RETINOIC ACID", "TRETINOIN"),
    ingredient("LACTOBACILLUS"),
    ingredient("LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRATE"),
    ingredient("PYRUS MALUS PEEL POWDER", "PYRUS MALUS (APPLE) PEEL POWDER"),
    ingredient("CI 77891", "TITANIUM DIOXIDE"),
    ingredient("TITANIUM DIOXIDE"),
    ingredient("OIL"),
]


@pytest.fixture(scope="module")
def matcher() -> IngredientMatcher:
    return IngredientMatcher(INDEX, fuzzy_threshold=0.75)


def matched(matcher: IngredientMatcher, raw: str) -> tuple[str, MatchMethod] | None:
    match = matcher.match(raw)
    return (match.inci_name, match.method) if match else None


EXACT = {
    "Glycerin": "GLYCERIN",
    "  niacinamide ": "NIACINAMIDE",
    "Aqua/Water/Eau": "AQUA",  # one of the slash-separated names
    "Parfum (Fragrance)": "PARFUM",
    "Retinoic Acid 0.025%": "RETINOIC ACID",
}


@pytest.mark.parametrize("raw, expected", EXACT.items(), ids=EXACT.keys())
def test_exact_matches(matcher: IngredientMatcher, raw: str, expected: str) -> None:
    assert matched(matcher, raw) == (expected, MatchMethod.EXACT)


ALIASES = {
    "Fragrance": "PARFUM",
    "Tretinoin 0.05%": "RETINOIC ACID",
    "Glycerol": "GLYCERIN",
    "Pyrus Malus (Apple) Peel Powder": "PYRUS MALUS PEEL POWDER",
}


@pytest.mark.parametrize("raw, expected", ALIASES.items(), ids=ALIASES.keys())
def test_alias_matches(matcher: IngredientMatcher, raw: str, expected: str) -> None:
    assert matched(matcher, raw) == (expected, MatchMethod.ALIAS)


def test_an_inci_name_beats_another_ingredients_alias(matcher: IngredientMatcher) -> None:
    # TITANIUM DIOXIDE is CI 77891's INCI USA name, but also an INCI name in its own right.
    assert matched(matcher, "Titanium Dioxide") == ("TITANIUM DIOXIDE", MatchMethod.EXACT)


OCR_MISREADS = {
    "GLYCERlN": "GLYCERIN",  # lower-case L for I
    "Niacinarnide": "NIACINAMIDE",  # rn for m
    "Methylparaben,": "METHYLPARABEN",  # exact after normalizing, as a control
    "Parfun": "PARFUM",
    "Lactobacillus/Panax Ginseng Root Ferment Filtrat": (
        "LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRATE"
    ),
}


@pytest.mark.parametrize("raw, expected", OCR_MISREADS.items(), ids=OCR_MISREADS.keys())
def test_ocr_misreads_match_fuzzily(matcher: IngredientMatcher, raw: str, expected: str) -> None:
    assert matcher.match(raw).inci_name == expected


def test_a_fuzzy_match_reports_its_edit_similarity(matcher: IngredientMatcher) -> None:
    match = matcher.match("GLYCERXN")

    assert match.method == MatchMethod.FUZZY
    assert match.score == pytest.approx(1 - 1 / 8)  # one character of eight changed
    assert match.matched_name == "GLYCERIN"


def test_an_ocr_lookalike_breaks_a_tie() -> None:
    # "RETIN0L" is one plain edit from both; 0 for O is the likelier OCR mistake.
    matcher = IngredientMatcher([ingredient("RETINAL"), ingredient("RETINOL")], 0.75)

    assert matcher.match("Retin0l").inci_name == "RETINOL"


def test_the_whole_entry_is_tried_before_its_parts(matcher: IngredientMatcher) -> None:
    # Misspelled, the whole name still fuzzy-matches; it must not exact-match the part
    # "LACTOBACILLUS", which is a different ingredient.
    match = matcher.match("LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRAT")

    assert match.inci_name == "LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRATE"


UNMATCHED = {
    "not an ingredient": "Made in France",
    "a free-from claim": "Fragrance Free",
    "a hyphenated claim": "Paraben-free",
    "too different": "Glyxxxxxx",
    "too short to guess": "Oi1",
    "empty after normalizing": " * ",
}


@pytest.mark.parametrize("raw", UNMATCHED.values(), ids=UNMATCHED.keys())
def test_entries_that_must_stay_unmatched(matcher: IngredientMatcher, raw: str) -> None:
    assert matcher.match(raw) is None


def test_the_threshold_decides(matcher: IngredientMatcher) -> None:
    strict = IngredientMatcher(INDEX, fuzzy_threshold=0.95)

    assert matcher.match("GLYCERlN") is not None
    assert strict.match("GLYCERlN") is None
    assert strict.match("Glycerin") is not None  # exact matches don't depend on it


def test_an_alias_claimed_by_two_ingredients_is_dropped() -> None:
    matcher = IngredientMatcher(
        [ingredient("FIRST", "SHARED NAME"), ingredient("SECOND", "SHARED NAME")],
        fuzzy_threshold=0.99,
    )

    assert matcher.ambiguous_alias_count == 1
    assert matcher.match("Shared Name") is None


def test_match_many_keeps_label_order(matcher: IngredientMatcher) -> None:
    names = ["Water", "Made in France", "GLYCERlN", "Fragrance"]

    results = [m.inci_name if m else None for m in matcher.match_many(names)]

    assert results == ["AQUA", None, "GLYCERIN", "PARFUM"]


def test_an_empty_index_matches_nothing() -> None:
    assert IngredientMatcher([], fuzzy_threshold=0.75).match_many(["Water"]) == [None]


LEVENSHTEIN = {
    ("", ""): 0,
    ("ABC", ""): 3,
    ("GLYCERIN", "GLYCERIN"): 0,
    ("GLYCERXN", "GLYCERIN"): 1,  # substitution
    ("GLYCERLN", "GLYCERIN"): 0.5,  # L for I is an OCR lookalike
    ("GLYCRIN", "GLYCERIN"): 1,  # insertion
    ("NIACINARNIDE", "NIACINAMIDE"): 2,  # "rn" for "m": substitute and delete
    ("KITTEN", "SITTING"): 3,  # the textbook example
    ("RETIN0L", "RETINOL"): 0.5,  # an OCR lookalike costs half
    ("RETIN0L", "RETINAL"): 1,
    ("G1YCER1N", "GLYCERIN"): 1,  # two lookalikes
}


@pytest.mark.parametrize("pair, distance", LEVENSHTEIN.items(), ids=map(str, LEVENSHTEIN))
def test_levenshtein(pair: tuple[str, str], distance: int) -> None:
    assert levenshtein(*pair) == distance
    assert levenshtein(*reversed(pair)) == distance
