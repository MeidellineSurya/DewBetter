"""Personalized flags: a pure function of entries, profile and rules. No database."""

import uuid

from app.ingredients.flags import AvoidedIngredient, Entry, personalized_flags
from app.ingredients.matcher import Match
from app.ingredients.rules import ProfileFacts, ShownBecause, get_rules
from app.models.choices import FlagSeverity, MatchMethod, SkinConcern, SkinType

SENSITIVE = ProfileFacts(is_sensitive=True)
OILY = ProfileFacts(skin_type=SkinType.OILY)


def entry(position: int, name: str, inci: str | None = None, *tags: str) -> Entry:
    match = (
        Match(uuid.uuid5(uuid.NAMESPACE_OID, inci), inci, MatchMethod.EXACT, 1.0, inci)
        if inci
        else None
    )
    return Entry(position, name, match, frozenset(tags))


TONER = [
    entry(1, "Aqua", "AQUA"),
    entry(2, "Glycolic Acid", "GLYCOLIC ACID", "exfoliating_acid"),
    entry(3, "Parfum", "PARFUM", "fragrance"),
    entry(4, "Linalool", "LINALOOL", "eu_fragrance_allergen"),
    entry(5, "Mystery Extract"),  # unmatched
]


def codes(profile, avoided=()) -> list[str]:
    return [f.code for f in personalized_flags(TONER, profile, list(avoided), get_rules())]


def test_sun_advice_is_shown_to_everyone_using_an_aha() -> None:
    assert "sun_sensitivity" in codes(None)
    assert "sun_sensitivity" in codes(OILY)


def test_fragrance_is_flagged_only_for_sensitive_skin() -> None:
    assert "fragrance_sensitive_skin" in codes(SENSITIVE)
    assert "fragrance_sensitive_skin" not in codes(OILY)


def test_a_flag_names_every_entry_that_triggered_it() -> None:
    flags = personalized_flags(TONER, SENSITIVE, [], get_rules())
    fragrance = next(f for f in flags if f.code == "fragrance_sensitive_skin")

    assert fragrance.ingredients == ("Parfum", "Linalool")  # label order
    assert fragrance.severity == FlagSeverity.CAUTION
    assert all(source.url.startswith("https://") for source in fragrance.sources)


def test_an_avoided_ingredient_is_found_by_its_match() -> None:
    # The user typed "Fragrance", which matched PARFUM; the label says "Parfum".
    avoided = AvoidedIngredient("Fragrance", uuid.uuid5(uuid.NAMESPACE_OID, "PARFUM"), "Itchy")

    flags = personalized_flags(TONER, OILY, [avoided], get_rules())

    assert flags[0].code == "avoided_ingredient"
    assert flags[0].severity == FlagSeverity.WARNING
    assert flags[0].title == "Contains Fragrance, which you avoid"
    assert flags[0].message == "Itchy"
    assert flags[0].ingredients == ("Parfum",)
    assert flags[0].sources == ()  # the source is the user


def test_an_unrecognized_avoided_ingredient_is_found_by_name() -> None:
    avoided = AvoidedIngredient("mystery extract", ingredient_id=None)

    assert codes(OILY, [avoided])[0] == "avoided_ingredient"


def test_an_avoided_ingredient_not_on_the_label_raises_nothing() -> None:
    avoided = AvoidedIngredient("Retinol", uuid.uuid5(uuid.NAMESPACE_OID, "RETINOL"))

    assert "avoided_ingredient" not in codes(SENSITIVE, [avoided])


def test_flags_are_ordered_warning_caution_info() -> None:
    avoided = AvoidedIngredient("Linalool", uuid.uuid5(uuid.NAMESPACE_OID, "LINALOOL"))
    severities = [f.severity for f in personalized_flags(TONER, SENSITIVE, [avoided], get_rules())]

    assert severities == sorted(severities, key=["warning", "caution", "info"].index)
    assert severities[0] == FlagSeverity.WARNING and severities[-1] == FlagSeverity.INFO


def test_a_plain_list_raises_no_flags() -> None:
    plain = [entry(1, "Aqua", "AQUA"), entry(2, "Glycerin", "GLYCERIN")]

    assert personalized_flags(plain, SENSITIVE, [], get_rules()) == []


def test_each_flag_says_which_profile_answers_it_was_shown_for() -> None:
    profile = ProfileFacts(
        is_sensitive=True, skin_type=SkinType.DRY, concerns=frozenset({SkinConcern.ACNE})
    )
    avoided = [AvoidedIngredient("Fragrance", TONER[2].match.ingredient_id)]
    flags = {f.code: f for f in personalized_flags(TONER, profile, avoided, get_rules())}

    assert flags["avoided_ingredient"].shown_because == ShownBecause(avoid_list=True)
    assert flags["sun_sensitivity"].shown_because == ShownBecause(everyone=True)
    # This flag's audience is sensitive, dry or acne-prone skin: all three matched.
    assert flags["exfoliant_choose_mild"].shown_because == ShownBecause(
        sensitive=True, skin_type=SkinType.DRY, concerns=(SkinConcern.ACNE,)
    )
    assert flags["fragrance_sensitive_skin"].shown_because == ShownBecause(sensitive=True)


def test_shown_because_names_only_the_answers_that_matched() -> None:
    flags = personalized_flags(TONER, ProfileFacts(skin_type=SkinType.DRY), [], get_rules())
    exfoliant = next(f for f in flags if f.code == "exfoliant_choose_mild")
    assert exfoliant.shown_because == ShownBecause(skin_type=SkinType.DRY)
