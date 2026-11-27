"""One ingredient's detail: its names, CosIng functions, DewBetter groups, and the flags and
never-together rules it is part of, each with sources (DECISION_LOG.md D-050).

Everything comes from the ingredient database and rules.toml; nothing is generated here.
"""

import uuid

from fastapi import APIRouter

from app.api.errors import not_found
from app.auth.dependencies import CurrentUser, DbSession
from app.ingredients.analysis import load_profile
from app.ingredients.flags import AVOIDED_CODE
from app.ingredients.rules import Rules, ShownBecause, get_rules
from app.models import Ingredient
from app.models.choices import FlagSeverity, IngredientSource
from app.schemas.analysis import ShownBecauseOut, SourceOut
from app.schemas.ingredient import (
    AddedByDewBetterOut,
    GroupOut,
    IngredientFlagOut,
    IngredientOut,
    OtherNameOut,
    PairingRuleOut,
)

router = APIRouter(prefix="/ingredients", tags=["ingredients"])

# CosIng's placeholder for "no function given". Shown as an empty list.
NOT_REPORTED = "NOT REPORTED"


def _paragraph(text: str | None) -> str | None:
    """rules.toml wraps long text over several lines; send it as one paragraph."""
    return " ".join(text.split()) if text else None


def _sources(rules: Rules, source_ids: tuple[str, ...]) -> list[SourceOut]:
    return [SourceOut(title=rules.sources[s].title, url=rules.sources[s].url) for s in source_ids]


def _shown_because(because: ShownBecause) -> ShownBecauseOut:
    return ShownBecauseOut(
        everyone=because.everyone,
        avoid_list=because.avoid_list,
        sensitive=because.sensitive,
        skin_type=because.skin_type,
        concerns=list(because.concerns),
    )


def _other_names(ingredient: Ingredient, rules: Rules) -> list[OtherNameOut]:
    """Each other name once (ignoring case), with where it comes from."""
    curated = {
        alias.casefold(): entry
        for entry in rules.curated_aliases
        if entry.inci_name == ingredient.inci_name
        for alias in entry.aliases
    }
    cosing = _sources(rules, ("cosing",))[0]
    names: list[OtherNameOut] = []
    seen = {ingredient.inci_name.casefold()}
    for alias in ingredient.aliases:
        if alias.casefold() in seen:
            continue
        seen.add(alias.casefold())
        entry = curated.get(alias.casefold())
        source = _sources(rules, entry.sources)[0] if entry else cosing
        names.append(OtherNameOut(name=alias.upper(), source=source))
    return names


@router.get("/{ingredient_id}")
def get_ingredient(ingredient_id: uuid.UUID, user: CurrentUser, db: DbSession) -> IngredientOut:
    ingredient = db.get(Ingredient, ingredient_id)
    if ingredient is None:
        raise not_found("Ingredient")
    rules = get_rules()
    tags = set(ingredient.tags)
    profile, avoided = load_profile(db, user)

    added = None
    if ingredient.source == IngredientSource.CURATED:
        entry = next(c for c in rules.curated_ingredients if c.inci_name == ingredient.inci_name)
        added = AddedByDewBetterOut(
            description=entry.description, sources=_sources(rules, entry.sources)
        )

    flags: list[IngredientFlagOut] = [
        IngredientFlagOut(
            code=AVOIDED_CODE,
            severity=FlagSeverity.WARNING,
            title=f"Contains {item.name}, which you avoid",
            sources=[],
            shown_because=_shown_because(ShownBecause(avoid_list=True)),
        )
        for item in avoided
        if item.ingredient_id == ingredient.id
    ]
    for rule in rules.flags:
        because = rule.audience.matching(profile)
        if because is not None and tags & set(rule.groups):
            flags.append(
                IngredientFlagOut(
                    code=rule.code,
                    severity=rule.severity,
                    title=rule.title,
                    sources=_sources(rules, rule.sources),
                    shown_because=_shown_because(because),
                )
            )

    pairing: list[PairingRuleOut] = []
    for rule in rules.interactions:
        first, second = rule.groups
        # The other side of the rule, seen from this ingredient. An ingredient in both groups
        # (none today) would see the rule from the first.
        other = second if first in tags else first if second in tags else None
        if other is None:
            continue
        pairing.append(
            PairingRuleOut(
                kind=rule.kind,
                with_group=rules.groups[other].label,
                reason=_paragraph(rule.reason),
                interpretation=_paragraph(rule.interpretation),
                sources=_sources(rules, rule.sources),
            )
        )

    return IngredientOut(
        id=ingredient.id,
        inci_name=ingredient.inci_name,
        in_cosing=ingredient.source == IngredientSource.COSING,
        other_names=_other_names(ingredient, rules),
        functions=[f for f in ingredient.functions if f != NOT_REPORTED],
        added_by_dewbetter=added,
        groups=[
            GroupOut(
                key=key,
                label=rules.groups[key].label,
                interpretation=_paragraph(rules.groups[key].interpretation),
                sources=_sources(rules, rules.groups[key].sources),
            )
            for key in ingredient.tags
            if key in rules.groups
        ],
        flags_for_you=flags,
        pairing_rules=pairing,
    )
