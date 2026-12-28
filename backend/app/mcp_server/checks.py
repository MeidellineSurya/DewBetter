"""The checks DewBetter's MCP server offers, as plain functions (DECISION_LOG.md D-064).

No MCP here: each function takes a database session and the caller's arguments and returns a
small dict, so the checks can be tested without a server. They are the app's own deterministic
checks (the splitter, the matcher, rules.toml's flags and never-together rules), so the answers
match what the app shows and every flag and rule carries its sources. No model is called.

No user is involved. The skin profile and avoid list are whatever the caller passes in, used
for this one answer and not stored. Nothing is written to the database.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.ingredients.analysis import (
    InteractionFinding,
    findings_between,
    findings_within,
    match_entries,
)
from app.ingredients.detail import ingredient_detail, paragraph
from app.ingredients.flags import AvoidedIngredient, Entry, Flag, personalized_flags
from app.ingredients.matcher import get_matcher
from app.ingredients.rules import Audience, ProfileFacts, ShownBecause, get_rules
from app.ingredients.splitter import split_ingredient_list
from app.models import Ingredient
from app.models.choices import SkinConcern, SkinType

NO_MATCH = (
    "No ingredient in DewBetter's database matches that name. Try the INCI name from the "
    "label, for example SODIUM HYALURONATE."
)


class CheckError(Exception):
    """The caller's input can't be checked. The message is shown to the caller (usually an
    agent such as Claude), says what to do next, and never repeats the caller's text."""


# --- the caller's side -----------------------------------------------------------------------


def _profile(
    sensitive: bool, skin_type: SkinType | None, concerns: Sequence[SkinConcern]
) -> ProfileFacts:
    return ProfileFacts(is_sensitive=sensitive, skin_type=skin_type, concerns=frozenset(concerns))


def _avoided(db: Session, avoid: Sequence[str]) -> list[AvoidedIngredient]:
    """The avoid list, matched like the app matches a person's saved one. A name that matches
    nothing is still compared with the label as written."""
    matches = get_matcher(db).match_many(list(avoid))
    return [
        AvoidedIngredient(name=name, ingredient_id=match.ingredient_id if match else None)
        for name, match in zip(avoid, matches, strict=True)
    ]


def _entries(db: Session, text: str, where: str = "that text") -> list[Entry]:
    return match_names(db, split_ingredient_list(text), where)


def match_names(db: Session, names: Sequence[str], where: str = "that list") -> list[Entry]:
    """The names as label entries, in label order, each with its match (or None) and how it
    matched. The first half of check_names; the demo uses it to show which names were only
    guessed from their spelling (D-071)."""
    names = [name for name in names if name.strip()]
    if not names:
        raise CheckError(
            f"No ingredients were found in {where}. Paste the list as printed on the label, "
            "separated by commas."
        )
    return match_entries(db, names)


# --- what the caller gets back -----------------------------------------------------------------


def _shown_because(because: ShownBecause) -> dict[str, Any]:
    return {
        "everyone": because.everyone,
        "avoid_list": because.avoid_list,
        "sensitive": because.sensitive,
        "skin_type": because.skin_type.value if because.skin_type else None,
        "concerns": [concern.value for concern in because.concerns],
    }


def _flag(flag: Flag) -> dict[str, Any]:
    # No flag code: it's an internal key, and the title says the same thing in words.
    return {
        "severity": flag.severity.value,
        "title": flag.title,
        "message": paragraph(flag.message),
        "ingredients": list(flag.ingredients),
        "sources": [{"title": s.title, "url": s.url} for s in flag.sources],
        "shown_because": _shown_because(flag.shown_because),
    }


def _never_together(finding: InteractionFinding) -> dict[str, Any]:
    return {
        "kind": finding.kind.value,
        "ingredients": list(finding.ingredients),
        "reason": paragraph(finding.reason),
        "interpretation": paragraph(finding.interpretation),
        "source": finding.source,
    }


def _unrecognised(entries: list[Entry]) -> list[str]:
    return [entry.name for entry in entries if entry.match is None]


# --- the checks ------------------------------------------------------------------------------


def check_ingredients(
    db: Session,
    ingredients: str,
    *,
    sensitive: bool = False,
    skin_type: SkinType | None = None,
    concerns: Sequence[SkinConcern] = (),
    avoid: Sequence[str] = (),
) -> dict[str, Any]:
    """One ingredient list: what was recognised, the flags for this profile, and the
    never-together pairs inside the list."""
    return check_entries(
        db,
        _entries(db, ingredients),
        sensitive=sensitive,
        skin_type=skin_type,
        concerns=concerns,
        avoid=avoid,
    )


def check_names(
    db: Session,
    names: Sequence[str],
    *,
    sensitive: bool = False,
    skin_type: SkinType | None = None,
    concerns: Sequence[SkinConcern] = (),
    avoid: Sequence[str] = (),
) -> dict[str, Any]:
    """check_ingredients for a list already split into names, such as the cleanup model's.
    Joining it with commas to split it again would break up the 62 CosIng names that have a
    comma in them, like N,N-DIMETHYL-P-PHENYLENEDIAMINE (D-071)."""
    return check_entries(
        db,
        match_names(db, names),
        sensitive=sensitive,
        skin_type=skin_type,
        concerns=concerns,
        avoid=avoid,
    )


def check_entries(
    db: Session,
    entries: list[Entry],
    *,
    sensitive: bool = False,
    skin_type: SkinType | None = None,
    concerns: Sequence[SkinConcern] = (),
    avoid: Sequence[str] = (),
) -> dict[str, Any]:
    """The second half of check_names: entries already matched by match_names, checked."""
    flags = personalized_flags(
        entries, _profile(sensitive, skin_type, concerns), _avoided(db, avoid), get_rules()
    )
    return {
        "recognised": [
            {"on_label": entry.name, "inci_name": entry.match.inci_name}
            for entry in entries
            if entry.match is not None
        ],
        "unrecognised": _unrecognised(entries),
        "flags": [_flag(flag) for flag in flags],
        "never_together": [_never_together(f) for f in findings_within(db, entries)],
    }


def check_pair(db: Session, first: str, second: str) -> dict[str, Any]:
    """Never-together pairs between two products' lists: one ingredient from each."""
    first_entries = _entries(db, first, "the first list")
    second_entries = _entries(db, second, "the second list")
    return {
        "never_together": [
            _never_together(f) for f in findings_between(db, first_entries, second_entries)
        ],
        "unrecognised_in_first": _unrecognised(first_entries),
        "unrecognised_in_second": _unrecognised(second_entries),
    }


def lookup_ingredient(
    db: Session,
    name: str,
    *,
    sensitive: bool = False,
    skin_type: SkinType | None = None,
    concerns: Sequence[SkinConcern] = (),
    avoid: Sequence[str] = (),
) -> dict[str, Any]:
    """One ingredient's detail, the same as the app's ingredient page, with the flags that
    apply to this profile."""
    match = get_matcher(db).match(name)
    ingredient = db.get(Ingredient, match.ingredient_id) if match else None
    if ingredient is None:
        raise CheckError(NO_MATCH)
    detail = ingredient_detail(
        ingredient, _profile(sensitive, skin_type, concerns), _avoided(db, avoid)
    )
    # Internal keys and IDs mean nothing to the caller; the labels and titles say it in words.
    return detail.model_dump(
        mode="json",
        exclude={
            "id": True,
            "groups": {"__all__": {"key"}},
            "flags_for_you": {"__all__": {"code"}},
        },
    )


# --- the rules, for the resource ---------------------------------------------------------------


def _applies_to(audience: Audience) -> dict[str, Any]:
    """Who sees a flag. It applies if any of these holds."""
    return {
        "everyone": audience.everyone,
        "sensitive": audience.sensitive,
        "skin_types": sorted(skin_type.value for skin_type in audience.skin_types),
        "concerns": sorted(concern.value for concern in audience.concerns),
    }


def rules_summary() -> dict[str, Any]:
    """rules.toml in words: the groups, the flags and who sees them, the never-together rules,
    each with its sources. Group members are left out: the fragrance allergens alone are a long
    list, and lookup_ingredient answers "is this one in a group" directly."""
    rules = get_rules()

    def sources(ids: tuple[str, ...]) -> list[dict[str, str]]:
        return [{"title": rules.sources[s].title, "url": rules.sources[s].url} for s in ids]

    return {
        "groups": [
            {
                "label": group.label,
                "interpretation": paragraph(group.interpretation),
                "sources": sources(group.sources),
            }
            for group in rules.groups.values()
        ],
        "flags": [
            {
                "severity": rule.severity.value,
                "title": rule.title,
                "message": paragraph(rule.message),
                "applies_to": _applies_to(rule.audience),
                "sources": sources(rule.sources),
            }
            for rule in rules.flags
        ],
        "never_together": [
            {
                "kind": rule.kind.value,
                "between": [rules.groups[group].label for group in rule.groups],
                "reason": paragraph(rule.reason),
                "interpretation": paragraph(rule.interpretation),
                "sources": sources(rule.sources),
            }
            for rule in rules.interactions
        ],
    }
