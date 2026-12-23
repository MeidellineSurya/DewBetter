"""One ingredient's detail: its names, CosIng functions, DewBetter groups, and the flags and
never-together rules it is part of, each with sources (DECISION_LOG.md D-050).

The detail itself is built in app/ingredients/detail.py, which the MCP server shares (D-064).
"""

import uuid

from fastapi import APIRouter

from app.api.errors import not_found
from app.auth.dependencies import CurrentUser, DbSession
from app.ingredients.analysis import load_profile
from app.ingredients.detail import ingredient_detail
from app.models import Ingredient
from app.schemas.ingredient import IngredientOut

router = APIRouter(prefix="/ingredients", tags=["ingredients"])


@router.get("/{ingredient_id}")
def get_ingredient(ingredient_id: uuid.UUID, user: CurrentUser, db: DbSession) -> IngredientOut:
    ingredient = db.get(Ingredient, ingredient_id)
    if ingredient is None:
        raise not_found("Ingredient")
    profile, avoided = load_profile(db, user)
    return ingredient_detail(ingredient, profile, avoided)
