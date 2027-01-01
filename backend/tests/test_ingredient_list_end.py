"""Where a label's ingredient list ends, for the splitter on a server without the model
(DECISION_LOG.md D-074). Pure functions, no database."""

from app.ingredients.list_end import tidy_for_splitter
from app.ingredients.splitter import split_ingredient_list

# The end of a real label as Tesseract read it (a vitamin C serum, 2026-12-31): the list's
# last names after a full stop, then footnotes, a slogan and an address in blocks of their own.
SERUM_ENDING = """INGREDIENTS/INGREDIENTS:

Aqua/Water/Eau, Propanediol, Triethyl
Citrate, Benzyl Acetate, Ethyl Acetate. Citral’, Limonene’,
Linalool”

“Vitamin C

*Camu Camu Extract —
*Naturally occurring in essential oils & natural materials
as defined by ISO/Existe naturellement dans les

You clean up nice.
Thank you for recycling me.

Made in USA of global ingredients
Dist. by Beautycounter

Santa Monica, CA 90401
Beautycounter.com"""


def entries(text: str) -> list[str]:
    return split_ingredient_list(tidy_for_splitter(text))


def test_the_text_after_the_list_is_dropped() -> None:
    assert entries(SERUM_ENDING)[-3:] == ["Citral’", "Limonene’", "Linalool”"]
    assert not any("Beautycounter" in entry for entry in entries(SERUM_ENDING))


def test_a_full_stop_between_two_names_separates_them() -> None:
    assert "Ethyl Acetate" in entries(SERUM_ENDING)
    assert "Citral’" in entries(SERUM_ENDING)


def test_a_full_stop_at_the_end_of_the_list_does_not_join_it_to_the_next_block() -> None:
    text = "Ingredients: Aqua, Glycerin, Tocopherol.\n\nMade in France"
    assert entries(text) == ["Aqua", "Glycerin", "Tocopherol"]


def test_full_stops_in_the_text_after_the_list_do_not_make_it_read_like_a_list() -> None:
    text = (
        "Ingredients: Aqua, Glycerin, Tocopherol\n\n"
        "Made in Germany. Distributed by Example Company. Visit Example Online."
    )
    assert entries(text) == ["Aqua", "Glycerin", "Tocopherol"]


def test_short_abbreviations_keep_their_full_stop() -> None:
    text = "Ingredients: Aqua, Tocopherol (Vit. E), C.I. 77891, Glycerin"
    assert entries(text) == ["Aqua", "Tocopherol (Vit. E)", "C.I. 77891", "Glycerin"]


def test_a_list_tesseract_broke_into_blocks_is_kept_whole() -> None:
    """A block with no commas in the middle of the list, as Tesseract makes from a cut line."""
    text = (
        "INGREDIENTS: AQUA, SODIUM LAURETH SULFATE\n\n"
        "DISODIUM COCOAMPHODIACETATE\n\n"
        "GLYCERYL COCOATE, PARFUM, CITRIC ACID, SODIUM CHLORIDE"
    )
    assert entries(text)[-3:] == ["PARFUM", "CITRIC ACID", "SODIUM CHLORIDE"]


def test_a_block_after_a_trailing_comma_stays_in_the_list() -> None:
    text = "Ingredients: Aqua, Glycerin, Phenoxyethanol,\n\nParfum\n\nMade in France"
    assert entries(text) == ["Aqua", "Glycerin", "Phenoxyethanol", "Parfum"]


def test_a_later_ingredients_heading_keeps_its_list() -> None:
    text = (
        "Active ingredients: Zinc Oxide 20%\n\n"
        "Warnings: For external use only\n\n"
        "Inactive ingredients: Aqua, Glycerin, Dimethicone\n\n"
        "Questions? Call us"
    )
    assert entries(text)[-3:] == ["Aqua", "Glycerin", "Dimethicone"]


def test_text_with_no_block_that_reads_like_a_list_is_left_as_it_is() -> None:
    text = "Aqua\n\nMade in France"
    assert tidy_for_splitter(text) == text


def test_a_heading_marks_a_one_name_list() -> None:
    assert entries("Ingredients: Aqua\n\nMade in France") == ["Aqua"]
