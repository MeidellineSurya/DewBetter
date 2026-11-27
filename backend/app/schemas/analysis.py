"""Response shapes for ingredient matches and analysis results (scans and products)."""

import uuid

from pydantic import BaseModel

from app.ingredients.analysis import Analysis
from app.ingredients.matcher import Match
from app.models import AvoidedIngredient, ProductIngredient
from app.models.choices import FlagSeverity, InteractionKind, MatchMethod, SkinConcern, SkinType


class MatchOut(BaseModel):
    ingredient_id: uuid.UUID
    inci_name: str
    # exact or alias: the name is certain. fuzzy: chosen by spelling similarity, e.g. an OCR
    # misread; the app should let the user confirm it.
    method: MatchMethod
    # 1.0 for exact and alias; the edit similarity (0.75 to 1) for fuzzy.
    score: float

    @classmethod
    def of(cls, match: Match | None) -> "MatchOut | None":
        if match is None:
            return None
        return cls(
            ingredient_id=match.ingredient_id,
            inci_name=match.inci_name,
            method=match.method,
            score=match.score,
        )

    @classmethod
    def of_row(cls, row: ProductIngredient | AvoidedIngredient) -> "MatchOut | None":
        """The match stored on a saved row. Needs row.ingredient loaded."""
        if row.ingredient is None:
            return None
        return cls(
            ingredient_id=row.ingredient.id,
            inci_name=row.ingredient.inci_name,
            method=row.match_method,
            score=row.match_score,
        )


class EntryOut(BaseModel):
    position: int
    name: str  # as written on the label
    match: MatchOut | None  # null: not recognized


class SourceOut(BaseModel):
    title: str
    url: str


class ShownBecauseOut(BaseModel):
    """The profile answers that made a flag apply, e.g. dry skin, sensitive, acne."""

    everyone: bool  # the flag applies to everyone
    avoid_list: bool  # the person listed the ingredient to avoid
    sensitive: bool
    skin_type: SkinType | None
    concerns: list[SkinConcern]


class FlagOut(BaseModel):
    code: str  # e.g. "avoided_ingredient", "fragrance_sensitive_skin"
    severity: FlagSeverity
    title: str
    message: str
    ingredients: list[str]  # the entries that triggered it, as written
    sources: list[SourceOut]  # empty for avoided ingredients: the source is the user
    shown_because: ShownBecauseOut


class ProductRefOut(BaseModel):
    id: uuid.UUID
    name: str


class InteractionOut(BaseModel):
    kind: InteractionKind
    reason: str  # in the source's own terms
    # Where DewBetter's rule goes further than its source, and how. Null when it doesn't.
    interpretation: str | None
    source: str  # citation
    # [the entry in this list, the other ingredient], as written on their labels.
    ingredients: list[str]
    # The saved product the other ingredient is in; null when both are in this list.
    other_product: ProductRefOut | None


class RulesCheckedOut(BaseModel):
    skin_checks: int  # flag rules that apply to this profile
    pairing_rules: int  # never-together rules


class AnalysisOut(BaseModel):
    ingredients: list[EntryOut]
    flags: list[FlagOut]
    interactions: list[InteractionOut]
    rules_checked: RulesCheckedOut

    @classmethod
    def of(cls, analysis: Analysis) -> "AnalysisOut":
        return cls(
            ingredients=[
                EntryOut(position=e.position, name=e.name, match=MatchOut.of(e.match))
                for e in analysis.entries
            ],
            flags=[
                FlagOut(
                    code=f.code,
                    severity=f.severity,
                    title=f.title,
                    message=f.message,
                    ingredients=list(f.ingredients),
                    sources=[SourceOut(title=s.title, url=s.url) for s in f.sources],
                    shown_because=ShownBecauseOut(
                        everyone=f.shown_because.everyone,
                        avoid_list=f.shown_because.avoid_list,
                        sensitive=f.shown_because.sensitive,
                        skin_type=f.shown_because.skin_type,
                        concerns=list(f.shown_because.concerns),
                    ),
                )
                for f in analysis.flags
            ],
            interactions=[
                InteractionOut(
                    kind=i.kind,
                    reason=i.reason,
                    interpretation=i.interpretation,
                    source=i.source,
                    ingredients=list(i.ingredients),
                    other_product=(
                        ProductRefOut(id=i.other_product.id, name=i.other_product.name)
                        if i.other_product
                        else None
                    ),
                )
                for i in analysis.interactions
            ],
            rules_checked=RulesCheckedOut(
                skin_checks=analysis.rules_checked.skin_checks,
                pairing_rules=analysis.rules_checked.pairing_rules,
            ),
        )
