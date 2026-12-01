"""A person's connection to Google: starting, finishing, using and ending it.

Connecting takes three steps (DECISION_LOG.md D-051):

1. The signed-in app asks to start and opens Google's consent page in the system browser.
2. Google sends the browser back to our callback, which only passes the answer on to the app.
3. The signed-in app hands the answer in, and only then is it exchanged for tokens.

Step 3 is what ties Google's answer to the right DewBetter account. If the callback finished
the job by itself, someone could start connecting, send the consent link to another person,
and end up with that person's calendar on their own account.
"""

import hashlib
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.calendar import google
from app.calendar.crypto import TokenDecryptionError, decrypt, encrypt
from app.config import get_settings
from app.models import GoogleConnectAttempt, GoogleConnection, User
from app.models.choices import GoogleConnectionStatus as Status

# Renew an access token slightly early, so it can't expire on its way to Google.
_EXPIRY_MARGIN = timedelta(seconds=60)


class NotConfigured(Exception):
    """This server has no Google client, or no encryption key."""


class BadReturnUrl(Exception):
    """The app asked for Google's answer to go somewhere that isn't the app."""


class UnknownAttempt(Exception):
    """No such sign-in in progress for this person: expired, already used, or someone else's."""


class MissingPermissions(Exception):
    """The person unticked a permission on Google's consent screen."""


class NotConnected(Exception):
    """There is no working connection. `ended` means there was one, and Google ended it."""

    def __init__(self, ended: bool) -> None:
        super().__init__("google access ended" if ended else "not connected")
        self.ended = ended


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def get_connection(db: Session, user: User, lock: bool = False) -> GoogleConnection | None:
    return db.get(GoogleConnection, user.id, with_for_update=lock, populate_existing=lock)


# --- connecting ----------------------------------------------------------------------------------


def start(db: Session, user: User, return_url: str) -> str:
    """Begin connecting. Returns Google's consent page for the app to open."""
    settings = get_settings()
    if not settings.google_configured:
        raise NotConfigured()
    allowed = return_url.startswith(settings.allowed_return_prefixes)
    if not allowed or not return_url.isprintable() or any(c in return_url for c in " ?#\\"):
        raise BadReturnUrl()

    # One sign-in at a time per person; clear out everyone's abandoned ones too.
    db.execute(
        delete(GoogleConnectAttempt).where(
            (GoogleConnectAttempt.user_id == user.id)
            | (GoogleConnectAttempt.expires_at < datetime.now(UTC))
        )
    )
    state, verifier = secrets.token_urlsafe(32), google.new_code_verifier()
    db.add(
        GoogleConnectAttempt(
            user_id=user.id,
            state_hash=_hash(state),
            code_verifier=encrypt(verifier),
            return_url=return_url,
            expires_at=datetime.now(UTC) + timedelta(minutes=settings.google_connect_ttl_minutes),
        )
    )
    db.commit()
    return google.authorization_url(state, verifier)


def _attempt(db: Session, state: str, lock: bool = False) -> GoogleConnectAttempt | None:
    query = select(GoogleConnectAttempt).where(
        GoogleConnectAttempt.state_hash == _hash(state),
        GoogleConnectAttempt.expires_at >= datetime.now(UTC),
    )
    return db.scalar(query.with_for_update() if lock else query)


def app_url_for(db: Session, state: str, code: str | None, error: str | None) -> str:
    """Where the callback sends the browser: back to the app, with Google's answer."""
    attempt = _attempt(db, state)
    if attempt is None:
        raise UnknownAttempt()
    if code and not error:
        answer = {"state": state, "code": code}
    else:
        # access_denied is the person saying no; anything else is lumped together.
        answer = {"state": state, "error": "denied" if error == "access_denied" else "failed"}
    return f"{attempt.return_url}?{urlencode(answer)}"


def complete(db: Session, user: User, state: str, code: str) -> GoogleConnection:
    """Finish connecting, for the person who started it."""
    if not get_settings().google_configured:
        raise NotConfigured()
    attempt = _attempt(db, state, lock=True)
    if attempt is None or attempt.user_id != user.id:
        db.rollback()
        raise UnknownAttempt()
    verifier = decrypt(attempt.code_verifier)
    db.delete(attempt)
    db.commit()  # used up, whatever Google says next

    tokens = google.exchange_code(code, verifier)
    if not set(google.SCOPES) <= set(tokens.scopes):
        google.revoke(tokens.refresh_token or tokens.access_token)
        raise MissingPermissions()
    if tokens.refresh_token is None:
        raise google.GoogleRefused("no_refresh_token")

    connection = get_connection(db, user, lock=True)
    if connection is None:
        connection = GoogleConnection(user_id=user.id)
        db.add(connection)
    connection.status = Status.CONNECTED
    connection.refresh_token = encrypt(tokens.refresh_token)
    _store_access_token(connection, tokens)
    connection.connected_at = datetime.now(UTC)
    db.commit()
    return connection


# --- using ---------------------------------------------------------------------------------------


def _store_access_token(connection: GoogleConnection, tokens: google.Tokens) -> None:
    connection.access_token = encrypt(tokens.access_token)
    connection.access_token_expires_at = datetime.now(UTC) + timedelta(seconds=tokens.expires_in)
    if tokens.scopes:
        connection.granted_scopes = list(tokens.scopes)


def _wipe(connection: GoogleConnection, status: Status) -> None:
    connection.status = status
    connection.refresh_token = None
    connection.access_token = None
    connection.access_token_expires_at = None


def _access_token(db: Session, user: User, rejected: str | None = None) -> str:
    """A usable access token, renewed if it's about to expire or if Google just rejected it.

    The row stays locked while renewing, so two requests at once don't both renew.
    """
    connection = get_connection(db, user, lock=True)
    if connection is None or connection.status != Status.CONNECTED:
        ended = connection is not None and connection.status == Status.NEEDS_RECONNECT
        db.rollback()
        raise NotConnected(ended=ended)
    try:
        if connection.access_token is not None:
            token = decrypt(connection.access_token)
            fresh = connection.access_token_expires_at > datetime.now(UTC) + _EXPIRY_MARGIN
            if fresh and token != rejected:
                db.commit()  # releases the lock
                return token
        tokens = google.refresh(decrypt(connection.refresh_token))
    except (google.AccessEnded, TokenDecryptionError):
        # Either Google ended it, or our key changed. Both need the person to connect again.
        _wipe(connection, Status.NEEDS_RECONNECT)
        db.commit()
        raise NotConnected(ended=True) from None
    except google.GoogleError:
        db.rollback()
        raise
    _store_access_token(connection, tokens)
    if tokens.refresh_token is not None:
        connection.refresh_token = encrypt(tokens.refresh_token)
    db.commit()
    return tokens.access_token


def with_calendar[Result](
    db: Session, user: User, work: Callable[[google.CalendarApi], Result]
) -> Result:
    """Run `work` with a working access token; if Google rejects the token, renew it once."""
    token = _access_token(db, user)
    try:
        return work(google.CalendarApi(token))
    except google.TokenRejected:
        token = _access_token(db, user, rejected=token)
        return work(google.CalendarApi(token))


def check(db: Session, user: User) -> None:
    """Find out whether Google has ended access, so the status shown is true. Only asks Google
    when the access token is due for renewal, about once an hour. An outage changes nothing."""
    connection = get_connection(db, user)
    if connection is None or connection.status != Status.CONNECTED:
        return
    if not get_settings().google_configured:
        return
    try:
        _access_token(db, user)
    except (NotConnected, google.GoogleError):
        pass  # NotConnected has already been recorded on the row


# --- ending --------------------------------------------------------------------------------------


def disconnect(db: Session, user: User, remove_calendar: bool) -> tuple[bool, bool]:
    """End the connection. Returns (calendar removed, Google confirmed that access ended).

    The calendar goes first, because afterwards we can't delete anything. If that fails the
    connection is kept, so the person can try again.
    """
    connection = get_connection(db, user)
    if connection is None or connection.status == Status.DISCONNECTED:
        raise NotConnected(ended=False)

    removed = False
    if connection.status == Status.CONNECTED and remove_calendar and connection.calendar_id:
        calendar_id = connection.calendar_id
        try:
            with_calendar(db, user, lambda api: api.delete_calendar(calendar_id))
        except google.NotFoundInGoogle:
            pass  # already gone, which is what was asked for
        removed = True

    connection = get_connection(db, user, lock=True)
    access_ended = connection.status != Status.CONNECTED
    if connection.refresh_token is not None:
        try:
            access_ended = google.revoke(decrypt(connection.refresh_token))
        except TokenDecryptionError:
            access_ended = False
    if removed:
        connection.calendar_id = None
    _wipe(connection, Status.DISCONNECTED)
    db.commit()
    return removed, access_ended
