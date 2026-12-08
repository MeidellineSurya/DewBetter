"""Reusable field types. Lengths match the database columns in app/models."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class StrictInput(BaseModel):
    """Base for request bodies: unknown fields are rejected, not ignored."""

    model_config = ConfigDict(extra="forbid")


# Surrounding whitespace is stripped, then the value must still be non-empty.
IngredientName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
ProductName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
BrandName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
RoutineName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
# An IANA name like "Australia/Melbourne": the longest real one is 32 characters.
TimeZoneName = Annotated[str, StringConstraints(max_length=64)]
# What a person wants planned around, in their own words (DECISION_LOG.md D-062).
Wishes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
