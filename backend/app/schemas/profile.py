from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.choices import SkinConcern, SkinType
from app.schemas.analysis import MatchOut
from app.schemas.common import IngredientName, Reason, StrictInput


class AvoidedIngredientIn(StrictInput):
    name: IngredientName
    reason: Reason | None = None


class ProfileIn(StrictInput):
    """The whole profile. PUT replaces everything, so omitted fields reset to their defaults."""

    skin_type: SkinType | None = None
    is_sensitive: bool = False
    # Repeats are dropped below; the cap only stops an absurdly long list.
    concerns: list[SkinConcern] = Field(default_factory=list, max_length=20)
    avoided_ingredients: list[AvoidedIngredientIn] = Field(default_factory=list, max_length=100)

    @field_validator("concerns")
    @classmethod
    def _dedupe_concerns(cls, concerns: list[SkinConcern]) -> list[SkinConcern]:
        # Concerns behave like a set; keep the first occurrence of each.
        return list(dict.fromkeys(concerns))

    @field_validator("avoided_ingredients")
    @classmethod
    def _no_duplicate_names(cls, items: list[AvoidedIngredientIn]) -> list[AvoidedIngredientIn]:
        seen: set[str] = set()
        for item in items:
            key = item.name.casefold()
            if key in seen:
                raise ValueError(f"'{item.name}' is listed more than once")
            seen.add(key)
        return items


class AvoidedIngredientOut(BaseModel):
    name: str
    reason: str | None
    # The matched database ingredient; null if the name wasn't recognized. Unrecognized
    # names still trigger a flag when a label lists the same name.
    match: MatchOut | None


class ProfileOut(BaseModel):
    skin_type: SkinType | None
    is_sensitive: bool
    concerns: list[SkinConcern]
    # Alphabetical by name.
    avoided_ingredients: list[AvoidedIngredientOut]
    updated_at: datetime
