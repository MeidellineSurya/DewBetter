"""rules.toml: the real file loads and is fully cited, and mistakes are caught at load time."""

import copy
import tomllib

import pytest

from app.ingredients.rules import RULES_PATH, ProfileFacts, RulesError, get_rules, parse_rules
from app.models.choices import InteractionKind, SkinConcern, SkinType


@pytest.fixture
def raw() -> dict:
    """The real rules.toml as plain data, to break in different ways."""
    with RULES_PATH.open("rb") as file:
        return tomllib.load(file)


def test_the_real_rules_load() -> None:
    rules = get_rules()

    assert {"retinoid", "exfoliating_acid", "benzoyl_peroxide", "fragrance"} <= set(rules.groups)
    assert {i.groups for i in rules.interactions} == {
        ("retinoid", "exfoliating_acid"),
        ("benzoyl_peroxide", "exfoliating_acid"),
        ("tretinoin", "benzoyl_peroxide"),
    }


def test_every_rule_cites_a_source_with_a_link() -> None:
    rules = get_rules()
    cited = [s for i in rules.interactions for s in i.sources]
    cited += [s for f in rules.flags for s in f.sources]
    cited += [s for g in rules.groups.values() for s in g.sources]

    assert cited
    for source_id in cited:
        assert rules.sources[source_id].url.startswith("https://"), source_id


def test_known_myths_and_exclusions_are_not_rules() -> None:
    rules = get_rules()
    members = {name for group in rules.groups.values() for name in group.members}

    # Vitamin C with niacinamide is a myth (DECISION_LOG.md D-026); neither is in any group.
    assert "ASCORBIC ACID" not in members
    assert "NIACINAMIDE" not in members
    # Citric acid is an AHA but nearly always a pH adjuster on labels; left out on purpose.
    assert "CITRIC ACID" not in members
    # Only tretinoin is degraded by benzoyl peroxide in the cited study, not adapalene.
    assert rules.groups["tretinoin"].members == {"RETINOIC ACID"}


def test_tretinoin_and_benzoyl_peroxide_only_need_separate_sessions() -> None:
    rule = next(
        i for i in get_rules().interactions if i.groups == ("tretinoin", "benzoyl_peroxide")
    )

    assert rule.kind == InteractionKind.AVOID_SAME_SESSION


BREAKAGES = {
    "unknown top-level key": (lambda r: r.update(extra={}), "unknown key extra"),
    "typo in a group": (
        lambda r: r["groups"]["retinoid"].update(memebers=[]),
        "groups.retinoid: unknown key memebers",
    ),
    "unknown source": (
        lambda r: r["interactions"][0].update(sources=["a_blog"]),
        "unknown source 'a_blog'",
    ),
    "no source at all": (
        lambda r: r["flags"][0].update(sources=[]),
        "needs at least one source",
    ),
    "unknown group": (
        lambda r: r["interactions"][0].update(groups=["retinoid", "vitamin_c"]),
        "unknown group 'vitamin_c'",
    ),
    "a group interacting with itself": (
        lambda r: r["interactions"][0].update(groups=["retinoid", "retinoid"]),
        "two different groups",
    ),
    "invalid kind": (
        lambda r: r["interactions"][0].update(kind="never"),
        "'never' is not one of",
    ),
    "invalid severity": (lambda r: r["flags"][0].update(severity="danger"), "'danger' is not"),
    "invalid skin type": (
        lambda r: r["flags"][1]["audience"].update(skin_types=["sensitive"]),
        "'sensitive' is not one of",
    ),
    "empty audience": (lambda r: r["flags"][0].update(audience={}), "at least one condition"),
    "members and from_annex_iii together": (
        lambda r: r["groups"]["eu_fragrance_allergen"].update(members=["LINALOOL"]),
        "either members or from_annex_iii",
    ),
    "duplicate flag code": (
        lambda r: r["flags"][1].update(code=r["flags"][0]["code"]),
        "each code must be unique",
    ),
}


@pytest.mark.parametrize("break_it, message", BREAKAGES.values(), ids=BREAKAGES.keys())
def test_mistakes_are_caught_at_load_time(raw: dict, break_it, message: str) -> None:
    broken = copy.deepcopy(raw)
    break_it(broken)

    with pytest.raises(RulesError, match=message):
        parse_rules(broken)


# --- audiences -----------------------------------------------------------------------------


def _audience(code: str):
    return next(f.audience for f in get_rules().flags if f.code == code)


def test_an_everyone_flag_applies_even_without_a_profile() -> None:
    assert _audience("sun_sensitivity").includes(None)


def test_any_one_condition_is_enough() -> None:
    mild = _audience("exfoliant_choose_mild")  # sensitive, or dry skin, or acne

    assert mild.includes(ProfileFacts(is_sensitive=True))
    assert mild.includes(ProfileFacts(skin_type=SkinType.DRY))
    assert mild.includes(ProfileFacts(concerns=frozenset({SkinConcern.ACNE})))
    assert not mild.includes(ProfileFacts(skin_type=SkinType.OILY))
    assert not mild.includes(ProfileFacts(concerns=frozenset({SkinConcern.AGING})))
    assert not mild.includes(None)
