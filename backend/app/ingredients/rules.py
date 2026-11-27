"""Reading and checking rules.toml (DECISION_LOG.md D-026).

The file is parsed into frozen dataclasses, and every mistake that would silently weaken a
rule is an error at load time: an unknown key (a typo such as "memebers"), a group or
source that doesn't exist, an invalid kind, severity, skin type or concern.
"""

import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.models.choices import FlagSeverity, InteractionKind, SkinConcern, SkinType

RULES_PATH = Path(__file__).with_name("rules.toml")


class RulesError(ValueError):
    """rules.toml is malformed or refers to something that doesn't exist."""


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    url: str
    checked: str
    quotes: tuple[str, ...] = ()
    summary: str | None = None


@dataclass(frozen=True)
class CuratedIngredient:
    inci_name: str
    description: str
    sources: tuple[str, ...]
    cas_no: str | None = None


@dataclass(frozen=True)
class CuratedAlias:
    inci_name: str
    aliases: tuple[str, ...]
    sources: tuple[str, ...]
    note: str | None = None


@dataclass(frozen=True)
class Group:
    name: str
    label: str
    members: frozenset[str]
    sources: tuple[str, ...]
    # True for the EU fragrance allergens, whose members come from the Annex III snapshot.
    from_annex_iii: bool = False
    interpretation: str | None = None


@dataclass(frozen=True)
class InteractionRule:
    groups: tuple[str, str]
    kind: InteractionKind
    reason: str
    sources: tuple[str, ...]
    interpretation: str | None = None


@dataclass(frozen=True)
class ProfileFacts:
    """The parts of a skin profile that flags depend on. None means no profile yet."""

    is_sensitive: bool = False
    skin_type: SkinType | None = None
    concerns: frozenset[SkinConcern] = frozenset()


@dataclass(frozen=True)
class ShownBecause:
    """Why a flag applies to this person: the profile answers that matched its audience, so
    the app can say "Shown because: dry · sensitive · acne". `everyone` means it applies to all;
    `avoid_list` means the person listed the ingredient themselves."""

    everyone: bool = False
    avoid_list: bool = False
    sensitive: bool = False
    skin_type: SkinType | None = None
    concerns: tuple[SkinConcern, ...] = ()


@dataclass(frozen=True)
class Audience:
    """Who a flag is shown to. Matches if any condition holds."""

    everyone: bool = False
    sensitive: bool = False
    skin_types: frozenset[SkinType] = frozenset()
    concerns: frozenset[SkinConcern] = frozenset()

    def matching(self, profile: ProfileFacts | None) -> ShownBecause | None:
        """Which of this audience's conditions the profile meets; None if none do."""
        if self.everyone:
            return ShownBecause(everyone=True)
        if profile is None:
            return None
        because = ShownBecause(
            sensitive=self.sensitive and profile.is_sensitive,
            skin_type=profile.skin_type if profile.skin_type in self.skin_types else None,
            # Sorted, so the words come out the same every time.
            concerns=tuple(sorted(self.concerns & profile.concerns)),
        )
        matched = because.sensitive or because.skin_type is not None or bool(because.concerns)
        return because if matched else None

    def includes(self, profile: ProfileFacts | None) -> bool:
        return self.matching(profile) is not None


@dataclass(frozen=True)
class FlagRule:
    code: str
    severity: FlagSeverity
    groups: tuple[str, ...]
    audience: Audience
    title: str
    message: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Rules:
    sources: dict[str, Source]
    curated_ingredients: tuple[CuratedIngredient, ...]
    curated_aliases: tuple[CuratedAlias, ...]
    groups: dict[str, Group]
    interactions: tuple[InteractionRule, ...]
    flags: tuple[FlagRule, ...]

    def citation(self, source_ids: tuple[str, ...]) -> str:
        """One line naming each source with its link, for the database's citation columns."""
        return "; ".join(f"{self.sources[s].title}. {self.sources[s].url}" for s in source_ids)


# --- parsing -------------------------------------------------------------------------------------


def _take(table: dict, where: str, required: tuple[str, ...], optional: tuple[str, ...] = ()):
    """Check a TOML table has every required key and nothing unexpected."""
    missing = [key for key in required if key not in table]
    unknown = sorted(set(table) - set(required) - set(optional))
    if missing:
        raise RulesError(f"{where}: missing {', '.join(missing)}")
    if unknown:
        raise RulesError(f"{where}: unknown key {', '.join(unknown)}")
    return table


def _choice(enum: type, value: str, where: str):
    try:
        return enum(value)
    except ValueError:
        allowed = ", ".join(e.value for e in enum)
        raise RulesError(f"{where}: {value!r} is not one of {allowed}") from None


def _source_ids(ids: list[str], sources: dict[str, Source], where: str) -> tuple[str, ...]:
    if not ids:
        raise RulesError(f"{where}: needs at least one source")
    for source_id in ids:
        if source_id not in sources:
            raise RulesError(f"{where}: unknown source {source_id!r}")
    return tuple(ids)


def _group_names(names: list[str], groups: dict[str, Group], where: str) -> tuple[str, ...]:
    for name in names:
        if name not in groups:
            raise RulesError(f"{where}: unknown group {name!r}")
    return tuple(names)


def parse_rules(data: dict) -> Rules:
    _take(
        data,
        "rules.toml",
        ("sources", "groups", "interactions", "flags"),
        ("curated_ingredients", "curated_aliases"),
    )

    sources: dict[str, Source] = {}
    for source_id, table in data["sources"].items():
        where = f"sources.{source_id}"
        _take(table, where, ("title", "url", "checked"), ("quotes", "summary"))
        sources[source_id] = Source(
            id=source_id,
            title=table["title"],
            url=table["url"],
            checked=table["checked"],
            quotes=tuple(table.get("quotes", ())),
            summary=table.get("summary"),
        )

    curated_ingredients = []
    for index, table in enumerate(data.get("curated_ingredients", [])):
        where = f"curated_ingredients[{index}]"
        _take(table, where, ("inci_name", "description", "sources"), ("cas_no",))
        curated_ingredients.append(
            CuratedIngredient(
                inci_name=table["inci_name"],
                description=table["description"],
                sources=_source_ids(table["sources"], sources, where),
                cas_no=table.get("cas_no"),
            )
        )

    curated_aliases = []
    for index, table in enumerate(data.get("curated_aliases", [])):
        where = f"curated_aliases[{index}]"
        _take(table, where, ("inci_name", "aliases", "sources"), ("note",))
        curated_aliases.append(
            CuratedAlias(
                inci_name=table["inci_name"],
                aliases=tuple(table["aliases"]),
                sources=_source_ids(table["sources"], sources, where),
                note=table.get("note"),
            )
        )

    groups: dict[str, Group] = {}
    for name, table in data["groups"].items():
        where = f"groups.{name}"
        _take(table, where, ("label", "sources"), ("members", "from_annex_iii", "interpretation"))
        from_annex = table.get("from_annex_iii", False)
        if from_annex == ("members" in table):
            raise RulesError(f"{where}: give either members or from_annex_iii = true")
        groups[name] = Group(
            name=name,
            label=table["label"],
            members=frozenset(table.get("members", ())),
            sources=_source_ids(table["sources"], sources, where),
            from_annex_iii=from_annex,
            interpretation=table.get("interpretation"),
        )

    interactions = []
    for index, table in enumerate(data["interactions"]):
        where = f"interactions[{index}]"
        _take(table, where, ("groups", "kind", "reason", "sources"), ("interpretation",))
        pair = _group_names(table["groups"], groups, where)
        if len(pair) != 2 or pair[0] == pair[1]:
            raise RulesError(f"{where}: groups must name two different groups")
        interactions.append(
            InteractionRule(
                groups=(pair[0], pair[1]),
                kind=_choice(InteractionKind, table["kind"], where),
                reason=table["reason"],
                sources=_source_ids(table["sources"], sources, where),
                interpretation=table.get("interpretation"),
            )
        )

    flags = []
    for index, table in enumerate(data["flags"]):
        where = f"flags[{index}]"
        _take(
            table, where, ("code", "severity", "groups", "audience", "title", "message", "sources")
        )
        audience = _take(
            table["audience"],
            f"{where}.audience",
            (),
            ("everyone", "sensitive", "skin_types", "concerns"),
        )
        if not audience:
            raise RulesError(f"{where}.audience: give at least one condition")
        flags.append(
            FlagRule(
                code=table["code"],
                severity=_choice(FlagSeverity, table["severity"], where),
                groups=_group_names(table["groups"], groups, where),
                audience=Audience(
                    everyone=audience.get("everyone", False),
                    sensitive=audience.get("sensitive", False),
                    skin_types=frozenset(
                        _choice(SkinType, s, where) for s in audience.get("skin_types", ())
                    ),
                    concerns=frozenset(
                        _choice(SkinConcern, c, where) for c in audience.get("concerns", ())
                    ),
                ),
                title=table["title"],
                message=table["message"],
                sources=_source_ids(table["sources"], sources, where),
            )
        )
    codes = [flag.code for flag in flags]
    if len(codes) != len(set(codes)):
        raise RulesError("flags: each code must be unique")

    return Rules(
        sources=sources,
        curated_ingredients=tuple(curated_ingredients),
        curated_aliases=tuple(curated_aliases),
        groups=groups,
        interactions=tuple(interactions),
        flags=tuple(flags),
    )


@lru_cache
def get_rules(path: Path = RULES_PATH) -> Rules:
    with path.open("rb") as file:
        return parse_rules(tomllib.load(file))
