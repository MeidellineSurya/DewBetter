"""FastAPI application entry point.

Run locally from backend/:  .venv/bin/uvicorn app.main:app --reload
"""

from fastapi import FastAPI

from app.api import health


def create_app() -> FastAPI:
    """Build the app. A factory, so tests can create a fresh app with its own overrides."""
    app = FastAPI(title="DewBetter API", version="0.1.0")
    app.include_router(health.router)
    return app


app = create_app()
