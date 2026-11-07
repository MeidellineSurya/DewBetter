"""Normalizing names and splitting label text: pure functions, no database."""

import pytest

from app.ingredients.names import name_candidates, normalize_name
from app.ingredients.splitter import split_ingredient_list

NORMALIZED = {
    "  Glycerin ": "GLYCERIN",
    "Retinol*": "RETINOL",
    "Benzoyl Peroxide 2.5%": "BENZOYL PEROXIDE",
    "Salicylic Acid (2 %)": "SALICYLIC ACID",
    "Beta- Caryophyllene": "BETA-CARYOPHYLLENE",  # CosIng's own spacing slip
    "Citrus Limon /Fucus Serratus Extract": "CITRUS LIMON/FUCUS SERRATUS EXTRACT",
    "Sodium  Hyaluronate": "SODIUM HYALURONATE",
    "Raphanus Sativus Sprout Powder": "RAPHANUS SATIVUS SPROUT POWDER",  # no-break space
    "C12–15 Alkyl Benzoate": "C12-15 ALKYL BENZOATE",  # en dash
    "‘Sodium Chloride": "SODIUM CHLORIDE",  # OCR noise at the edge of a line
    "Alcohol Denat.": "ALCOHOL DENAT",
    "1,2-Hexanediol": "1,2-HEXANEDIOL",
}


@pytest.mark.parametrize("raw, expected", NORMALIZED.items(), ids=NORMALIZED.keys())
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


def test_candidates_try_the_whole_entry_then_each_name() -> None:
    assert name_candidates("Aqua/Water/Eau") == ["AQUA/WATER/EAU", "AQUA", "WATER", "EAU"]
    assert name_candidates("Parfum (Fragrance)") == ["PARFUM (FRAGRANCE)", "PARFUM", "FRAGRANCE"]
    assert name_candidates("Glycerin") == ["GLYCERIN"]


# --- splitting -----------------------------------------------------------------------------

SPLITS = {
    "plain list": ("Water, Glycerin, Niacinamide.", ["Water", "Glycerin", "Niacinamide"]),
    "text before the heading is dropped": (
        "HYDRATING SERUM 30 ml\nIngredients: Aqua, Glycerin",
        ["Aqua", "Glycerin"],
    ),
    "drug-facts headings become separators": (
        "Active ingredient: Benzoyl Peroxide 2.5%\nInactive ingredients: Water, Carbomer",
        ["Benzoyl Peroxide 2.5%", "Water", "Carbomer"],
    ),
    "line breaks join, hyphenated breaks without a space": (
        "Ingredients: Sodium\nHyaluronate, PEG-\n100 Stearate",
        ["Sodium Hyaluronate", "PEG-100 Stearate"],
    ),
    "a comma between digits is part of the name": (
        "Water, 1,2-Hexanediol, Glycerin",
        ["Water", "1,2-Hexanediol", "Glycerin"],
    ),
    "a comma inside brackets is part of the name": (
        "Bis-HPMA Poly(1,4-Butanediol)/IPDI Copolymer, Water",
        ["Bis-HPMA Poly(1,4-Butanediol)/IPDI Copolymer", "Water"],
    ),
    "semicolons and bullets separate": (
        "Water; Glycerin • Squalane",
        ["Water", "Glycerin", "Squalane"],
    ),
    "a bracketed may-contain list is unwrapped": (
        "Mica, Talc. [+/- CI 77891, CI 77491]",
        ["Mica", "Talc", "CI 77891", "CI 77491"],
    ),
    "may contain in words": (
        "Mica (may contain: CI 77891, CI 77491)",
        ["Mica", "CI 77891", "CI 77491"],
    ),
    "empty entries are dropped": ("Water,, Glycerin,", ["Water", "Glycerin"]),
    "nothing but a heading": ("Ingredients:", []),
}


@pytest.mark.parametrize("text, expected", SPLITS.values(), ids=SPLITS.keys())
def test_split_ingredient_list(text: str, expected: list[str]) -> None:
    assert split_ingredient_list(text) == expected


def test_a_run_on_list_is_capped_at_150_entries() -> None:
    assert len(split_ingredient_list(", ".join(f"Item {n}" for n in range(400)))) == 150
