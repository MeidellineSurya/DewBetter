import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.choices import ConflictSource, InteractionKind
from app.schemas.analysis import ProductRefOut
from app.schemas.common import Notes, StrictInput


class ConflictIn(StrictInput):
    """Declare two of your products never-together, whatever their ingredients say."""

    product_ids: list[uuid.UUID] = Field(min_length=2, max_length=2)
    note: Notes | None = None

    @field_validator("product_ids")
    @classmethod
    def _two_different(cls, ids: list[uuid.UUID]) -> list[uuid.UUID]:
        if ids[0] == ids[1]:
            raise ValueError("a product can't conflict with itself")
        return ids


class ConflictOut(BaseModel):
    id: uuid.UUID
    source: ConflictSource
    products: list[ProductRefOut]  # two, ordered by ID
    # How to keep them apart. User-declared marks mean "never on the same day" (D-030).
    kind: InteractionKind
    # For ingredient_rule marks: the rule's reason and citation, and which ingredients clash
    # (INCI names). Null for user-declared marks.
    reason: str | None
    # Where DewBetter's rule goes further than its source. Null when it doesn't, and for
    # user-declared marks.
    interpretation: str | None
    source_citation: str | None
    ingredients: list[str] | None
    note: str | None
    created_at: datetime
