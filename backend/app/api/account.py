"""Your data: a copy of everything, and deleting the account (DECISION_LOG.md D-060).

    GET    /account/export   everything DewBetter holds about you, as one JSON file
    DELETE /account          delete the account and everything in it, after your password

The export is complete and readable: notes decrypted, products and rules by name, the plans
with their questions and the planner's trace. It never contains a password hash, a token, or
anything about other people. The shared ingredient database isn't yours, so only the names
your entries were matched to are included.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.calendar import as_http_errors
from app.auth.dependencies import CurrentUser, DbSession
from app.auth.passwords import verify_password
from app.calendar import connection as google_connection
from app.models import (
    CalendarPreferences,
    CalendarSyncLog,
    Plan,
    PlanStep,
    Product,
    ProductConflict,
    ProductScheduleRule,
    RefreshToken,
    Routine,
    Scan,
    SkinProfile,
    User,
)
from app.models.choices import GoogleConnectionStatus
from app.schemas.account import DeleteAccountIn, DeleteAccountOut
from app.schemas.routine import frequency_from_rule
from app.security import rate_limit

router = APIRouter(prefix="/account", tags=["account"])

EXPORT_VERSION = 1


def _when(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@router.get("/export", dependencies=[rate_limit.per_user(rate_limit.EXPORT)])
def export_account(user: CurrentUser, db: DbSession) -> JSONResponse:
    today = datetime.now(UTC).date().isoformat()
    return JSONResponse(
        build_export(db, user),
        headers={"Content-Disposition": f'attachment; filename="dewbetter-export-{today}.json"'},
    )


@router.delete("", dependencies=[rate_limit.per_address(rate_limit.DELETE_ACCOUNT)])
def delete_account(body: DeleteAccountIn, user: CurrentUser, db: DbSession) -> DeleteAccountOut:
    """Deleting needs the password as well as a signed-in session, so a phone left unlocked
    isn't enough. Google comes first: once the account is gone, DewBetter can't remove its
    calendar or end its access. If removing the calendar fails, nothing is deleted."""
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That password isn’t right")
    removed = False
    connection = google_connection.get_connection(db, user)
    if connection is not None and connection.status != GoogleConnectionStatus.DISCONNECTED:
        with as_http_errors():
            removed, _ = google_connection.disconnect(db, user, body.remove_google_calendar)
    db.delete(user)  # every row the user owns goes with it (ON DELETE CASCADE)
    db.commit()
    return DeleteAccountOut(google_calendar_removed=removed)


# --- the export --------------------------------------------------------------------------------


def build_export(db: Session, user: User) -> dict:
    return {
        "format": "dewbetter-export",
        "version": EXPORT_VERSION,
        "exported_at": datetime.now(UTC).isoformat(),
        "account": {"email": user.email, "created_at": _when(user.created_at)},
        "skin_profile": _profile(db, user),
        "products": _products(db, user),
        "routines": _routines(db, user),
        "never_together": _conflicts(db, user),
        "scans": _scans(db, user),
        "plans": _plans(db, user),
        "calendar": _calendar(db, user),
        "signed_in_sessions": len(
            db.scalars(
                select(RefreshToken.id).where(
                    RefreshToken.user_id == user.id,
                    RefreshToken.revoked_at.is_(None),
                    RefreshToken.expires_at > datetime.now(UTC),
                )
            ).all()
        ),
    }


def _profile(db: Session, user: User) -> dict | None:
    profile = db.scalar(
        select(SkinProfile)
        .where(SkinProfile.user_id == user.id)
        .options(selectinload(SkinProfile.avoided_ingredients))
    )
    if profile is None:
        return None
    return {
        "skin_type": profile.skin_type,
        "is_sensitive": profile.is_sensitive,
        "concerns": profile.concerns,
        "avoided_ingredients": [
            {
                "name": item.raw_name,
                "reason": item.reason,
                "matched_to": item.ingredient.inci_name if item.ingredient else None,
            }
            for item in profile.avoided_ingredients
        ],
    }


def _products(db: Session, user: User) -> list[dict]:
    products = db.scalars(
        select(Product)
        .where(Product.user_id == user.id)
        .options(selectinload(Product.ingredients))
        .order_by(Product.created_at)
    )
    return [
        {
            "id": str(product.id),
            "name": product.name,
            "brand": product.brand,
            "notes": product.notes,
            "created_at": _when(product.created_at),
            "ingredients": [
                {
                    "position": line.position,
                    "name": line.raw_name,
                    "matched_to": line.ingredient.inci_name if line.ingredient else None,
                    "match_method": line.match_method,
                }
                for line in product.ingredients
            ],
        }
        for product in products
    ]


def _routines(db: Session, user: User) -> list[dict]:
    routines = db.scalars(
        select(Routine)
        .where(Routine.user_id == user.id)
        .options(selectinload(Routine.schedule_rules).selectinload(ProductScheduleRule.product))
        .order_by(Routine.created_at)
    )
    return [
        {
            "name": routine.name,
            "is_active": routine.is_active,
            "products": [
                {
                    "product": rule.product.name,
                    "product_id": str(rule.product_id),
                    "time_of_day": rule.time_of_day,
                    "frequency": frequency_from_rule(rule).model_dump(),
                    "position": rule.position,
                }
                for rule in sorted(routine.schedule_rules, key=lambda r: r.position)
            ],
        }
        for routine in routines
    ]


def _conflicts(db: Session, user: User) -> list[dict]:
    names = dict(
        db.execute(select(Product.id, Product.name).where(Product.user_id == user.id)).all()
    )
    conflicts = db.scalars(
        select(ProductConflict)
        .where(ProductConflict.user_id == user.id)
        .options(selectinload(ProductConflict.interaction))
    )
    return [
        {
            "products": [names[row.product_a_id], names[row.product_b_id]],
            "source": row.source,
            "kind": row.interaction.kind if row.interaction else "avoid_same_day",
            "reason": row.interaction.reason if row.interaction else None,
            "note": row.note,
        }
        for row in conflicts
    ]


def _scans(db: Session, user: User) -> list[dict]:
    scans = db.scalars(select(Scan).where(Scan.user_id == user.id).order_by(Scan.created_at))
    return [
        {
            "id": str(scan.id),
            "created_at": _when(scan.created_at),
            "input_method": scan.input_method,
            "text": scan.raw_text,
            "ingredients": scan.cleaned_ingredients,
            "read_by": scan.cleanup_method,
            "saved_as_product_id": str(scan.product_id) if scan.product_id else None,
        }
        for scan in scans
    ]


def _plans(db: Session, user: User) -> list[dict]:
    plans = db.scalars(select(Plan).where(Plan.user_id == user.id).order_by(Plan.created_at))
    exported = []
    for plan in plans:
        steps = db.scalars(
            select(PlanStep).where(PlanStep.plan_id == plan.id).order_by(PlanStep.position)
        )
        exported.append(
            {
                "first_day": plan.first_day.isoformat(),
                "status": plan.status,
                "planned_by": plan.planned_by,
                "model": plan.model,
                "note": plan.note,
                "wishes": plan.wishes,
                "wishes_understood": (plan.wishes_read or {}).get("labels", []),
                "approved_at": _when(plan.approved_at),
                "sessions": [
                    {
                        "day": session.day.isoformat(),
                        "part": session.part,
                        "time": session.start_time.isoformat(timespec="minutes"),
                        "products": [use.product_name for use in session.uses],
                    }
                    for session in plan.sessions
                ],
                "questions": [
                    {
                        "title": question.title,
                        "detail": question.detail,
                        "choices": [choice["label"] for choice in question.choices],
                        "answer": (
                            question.choices[question.answer]["label"]
                            if question.answer is not None
                            else None
                        ),
                    }
                    for question in plan.questions
                ],
                "trace": [
                    {
                        "kind": step.kind,
                        "text": step.text,
                        "tool": step.tool,
                        "arguments": step.arguments,
                        "result": step.result,
                    }
                    for step in steps
                ],
            }
        )
    return exported


def _calendar(db: Session, user: User) -> dict:
    preferences = db.get(CalendarPreferences, user.id)
    connection = google_connection.get_connection(db, user)
    copies = db.scalars(
        select(CalendarSyncLog)
        .where(CalendarSyncLog.user_id == user.id)
        .order_by(CalendarSyncLog.created_at)
    )
    return {
        "usual_times": (
            {
                "morning": preferences.morning_time.isoformat(timespec="minutes"),
                "evening": preferences.evening_time.isoformat(timespec="minutes"),
                "time_zone": preferences.time_zone,
            }
            if preferences
            else None
        ),
        # The connection's state only: its tokens are never exported.
        "google": (
            {
                "status": connection.status,
                "permissions": connection.granted_scopes,
                "connected_at": _when(connection.connected_at),
                "has_dewbetter_calendar": connection.calendar_id is not None,
            }
            if connection
            else None
        ),
        "events_sent_to_google": [
            {
                "action": row.action,
                "day": row.event_date.isoformat(),
                "part": row.time_of_day,
                "status": row.status,
                "at": _when(row.created_at),
            }
            for row in copies
        ],
    }
