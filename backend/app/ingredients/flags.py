"""Personalized flags for one ingredient list and one skin profile (DECISION_LOG.md D-029).

A pure function of its inputs: no database, no clock. The rules come from rules.toml.
Two kinds of flag:
- avoided ingredients: the user listed an ingredient they react to or want to avoid, and
  this list contains it. Always a warning, and the only flags not backed by a citation,
  because the source is the user.
- rule flags: the list contains a member of a flag's groups, and the profile is in the
  flag's audience, e.g. "sensitive skin" for the fragrance flag.
"""

import uuid
from dataclasses import dataclass

from app.ingredients.matcher import Match
from app.ingredients.names import normalize_name
from app.ingredients.rules import ProfileFacts, Rules, ShownBecause
from app.models.choices import FlagSeverity

AVOIDED_CODE = "avoided_ingredient"
_SEVERITY_ORDER = {FlagSeverity.WARNING: 0, FlagSeverity.CAUTION: 1, FlagSeverity.INFO: 2}


@dataclass(frozen=True)
class Entry:
    """One ingredient-list entry, as matched, with the matched ingredient's group tags."""

    position: int
    name: str  # as written on the label
    match: Match | None
    tags: frozenset[str] = frozenset()


@dataclass(frozen=True)
class AvoidedIngredient:
    name: str
    ingredient_id: uuid.UUID | None  # None if the user's entry matched nothing
    reason: str | None = None


@dataclass(frozen=True)
class SourceRef:
    title: str
    url: str


@dataclass(frozen=True)
class Flag:
    code: str
    severity: FlagSeverity
    title: str
    message: str
    # The entries that triggered it, as written on the label, in label order.
    ingredients: tuple[str, ...]
    sources: tuple[SourceRef, ...]
    shown_because: ShownBecause


def _contains_avoided(entry: Entry, avoided: AvoidedIngredient) -> bool:
    if entry.match is not None and avoided.ingredient_id is not None:
        return entry.match.ingredient_id == avoided.ingredient_id
    # If either side is unmatched, fall back to comparing the names as written.
    return normalize_name(entry.name) == normalize_name(avoided.name)


def personalized_flags(
    entries: list[Entry],
    profile: ProfileFacts | None,
    avoided: list[AvoidedIngredient],
    rules: Rules,
) -> list[Flag]:
    """Flags for this list and profile: warnings first, then cautions, then information."""
    flags: list[Flag] = []

    for item in avoided:
        hits = tuple(entry.name for entry in entries if _contains_avoided(entry, item))
        if hits:
            flags.append(
                Flag(
                    code=AVOIDED_CODE,
                    severity=FlagSeverity.WARNING,
                    title=f"Contains {item.name}, which you avoid",
                    message=item.reason or "You listed this ingredient as one to avoid.",
                    ingredients=hits,
                    sources=(),
                    shown_because=ShownBecause(avoid_list=True),
                )
            )

    for rule in rules.flags:
        because = rule.audience.matching(profile)
        if because is None:
            continue
        groups = set(rule.groups)
        hits = tuple(entry.name for entry in entries if entry.tags & groups)
        if hits:
            flags.append(
                Flag(
                    code=rule.code,
                    severity=rule.severity,
                    title=rule.title,
                    message=rule.message,
                    ingredients=hits,
                    sources=tuple(
                        SourceRef(rules.sources[s].title, rules.sources[s].url)
                        for s in rule.sources
                    ),
                    shown_because=because,
                )
            )

    # sorted() is stable, so flags of the same severity keep their rules.toml order.
    return sorted(flags, key=lambda flag: _SEVERITY_ORDER[flag.severity])
