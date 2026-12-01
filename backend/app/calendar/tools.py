"""Reading busy times and writing routine sessions: the calendar tools (DECISION_LOG.md D-052).

Plain functions, so the Phase 10 planner can call them. A language model will be choosing the
arguments, so what it must not do is refused here rather than asked for in a prompt:

- it can read when the person is busy, and nothing else about their events
- it can write only to the DewBetter calendar, and change only events DewBetter made
- dates, names and the number of products are bounded
- every event sent to Google, whether it worked or failed, leaves a row in calendar_sync_log
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calendar import google
from app.calendar.connection import NotConnected, get_connection, with_calendar
from app.models import CalendarPreferences, CalendarSyncLog, ProductScheduleRule, User
from app.models.choices import CalendarAction, SyncStatus, TimeOfDay

CALENDAR_NAME = "DewBetter"
SESSION_LENGTH = timedelta(minutes=15)
MAX_RANGE_DAYS = 31  # one busy-times question
MAX_DAYS_AHEAD = 60  # how far into the future a session can be written
MAX_PRODUCTS = 20
MAX_NAME_LENGTH = 200

DEFAULT_MORNING = time(7, 30)
DEFAULT_EVENING = time(22, 0)


class ToolError(Exception):
    """The request itself is wrong. The message is safe to show, to a person or the planner."""


class UnknownEvent(ToolError):
    """Not an event DewBetter created for this person, or one already deleted."""


@dataclass(frozen=True)
class Busy:
    start: datetime  # in the person's time zone
    end: datetime  # exclusive


@dataclass(frozen=True)
class RoutineSession:
    """One morning or evening on one date: a calendar event."""

    event_date: date
    time_of_day: TimeOfDay  # am or pm, never both or either
    routine_name: str
    product_names: tuple[str, ...]  # in application order
    # The rules this session comes from, for the log. Must be the person's own.
    schedule_rule_ids: tuple[uuid.UUID, ...] = ()
    # Instead of the person's usual time, e.g. 23:45 on a full evening.
    start_time: time | None = None


# --- usual times ---------------------------------------------------------------------------------


def parse_time_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as error:
        raise ToolError(f"Unknown time zone {name!r}") from error


def get_preferences(db: Session, user: User) -> CalendarPreferences:
    preferences = db.get(CalendarPreferences, user.id)
    if preferences is None:
        raise ToolError("Set your time zone first")
    return preferences


# --- reading -------------------------------------------------------------------------------------


def busy_times(db: Session, user: User, first: date, last: date) -> list[Busy]:
    """When the person's main Google calendar is busy, from `first` to `last` inclusive."""
    if last < first:
        raise ToolError("The last day is before the first")
    if (last - first).days >= MAX_RANGE_DAYS:
        raise ToolError(f"Ask about at most {MAX_RANGE_DAYS} days at a time")
    preferences = get_preferences(db, user)
    zone = parse_time_zone(preferences.time_zone)
    start = datetime.combine(first, time(), zone)
    end = datetime.combine(last + timedelta(days=1), time(), zone)
    blocks = with_calendar(
        db, user, lambda api: api.busy(start, end, time_zone=preferences.time_zone)
    )
    return [Busy(b_start.astimezone(zone), b_end.astimezone(zone)) for b_start, b_end in blocks]


# --- writing -------------------------------------------------------------------------------------


def create_session(db: Session, user: User, session: RoutineSession) -> str:
    """Add a session to the DewBetter calendar. Returns the new event's ID."""
    preferences = get_preferences(db, user)
    _check(db, user, session)
    _require_connected(db, user)
    # Chosen here, so repeating a call whose reply was lost can't make a second event. Google
    # allows digits and the letters a to v; a UUID in hex uses only digits and a to f.
    event_id = uuid.uuid4().hex
    event = {"id": event_id, **_event_body(session, preferences)}

    calendar_id = _our_calendar(db, user, preferences)
    try:
        try:
            _insert(db, user, calendar_id, event)
        except google.NotFoundInGoogle:
            # The person deleted the calendar, or connected a different account. Start a new one.
            _forget_calendar(db, user)
            calendar_id = _our_calendar(db, user, preferences)
            _insert(db, user, calendar_id, event)
    except (google.GoogleError, NotConnected) as error:
        _log(db, user, session, CalendarAction.CREATE, calendar_id, None, error)
        raise
    _log(db, user, session, CalendarAction.CREATE, calendar_id, event_id)
    return event_id


def update_session(db: Session, user: User, event_id: str, session: RoutineSession) -> None:
    """Move or rewrite a session DewBetter created."""
    preferences = get_preferences(db, user)
    _check(db, user, session)
    calendar_id = _own_event(db, user, event_id)
    changes = _event_body(session, preferences)
    try:
        with_calendar(db, user, lambda api: api.update_event(calendar_id, event_id, changes))
    except (google.GoogleError, NotConnected) as error:
        _log(db, user, session, CalendarAction.UPDATE, calendar_id, event_id, error)
        raise
    _log(db, user, session, CalendarAction.UPDATE, calendar_id, event_id)


def delete_session(db: Session, user: User, event_id: str) -> None:
    """Remove a session DewBetter created. Already gone counts as done."""
    calendar_id = _own_event(db, user, event_id)
    latest = db.scalars(
        select(CalendarSyncLog)
        .where(CalendarSyncLog.user_id == user.id, CalendarSyncLog.google_event_id == event_id)
        .order_by(CalendarSyncLog.created_at.desc())
    ).first()
    session = RoutineSession(latest.event_date, TimeOfDay(latest.time_of_day), "", ())
    try:
        with_calendar(db, user, lambda api: api.delete_event(calendar_id, event_id))
    except google.NotFoundInGoogle:
        pass
    except (google.GoogleError, NotConnected) as error:
        _log(db, user, session, CalendarAction.DELETE, calendar_id, event_id, error)
        raise
    _log(db, user, session, CalendarAction.DELETE, calendar_id, event_id)


# --- the pieces ----------------------------------------------------------------------------------


def _check(db: Session, user: User, session: RoutineSession) -> None:
    if session.time_of_day not in (TimeOfDay.AM, TimeOfDay.PM):
        raise ToolError("A session is either morning or evening")
    today = datetime.now(parse_time_zone(get_preferences(db, user).time_zone)).date()
    if not today <= session.event_date <= today + timedelta(days=MAX_DAYS_AHEAD):
        raise ToolError(f"Sessions can be planned from today to {MAX_DAYS_AHEAD} days ahead")
    if not 1 <= len(session.product_names) <= MAX_PRODUCTS:
        raise ToolError(f"A session needs 1 to {MAX_PRODUCTS} products")
    for name in (session.routine_name, *session.product_names):
        if not name.strip() or len(name) > MAX_NAME_LENGTH:
            raise ToolError(f"Names must be 1 to {MAX_NAME_LENGTH} characters")
    rule_ids = set(session.schedule_rule_ids)
    owned = set(
        db.scalars(
            select(ProductScheduleRule.id).where(
                ProductScheduleRule.user_id == user.id, ProductScheduleRule.id.in_(rule_ids)
            )
        )
    )
    if owned != rule_ids:
        raise ToolError("Unknown schedule rule")


def _event_body(session: RoutineSession, preferences: CalendarPreferences) -> dict:
    usual = (
        preferences.morning_time
        if session.time_of_day == TimeOfDay.AM
        else preferences.evening_time
    )
    start = datetime.combine(session.event_date, session.start_time or usual)
    end = start + SESSION_LENGTH
    steps = "\n".join(f"{n}. {name}" for n, name in enumerate(session.product_names, 1))
    return {
        "summary": session.routine_name,
        "description": steps,
        # Local times plus the zone's name, so Google handles daylight saving.
        "start": {"dateTime": start.isoformat(), "timeZone": preferences.time_zone},
        "end": {"dateTime": end.isoformat(), "timeZone": preferences.time_zone},
        # It shouldn't make anyone look busy to colleagues, or show them a skincare routine.
        "transparency": "transparent",
        "visibility": "private",
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 0}]},
    }


def _require_connected(db: Session, user: User) -> None:
    connection = get_connection(db, user)
    if connection is None or connection.refresh_token is None:
        raise NotConnected(ended=connection is not None and connection.status == "needs_reconnect")


def _our_calendar(db: Session, user: User, preferences: CalendarPreferences) -> str:
    """The DewBetter calendar's ID, made in the person's account the first time."""
    connection = get_connection(db, user)
    if connection.calendar_id is None:
        calendar_id = with_calendar(
            db, user, lambda api: api.create_calendar(CALENDAR_NAME, preferences.time_zone)
        )
        # Saved at once: if the next step fails, the next try must not make another calendar.
        connection = get_connection(db, user, lock=True)
        connection.calendar_id = calendar_id
        db.commit()
    return connection.calendar_id


def _forget_calendar(db: Session, user: User) -> None:
    get_connection(db, user, lock=True).calendar_id = None
    db.commit()


def _insert(db: Session, user: User, calendar_id: str, event: dict) -> None:
    try:
        with_calendar(db, user, lambda api: api.create_event(calendar_id, event))
    except google.AlreadyExists:
        pass  # our own ID: the first attempt worked and its reply was lost


def _own_event(db: Session, user: User, event_id: str) -> str:
    """The calendar holding an event DewBetter created for this person and hasn't deleted."""
    rows = db.execute(
        select(CalendarSyncLog.action, CalendarSyncLog.google_calendar_id).where(
            CalendarSyncLog.user_id == user.id,
            CalendarSyncLog.google_event_id == event_id,
            CalendarSyncLog.status == SyncStatus.SUCCEEDED,
        )
    ).all()
    actions = {row.action for row in rows}
    if CalendarAction.CREATE not in actions or CalendarAction.DELETE in actions:
        raise UnknownEvent("DewBetter has no such event")
    return rows[0].google_calendar_id


def _log(
    db: Session,
    user: User,
    session: RoutineSession,
    action: CalendarAction,
    calendar_id: str,
    event_id: str | None,
    error: Exception | None = None,
) -> None:
    """One row per rule in the session (or one with no rule), and commit it, so a failure is
    on record even though the caller's request is about to fail."""
    for rule_id in session.schedule_rule_ids or (None,):
        db.add(
            CalendarSyncLog(
                user_id=user.id,
                schedule_rule_id=rule_id,
                google_calendar_id=calendar_id,
                google_event_id=event_id,
                action=action,
                event_date=session.event_date,
                time_of_day=session.time_of_day,
                status=SyncStatus.SUCCEEDED if error is None else SyncStatus.FAILED,
                error_message=None if error is None else getattr(error, "code", "access_ended"),
                created_at=datetime.now(UTC),
            )
        )
    db.commit()
