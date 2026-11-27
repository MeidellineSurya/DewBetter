"""Turning database constraint violations into HTTP errors."""

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError


def violated_constraint(error: IntegrityError) -> str | None:
    """Name of the constraint Postgres reported, e.g. "uq_routines_user_id_name"."""
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def not_found(what: str) -> HTTPException:
    # Other users' resources also get 404, never 403, so IDs don't reveal what exists
    # (DECISION_LOG.md D-019).
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def unprocessable(detail: str) -> HTTPException:
    """A request that is well formed but can't be applied, e.g. a reorder missing a product."""
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)
