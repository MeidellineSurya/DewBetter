"""The MCP server's checks as plain functions, without MCP (DECISION_LOG.md D-064).

Uses the real CosIng sample and rules.toml (the ingredient_db fixture). Flag titles, sources
and rule wording are read from rules.toml, so these tests follow the rules rather than
repeating them.
"""

import json
import re
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.ingredients.rules import get_rules
from app.mcp_server.checks import (
    CheckError,
    check_entries,
    check_ingredients,
    check_names,
    check_pair,
    lookup_ingredient,
    match_names,
)
from app.models.choices import MatchMethod, SkinConcern, SkinType

pytestmark = pytest.mark.usefixtures("ingredient_db")

TONER = "Ingredients: Aqua, Glycolic Acid, Parfum, Linalool, Made in France"
FLAG_RULES = {rule.code: rule for rule in get_rules().flags}
TITLES = {code: rule.title for code, rule in FLAG_RULES.items()}
LOOKUP_KEYS = {
    "inci_name",
    "in_cosing",
    "other_names",
    "functions",
    "added_by_dewbetter",
    "groups",
    "flags_for_you",
    "pairing_rules",
}
# What only DewBetter's own code needs: database IDs, rule codes, match scores and methods.
INTERNAL_KEYS = {"id", "ingredient_id", "code", "key", "score", "method", "other_product"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def flag_titled(result: dict, code: str) -> dict:
    return next(flag for flag in result["flags"] if flag["title"] == TITLES[code])


def source_urls(code: str) -> set[str]:
    rules = get_rules()
    return {rules.sources[source].url for source in FLAG_RULES[code].sources}


def keys_and_strings(value: Any) -> tuple[set[str], list[str]]:
    """Every dict key and every string anywhere inside a result."""
    if isinstance(value, dict):
        keys, strings = set(value), []
        for item in value.values():
            more_keys, more_strings = keys_and_strings(item)
            keys |= more_keys
            strings += more_strings
        return keys, strings
    if isinstance(value, list):
        keys, strings = set(), []
        for item in value:
            more_keys, more_strings = keys_and_strings(item)
            keys |= more_keys
            strings += more_strings
        return keys, strings
    return set(), [value] if isinstance(value, str) else []


# --- check_ingredients -----------------------------------------------------------------------


def test_fragrance_is_flagged_for_sensitive_skin_with_its_sources(db: Session) -> None:
    result = check_ingredients(db, TONER, sensitive=True)

    assert result["recognised"] == [
        {"on_label": "Aqua", "inci_name": "AQUA"},
        {"on_label": "Glycolic Acid", "inci_name": "GLYCOLIC ACID"},
        {"on_label": "Parfum", "inci_name": "PARFUM"},
        {"on_label": "Linalool", "inci_name": "LINALOOL"},
    ]
    assert result["unrecognised"] == ["Made in France"]
    # Cautions before information, each in rules.toml order.
    assert [flag["title"] for flag in result["flags"]] == [
        TITLES["exfoliant_choose_mild"],
        TITLES["fragrance_sensitive_skin"],
        TITLES["sun_sensitivity"],
    ]
    fragrance = flag_titled(result, "fragrance_sensitive_skin")
    assert fragrance["severity"] == "caution"
    assert fragrance["ingredients"] == ["Parfum", "Linalool"]
    assert {source["url"] for source in fragrance["sources"]} == source_urls(
        "fragrance_sensitive_skin"
    )
    assert all(source["title"] for source in fragrance["sources"])
    assert fragrance["shown_because"]["sensitive"] is True


def test_without_sensitive_skin_only_the_flag_for_everyone_applies(db: Session) -> None:
    result = check_ingredients(db, TONER)

    assert [flag["title"] for flag in result["flags"]] == [TITLES["sun_sensitivity"]]
    assert result["flags"][0]["shown_because"]["everyone"] is True


def test_skin_type_and_concerns_say_why_a_flag_is_shown(db: Session) -> None:
    result = check_ingredients(
        db,
        "Glycolic Acid",
        skin_type=SkinType.DRY,
        concerns=[SkinConcern.ACNE, SkinConcern.REDNESS],
    )

    mild = flag_titled(result, "exfoliant_choose_mild")
    assert mild["shown_because"] == {
        "everyone": False,
        "avoid_list": False,
        "sensitive": False,
        "skin_type": "dry",
        "concerns": ["acne"],  # redness isn't in this flag's audience
    }


def test_an_avoided_ingredient_is_a_warning_under_any_of_its_names(db: Session) -> None:
    result = check_ingredients(db, TONER, avoid=["Fragrance", "Unicorn Tears"])

    [warning] = [flag for flag in result["flags"] if flag["severity"] == "warning"]
    assert result["flags"][0] == warning  # warnings come first
    assert warning["title"] == "Contains Fragrance, which you avoid"
    assert warning["ingredients"] == ["Parfum"]  # Fragrance is another name for PARFUM
    assert warning["sources"] == []  # the person's own choice, not a cited rule
    assert warning["shown_because"]["avoid_list"] is True


def test_a_retinoid_and_an_exfoliating_acid_in_one_list(db: Session) -> None:
    result = check_ingredients(db, "Glycolic Acid, Aqua, Retinol")

    [finding] = result["never_together"]
    assert set(finding) == {"kind", "ingredients", "reason", "interpretation", "source"}
    assert finding["kind"] == "avoid_same_day"
    assert finding["ingredients"] == ["Glycolic Acid", "Retinol"]  # in label order
    assert finding["reason"].startswith("Retinoids can make skin more sensitive or peel")
    # DewBetter's own reading is kept apart from what the source says.
    assert finding["interpretation"].startswith("The AAD doesn't give a schedule.")
    assert finding["source"]


def test_a_list_with_no_pairing_rule_has_no_findings(db: Session) -> None:
    assert check_ingredients(db, "Aqua, Glycerin, Niacinamide")["never_together"] == []


@pytest.mark.parametrize("text", ["", "   ", ", ; ,", "Ingredients:"])
def test_text_with_no_ingredients_is_refused(db: Session, text: str) -> None:
    with pytest.raises(CheckError, match="No ingredients were found"):
        check_ingredients(db, text)


# --- check_names: a list already split, such as the cleanup model's ---------------------------


def test_a_split_list_gets_the_same_answer_as_the_text_it_came_from(db: Session) -> None:
    names = ["Aqua", "Glycolic Acid", "Parfum", "Linalool"]
    as_text = check_ingredients(db, ", ".join(names), sensitive=True, skin_type=SkinType.DRY)
    assert check_names(db, names, sensitive=True, skin_type=SkinType.DRY) == as_text


def test_a_name_with_a_comma_in_it_stays_one_name(db: Session) -> None:
    """62 of CosIng's 30,384 names, such as this one, come apart if the list is joined with
    commas and split again (D-071). check_names never splits."""
    name = "ALPHA,ALPHA-DIMETHYL-VINYL-O-MENTHENEMETHANOL"
    assert check_names(db, ["AQUA", name])["unrecognised"] == [name]
    assert len(check_ingredients(db, f"AQUA, {name}")["unrecognised"]) == 2


def test_matching_then_checking_gets_the_same_answer_as_check_names(db: Session) -> None:
    names = ["Aqua", "GLYCERlN", "Glycolic Acid", "Moonpetal Oil", "Parfum"]
    entries = match_names(db, names)
    assert [entry.name for entry in entries] == names  # label order, as written
    assert check_entries(db, entries, sensitive=True) == check_names(db, names, sensitive=True)


def test_matching_says_which_names_were_only_guessed_from_their_spelling(db: Session) -> None:
    aqua, misread, unknown = match_names(db, ["Aqua", "GLYCERlN", "Moonpetal Oil"])
    assert aqua.match is not None and aqua.match.method == MatchMethod.EXACT
    assert misread.match is not None and misread.match.method == MatchMethod.FUZZY
    assert misread.match.inci_name == "GLYCERIN"
    assert unknown.match is None


@pytest.mark.parametrize("names", [[], ["", "  "]])
def test_a_split_list_with_no_names_is_refused(db: Session, names: list[str]) -> None:
    with pytest.raises(CheckError, match="No ingredients were found"):
        check_names(db, names)


# --- check_pair ------------------------------------------------------------------------------


def test_check_pair_finds_a_rule_across_two_products(db: Session) -> None:
    result = check_pair(db, "Aqua, Retinol, Mystery Extract", "Aqua, Salicylic Acid")

    [finding] = result["never_together"]
    assert finding["kind"] == "avoid_same_day"
    assert finding["ingredients"] == ["Retinol", "Salicylic Acid"]  # first list's name first
    assert result["unrecognised_in_first"] == ["Mystery Extract"]
    assert result["unrecognised_in_second"] == []


def test_check_pair_names_the_first_lists_ingredient_first(db: Session) -> None:
    [finding] = check_pair(db, "Salicylic Acid", "Retinol")["never_together"]

    assert finding["ingredients"] == ["Salicylic Acid", "Retinol"]


def test_check_pair_reports_the_timing_rule(db: Session) -> None:
    [finding] = check_pair(db, "Retinoic Acid", "Benzoyl Peroxide")["never_together"]

    assert finding["kind"] == "avoid_same_session"
    assert finding["ingredients"] == ["Retinoic Acid", "Benzoyl Peroxide"]


def test_check_pair_only_compares_across_the_two_lists(db: Session) -> None:
    # Retinol and glycolic acid clash, but both are in the first product: check_ingredients's job.
    assert check_pair(db, "Retinol, Glycolic Acid", "Aqua")["never_together"] == []


@pytest.mark.parametrize(
    "first, second, side", [(" , ", "Retinol", "first"), ("Retinol", "Ingredients:", "second")]
)
def test_check_pair_refuses_a_list_with_no_ingredients(
    db: Session, first: str, second: str, side: str
) -> None:
    with pytest.raises(CheckError, match=f"(?i){side}"):
        check_pair(db, first, second)


# --- lookup_ingredient -----------------------------------------------------------------------


def test_lookup_a_known_ingredient(db: Session) -> None:
    detail = lookup_ingredient(db, "Glycolic Acid")

    assert set(detail) == LOOKUP_KEYS
    assert detail["inci_name"] == "GLYCOLIC ACID"
    assert detail["in_cosing"] is True
    assert detail["functions"] == ["BUFFERING"]
    [group] = detail["groups"]
    assert group["label"] == "exfoliating acid (AHA or BHA)"
    assert group["sources"]
    pairs = {(rule["kind"], rule["with_group"]) for rule in detail["pairing_rules"]}
    assert pairs == {("avoid_same_day", "retinoid"), ("avoid_same_day", "benzoyl peroxide")}
    # No profile given: only the flag shown to everyone.
    assert [flag["title"] for flag in detail["flags_for_you"]] == [TITLES["sun_sensitivity"]]


def test_lookup_follows_the_profile_it_is_given(db: Session) -> None:
    detail = lookup_ingredient(db, "Glycolic Acid", sensitive=True)

    assert [flag["title"] for flag in detail["flags_for_you"]] == [
        TITLES["sun_sensitivity"],
        TITLES["exfoliant_choose_mild"],
    ]
    assert detail["flags_for_you"][1]["shown_because"]["sensitive"] is True


def test_lookup_by_another_name_or_a_typo(db: Session) -> None:
    detail = lookup_ingredient(db, "Fragrance", avoid=["Fragrance"])

    assert detail["inci_name"] == "PARFUM"
    assert detail["flags_for_you"][0]["title"] == "Contains Fragrance, which you avoid"
    assert detail["flags_for_you"][0]["shown_because"]["avoid_list"] is True
    assert lookup_ingredient(db, "Glycerln")["inci_name"] == "GLYCERIN"


def test_lookup_an_unknown_name_is_refused_without_repeating_it(db: Session) -> None:
    with pytest.raises(CheckError, match="No ingredient in DewBetter's database") as error:
        lookup_ingredient(db, "Unicorn Tears")

    assert "unicorn" not in str(error.value).lower()


# --- what every result leaves out -----------------------------------------------------------


def test_results_are_plain_json_without_internal_ids_codes_or_scores(db: Session) -> None:
    results = [
        check_ingredients(db, TONER + ", Retinol", sensitive=True, avoid=["Fragrance"]),
        check_pair(db, "Retinol", "Glycolic Acid"),
        lookup_ingredient(db, "Retinoic Acid", sensitive=True, avoid=["Tretinoin"]),
    ]

    for result in results:
        assert json.loads(json.dumps(result)) == result  # JSON types: lists, not tuples
        keys, strings = keys_and_strings(result)
        assert keys & INTERNAL_KEYS == set()
        assert [text for text in strings if UUID.search(text)] == []
