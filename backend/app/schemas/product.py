import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import BrandName, IngredientName, Notes, ProductName, StrictInput

# A long ingredient label has around 50 to 80 entries; this leaves plenty of room.
MAX_INGREDIENTS = 150


class ProductIn(StrictInput):
    name: ProductName
    brand: BrandName | None = None
    notes: Notes | None = None
    # In label order. Typed by the user here; Phase 4 adds filling it from a label scan.
    ingredients: list[IngredientName] = Field(default_factory=list, max_length=MAX_INGREDIENTS)


class ProductUpdate(StrictInput):
    """Partial update (PATCH): only the fields sent are changed. Send null to clear brand or
    notes. Sending ingredients replaces the whole list."""

    name: ProductName | None = None
    brand: BrandName | None = None
    notes: Notes | None = None
    ingredients: list[IngredientName] | None = Field(default=None, max_length=MAX_INGREDIENTS)

    @field_validator("name", "ingredients")
    @classmethod
    def _not_null_when_sent(cls, value: object) -> object:
        # Validators only run on fields that were sent, so this rejects an explicit null.
        if value is None:
            raise ValueError("cannot be null")
        return value


class ProductIngredientOut(BaseModel):
    position: int
    name: str
    # The matched curated ingredient. Always null until the matching engine arrives in Phase 5.
    ingredient_id: uuid.UUID | None


class ProductOut(BaseModel):
    id: uuid.UUID
    name: str
    brand: str | None
    notes: str | None
    ingredients: list[ProductIngredientOut]
    created_at: datetime
    updated_at: datetime
