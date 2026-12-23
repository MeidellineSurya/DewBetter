"""One ingredient list, analysed for one user: matches, flags and never-together findings.

Used for scans (the list was just read from a label) and saved products. Also the helpers
that store match results on saved rows, and re-match everything after a database reload.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ingredients.conflicts import interactions_involving, recompute_derived_conflicts
from app.ingredients.flags import AvoidedIngredient, Entry, Flag, personalized_flags
from app.ingredients.matcher import get_matcher
from app.ingredients.rules import ProfileFacts, get_rules
from app.models import (
    AvoidedIngredient as AvoidedRow,
)
from app.models import (
    Ingredient,
    Product,
    ProductIngredient,
    SkinProfile,
    User,
)
from app.models.choices import InteractionKind, SkinConcern, SkinType


@dataclass(frozen=True)
class ProductRef:
    id: uuid.UUID
    name: str


@dataclass(frozen=True)
class InteractionFinding:
    kind: InteractionKind
    reason: str
    # Where DewBetter's rule goes further than its source, said separately (rules.toml).
    interpretation: str | None
    source: str
    # (the entry in this list, the other ingredient) as written on their labels.
    ingredients: tuple[str, str]
    # The saved product holding the other ingredient; None if both are in this list.
    other_product: ProductRef | None


@dataclass(frozen=True)
class RulesChecked:
    """What a list was checked against, so "nothing to flag" can say how much was checked."""

    skin_checks: int  # flag rules whose audience includes this profile
    pairing_rules: int  # never-together rules, checked against this list and the shelf


@dataclass(frozen=True)
class Analysis:
    entries: list[Entry]
    flags: list[Flag]
    interactions: list[InteractionFinding]
    rules_checked: RulesChecked


# --- matching ------------------------------------------------------------------------------


def match_entries(db: Session, names: list[str]) -> list[Entry]:
    """Match each name and attach the matched ingredient's group tags."""
    matches = get_matcher(db).match_many(names)
    ids = {m.ingredient_id for m in matches if m is not None}
    tags = dict(
        db.execute(select(Ingredient.id, Ingredient.tags).where(Ingredient.id.in_(ids))).all()
    )
    return [
        Entry(
            position=position,
            name=name,
            match=match,
            tags=frozenset(tags.get(match.ingredient_id, ())) if match else frozenset(),
        )
        for position, (name, match) in enumerate(zip(names, matches, strict=True), start=1)
    ]


def record_matches(db: Session, rows: list[ProductIngredient] | list[AvoidedRow]) -> None:
    """Match saved rows by their raw_name and store the result on each row."""
    matches = get_matcher(db).match_many([row.raw_name for row in rows])
    for row, match in zip(rows, matches, strict=True):
        row.ingredient_id = match.ingredient_id if match else None
        row.match_method = match.method if match else None
        row.match_score = match.score if match else None


# --- the user's side -------------------------------------------------------------------------


def load_profile(db: Session, user: User) -> tuple[ProfileFacts | None, list[AvoidedIngredient]]:
    profile = db.scalar(
        select(SkinProfile)
        .where(SkinProfile.user_id == user.id)
        .options(selectinload(SkinProfile.avoided_ingredients))
    )
    if profile is None:
        return None, []
    facts = ProfileFacts(
        is_sensitive=profile.is_sensitive,
        skin_type=SkinType(profile.skin_type) if profile.skin_type else None,
        concerns=frozenset(SkinConcern(c) for c in profile.concerns),
    )
    avoided = [
        AvoidedIngredient(name=a.raw_name, ingredient_id=a.ingredient_id, reason=a.reason)
        for a in profile.avoided_ingredients
    ]
    return facts, avoided


def _first_names(entries: list[Entry]) -> tuple[dict[uuid.UUID, str], dict[uuid.UUID, int]]:
    """For each matched ingredient: the first entry name with that match, and its position."""
    here: dict[uuid.UUID, str] = {}  # ingredient ID -> first entry name with that match
    position: dict[uuid.UUID, int] = {}  # ingredient ID -> where that entry is in the list
    for entry in entries:
        if entry.match is not None and entry.match.ingredient_id not in here:
            here[entry.match.ingredient_id] = entry.name
            position[entry.match.ingredient_id] = entry.position
    return here, position


def _finding(
    interaction, name_here: str, name_there: str, other: ProductRef | None
) -> InteractionFinding:
    return InteractionFinding(
        kind=InteractionKind(interaction.kind),
        reason=interaction.reason,
        interpretation=interaction.interpretation,
        source=interaction.source,
        ingredients=(name_here, name_there),
        other_product=other,
    )


def _pairs_inside(
    interactions: list, here: dict[uuid.UUID, str], position: dict[uuid.UUID, int]
) -> list[InteractionFinding]:
    """The interactions with both sides in one list, each pair in label order."""
    findings: list[InteractionFinding] = []
    for interaction in interactions:
        a, b = interaction.ingredient_a_id, interaction.ingredient_b_id
        if a in here and b in here:
            first, second = sorted((a, b), key=position.get)  # in label order
            findings.append(_finding(interaction, here[first], here[second], None))
    return findings


def findings_within(db: Session, entries: list[Entry]) -> list[InteractionFinding]:
    """Never-together rule hits inside one ingredient list."""
    here, position = _first_names(entries)
    return _pairs_inside(interactions_involving(db, set(here)), here, position)


def findings_between(
    db: Session, first: list[Entry], second: list[Entry]
) -> list[InteractionFinding]:
    """Never-together rule hits with one side in each list: one finding per rule hit, as
    (name in first, name in second), ordered by where they are on the first label, then the
    second. Pairs inside one list are left out; findings_within covers those."""
    in_first, first_position = _first_names(first)
    in_second, second_position = _first_names(second)
    findings: list[tuple[int, int, InteractionFinding]] = []
    for interaction in interactions_involving(db, set(in_first)):
        a, b = interaction.ingredient_a_id, interaction.ingredient_b_id
        for one, other in ((a, b), (b, a)):
            if one in in_first and other in in_second:
                finding = _finding(interaction, in_first[one], in_second[other], None)
                findings.append((first_position[one], second_position[other], finding))
                break  # one finding per rule hit, as for saved products below
    findings.sort(key=lambda item: item[:2])
    return [finding for _, _, finding in findings]


def _interaction_findings(
    db: Session, user: User, entries: list[Entry], exclude_product_id: uuid.UUID | None
) -> list[InteractionFinding]:
    """Rule hits inside this list, then against each of the user's saved products."""
    here, position = _first_names(entries)
    interactions = interactions_involving(db, set(here))
    if not interactions:
        return []

    # The same as findings_within, without querying the interactions a second time.
    findings = _pairs_inside(interactions, here, position)

    # The other ingredient of each interaction, as written in each saved product.
    others = {
        i.ingredient_b_id if i.ingredient_a_id in here else i.ingredient_a_id for i in interactions
    }
    lines = db.execute(
        select(
            Product.id, Product.name, ProductIngredient.ingredient_id, ProductIngredient.raw_name
        )
        .join(ProductIngredient, ProductIngredient.product_id == Product.id)
        .where(Product.user_id == user.id, ProductIngredient.ingredient_id.in_(others))
        .order_by(Product.name, Product.id, ProductIngredient.position)
    )
    in_product: dict[ProductRef, dict[uuid.UUID, str]] = defaultdict(dict)
    for product_id, product_name, ingredient_id, raw_name in lines:
        if product_id != exclude_product_id:
            in_product[ProductRef(product_id, product_name)].setdefault(ingredient_id, raw_name)

    for product, contents in in_product.items():
        for interaction in interactions:
            a, b = interaction.ingredient_a_id, interaction.ingredient_b_id
            if a in here and b in contents:
                findings.append(_finding(interaction, here[a], contents[b], product))
            elif b in here and a in contents:
                findings.append(_finding(interaction, here[b], contents[a], product))
    return findings


# --- putting it together -------------------------------------------------------------------


def analyze(
    db: Session, user: User, names: list[str], exclude_product_id: uuid.UUID | None = None
) -> Analysis:
    """Analyse an ingredient list for this user. exclude_product_id leaves that saved
    product out of the comparison, so a product isn't compared with itself."""
    entries = match_entries(db, names)
    profile, avoided = load_profile(db, user)
    rules = get_rules()
    return Analysis(
        entries=entries,
        flags=personalized_flags(entries, profile, avoided, rules),
        interactions=_interaction_findings(db, user, entries, exclude_product_id),
        rules_checked=RulesChecked(
            skin_checks=sum(1 for rule in rules.flags if rule.audience.includes(profile)),
            pairing_rules=len(rules.interactions),
        ),
    )


def rematch_everything(db: Session) -> tuple[int, int]:
    """After reloading the ingredient database: re-match every saved ingredient list and
    avoided ingredient, and recompute every user's derived conflicts. Doesn't commit."""
    lines = list(db.scalars(select(ProductIngredient)))
    avoided = list(db.scalars(select(AvoidedRow)))
    if lines:
        record_matches(db, lines)
    if avoided:
        record_matches(db, avoided)
    db.flush()
    for user_id in db.scalars(select(Product.user_id).distinct()):
        recompute_derived_conflicts(db, user_id)
    return len(lines), len(avoided)
