"""FastAPI application entry point.

Run locally from backend/:  .venv/bin/uvicorn app.main:app --reload
"""

from fastapi import FastAPI

from app.api import (
    account,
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
from app.config import get_settings
from app.observability.timing import http_timing_middleware
from app.security.middleware import BodySizeLimit, limit_everything, redact_access_log


def create_app() -> FastAPI:
    """Build the app. A factory, so tests can create a fresh app with its own overrides."""
    if get_settings().app_env == "demo":
        # The demo runs without a signing secret or encryption keys (D-071), which this API
        # needs for its accounts and stored notes.
        raise RuntimeError(
            "The full API can't run as APP_ENV=demo. Run the demo app, app.demo.main, instead."
        )
    developing = get_settings().app_env in ("dev", "test")
    # The interactive docs list every route and schema: useful while developing, a map for an
    # attacker in a deployment.
    app = FastAPI(
        title="DewBetter API",
        version="0.1.0",
        docs_url="/docs" if developing else None,
        redoc_url="/redoc" if developing else None,
        openapi_url="/openapi.json" if developing else None,
    )
    # Middleware added last runs first: timing sees everything, then the per-address limit,
    # then the body size limit, then the route (D-058).
    app.add_middleware(BodySizeLimit)
    app.middleware("http")(limit_everything)
    app.middleware("http")(http_timing_middleware)
    redact_access_log()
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
    app.include_router(account.router)
    return app


app = create_app()
