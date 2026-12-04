"""SQLAlchemy models.

Every model module must be imported here: alembic/env.py imports this package to discover
tables for autogenerate, and SQLAlchemy needs all classes loaded to resolve relationships.
Schema overview and diagram: docs/schema.md.
"""

from app.models.calendar import (
    CalendarPreferences,
    CalendarSyncLog,
    GoogleConnectAttempt,
    GoogleConnection,
)
from app.models.ingredient import Ingredient, IngredientInteraction
from app.models.plan import Plan, PlanQuestion, PlanSession, PlanStep, PlanUse
from app.models.product import Product, ProductConflict, ProductIngredient
from app.models.profile import AvoidedIngredient, SkinProfile
from app.models.refresh_token import RefreshToken
from app.models.routine import ProductScheduleRule, Routine
from app.models.scan import Scan
from app.models.user import User

__all__ = [
    "AvoidedIngredient",
    "CalendarPreferences",
    "CalendarSyncLog",
    "GoogleConnectAttempt",
    "GoogleConnection",
    "Ingredient",
    "IngredientInteraction",
    "Plan",
    "PlanQuestion",
    "PlanSession",
    "PlanStep",
    "PlanUse",
    "Product",
    "ProductConflict",
    "ProductIngredient",
    "ProductScheduleRule",
    "RefreshToken",
    "Routine",
    "Scan",
    "SkinProfile",
    "User",
]
