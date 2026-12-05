"""Google Calendar: connecting, usual times, busy times, disconnecting (D-051, D-052).

Writing routine sessions is not exposed here: the Phase 10 planner does that, after the person
has approved a plan.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqlalchemy import func, select

from app.api.errors import conflict, unprocessable
from app.auth.dependencies import CurrentUser, DbSession
from app.calendar import connection as google_connection
from app.calendar import google, tools
from app.config import get_settings
from app.models import CalendarPreferences, CalendarSyncLog, User
from app.models.choices import GoogleConnectionStatus, SyncStatus
from app.schemas.calendar import (
    BusyOut,
    CalendarOut,
    ConnectCompleteIn,
    ConnectStartIn,
    ConnectStartOut,
    DisconnectIn,
    DisconnectOut,
    GoogleState,
    PreferencesIn,
    PreferencesOut,
)
from app.security import rate_limit

router = APIRouter(prefix="/calendar", tags=["calendar"])


@contextmanager
def as_http_errors() -> Iterator[None]:
    """What went wrong, in words the app can show. Never Google's own reply."""
    try:
        yield
    except google_connection.NotConfigured:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Google Calendar isn't set up on this server"
        ) from None
    except google_connection.BadReturnUrl:
        raise unprocessable("return_url must be an address in the DewBetter app") from None
    except google_connection.UnknownAttempt:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This sign-in has expired. Start connecting again."
        ) from None
    except google_connection.MissingPermissions:
        raise unprocessable(
            "Both permissions are needed. Connect again and leave both boxes ticked."
        ) from None
    except google_connection.NotConnected as error:
        raise conflict(
            "Google ended DewBetter's access. Reconnect to go on."
            if error.ended
            else "Google Calendar isn't connected"
        ) from None
    except google.AccessEnded:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Google didn't accept this sign-in. Try again."
        ) from None
    except tools.ToolError as error:
        raise unprocessable(str(error)) from None
    except google.GoogleUnavailable:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Google can't be reached right now. Try again."
        ) from None
    except google.GoogleError:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Google didn't accept the request"
        ) from None


def _calendar_out(db: DbSession, user: User) -> CalendarOut:
    connection = google_connection.get_connection(db, user)
    preferences = db.get(CalendarPreferences, user.id)
    if connection is not None and connection.status == GoogleConnectionStatus.NEEDS_RECONNECT:
        state = GoogleState.NEEDS_RECONNECT
    elif connection is not None and connection.status == GoogleConnectionStatus.CONNECTED:
        state = GoogleState.CONNECTED
    else:
        state = GoogleState.NOT_CONNECTED
    if not get_settings().google_configured:
        state = GoogleState.UNAVAILABLE
    last_copied = db.scalar(
        select(func.max(CalendarSyncLog.created_at)).where(
            CalendarSyncLog.user_id == user.id, CalendarSyncLog.status == SyncStatus.SUCCEEDED
        )
    )
    return CalendarOut(
        google=state,
        connected_at=connection.connected_at if connection else None,
        has_calendar=connection is not None and connection.calendar_id is not None,
        last_copied_at=last_copied,
        preferences=PreferencesOut(
            morning_time=preferences.morning_time if preferences else tools.DEFAULT_MORNING,
            evening_time=preferences.evening_time if preferences else tools.DEFAULT_EVENING,
            time_zone=preferences.time_zone if preferences else None,
        ),
    )


@router.get("")
def get_calendar(user: CurrentUser, db: DbSession) -> CalendarOut:
    google_connection.check(db, user)
    return _calendar_out(db, user)


@router.put("/preferences")
def set_preferences(body: PreferencesIn, user: CurrentUser, db: DbSession) -> CalendarOut:
    preferences = db.get(CalendarPreferences, user.id)
    if preferences is None:
        preferences = CalendarPreferences(user_id=user.id)
        db.add(preferences)
    preferences.morning_time = body.morning_time
    preferences.evening_time = body.evening_time
    preferences.time_zone = body.time_zone
    db.commit()
    return _calendar_out(db, user)


@router.post("/google/start", dependencies=[rate_limit.per_user(rate_limit.GOOGLE_CONNECT)])
def start_connecting(body: ConnectStartIn, user: CurrentUser, db: DbSession) -> ConnectStartOut:
    with as_http_errors():
        return ConnectStartOut(authorization_url=google_connection.start(db, user, body.return_url))


@router.get("/google/callback", response_model=None)
def google_callback(
    db: DbSession,
    state: str = Query("", max_length=200),
    code: str | None = Query(None, max_length=2000),
    error: str | None = Query(None, max_length=200),
) -> RedirectResponse | PlainTextResponse:
    """Where Google sends the browser. Nobody is signed in here, so this only hands the answer
    back to the app, at the address the app gave when it started."""
    try:
        url = google_connection.app_url_for(db, state, code, error)
    except google_connection.UnknownAttempt:
        return PlainTextResponse(
            "This sign-in has expired. Go back to DewBetter and try again.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    # no-referrer and no-store: the address holds Google's one-time code.
    return RedirectResponse(
        url,
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"},
    )


@router.post("/google/complete")
def complete_connecting(body: ConnectCompleteIn, user: CurrentUser, db: DbSession) -> CalendarOut:
    with as_http_errors():
        google_connection.complete(db, user, body.state, body.code)
    if db.get(CalendarPreferences, user.id) is None:
        db.add(CalendarPreferences(user_id=user.id, time_zone=body.time_zone))
        db.commit()
    return _calendar_out(db, user)


@router.post("/google/disconnect")
def disconnect_google(body: DisconnectIn, user: CurrentUser, db: DbSession) -> DisconnectOut:
    with as_http_errors():
        removed, ended = google_connection.disconnect(db, user, body.remove_calendar)
    return DisconnectOut(calendar_removed=removed, access_ended=ended)


@router.get("/busy", dependencies=[rate_limit.per_user(rate_limit.BUSY_TIMES)])
def get_busy_times(first: date, last: date, user: CurrentUser, db: DbSession) -> list[BusyOut]:
    """When the person's main Google calendar is busy: time ranges only. At most 31 days."""
    with as_http_errors():
        blocks = tools.busy_times(db, user, first, last)
    return [BusyOut(start=block.start, end=block.end) for block in blocks]
