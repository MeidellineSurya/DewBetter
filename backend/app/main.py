"""FastAPI application entry point.

Run locally from backend/:  .venv/bin/uvicorn app.main:app --reload
"""

from fastapi import FastAPI

from app.api import (
    auth,
    calendar,
    conflicts,
    health,
    ingredients,
    metrics,
    plans,
    products,
    profile,
    routines,
    scans,
)
from app.observability.timing import http_timing_middleware


def create_app() -> FastAPI:
    """Build the app. A factory, so tests can create a fresh app with its own overrides."""
    app = FastAPI(title="DewBetter API", version="0.1.0")
    app.middleware("http")(http_timing_middleware)
    app.include_router(health.router)
    app.include_router(metrics.router)
    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(products.router)
    app.include_router(routines.router)
    app.include_router(scans.router)
    app.include_router(conflicts.router)
    app.include_router(ingredients.router)
    app.include_router(calendar.router)
    app.include_router(plans.router)
    return app


app = create_app()
