"""Response shape for one ingredient's detail page (GET /ingredients/{id})."""

import uuid

from pydantic import BaseModel

from app.models.choices import FlagSeverity, InteractionKind
from app.schemas.analysis import ShownBecauseOut, SourceOut


class OtherNameOut(BaseModel):
    name: str  # another name the ingredient goes by on labels, e.g. TRETINOIN
    source: SourceOut  # where that name comes from: CosIng, or a curated alias's source


class GroupOut(BaseModel):
    """A DewBetter group from rules.toml, e.g. "retinoid", with the sources behind it."""

    key: str
    label: str
    interpretation: str | None  # where membership goes further than the sources say
    sources: list[SourceOut]


class AddedByDewBetterOut(BaseModel):
    """For ingredients CosIng doesn't list (medicines such as adapalene): our own entry."""

    description: str
    sources: list[SourceOut]


class IngredientFlagOut(BaseModel):
    """A flag this ingredient can trigger that applies to the signed-in person."""

    code: str
    severity: FlagSeverity
    title: str
    sources: list[SourceOut]
    shown_because: ShownBecauseOut


class PairingRuleOut(BaseModel):
    """A never-together rule this ingredient is part of, seen from its side."""

    kind: InteractionKind
    with_group: str  # the other side's group label, e.g. "benzoyl peroxide"
    reason: str
    interpretation: str | None
    sources: list[SourceOut]


class IngredientOut(BaseModel):
    id: uuid.UUID
    inci_name: str
    in_cosing: bool  # false: added by DewBetter, see added_by_dewbetter
    other_names: list[OtherNameOut]
    # CosIng's function names, e.g. "BUFFERING": the ingredient's role in the formula, not a
    # promised effect. Empty when CosIng lists none ("NOT REPORTED") or doesn't list it at all.
    functions: list[str]
    added_by_dewbetter: AddedByDewBetterOut | None
    groups: list[GroupOut]
    flags_for_you: list[IngredientFlagOut]
    pairing_rules: list[PairingRuleOut]
