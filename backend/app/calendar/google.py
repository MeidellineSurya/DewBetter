"""Google's OAuth 2.0 and Calendar v3 endpoints, called directly over HTTP.

Only the calls DewBetter needs, so each one can be read in full. Nothing here touches the
database, and no token or response body is ever put in an exception message or a log.
"""

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote, urlencode

import httpx2 as httpx

from app.config import get_settings

# When the person is busy, as time ranges: no titles, places or guests.
FREEBUSY_SCOPE = "https://www.googleapis.com/auth/calendar.freebusy"
# Make a calendar of our own and manage the events on it. Their other calendars stay closed.
APP_CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.app.created"
SCOPES = (FREEBUSY_SCOPE, APP_CALENDAR_SCOPE)

# Tests and the fake Google swap this in (an httpx MockTransport); None means the network.
transport: httpx.BaseTransport | None = None
sleep = time.sleep  # replaced in tests so retries don't wait

RETRY_DELAYS = (0.5, 1.0, 2.0)
_RATE_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded"}


class GoogleError(Exception):
    """Base class. `code` is a short, safe reason to store or show; never a response body."""

    code = "google_error"


class AccessEnded(GoogleError):
    """Google no longer accepts the refresh token: expired, revoked or unused for too long.
    Only the person can fix it, by connecting again."""

    code = "access_ended"


class TokenRejected(GoogleError):
    """The access token was refused (401). A fresh one may work."""

    code = "token_rejected"


class NotFoundInGoogle(GoogleError):
    """The calendar or event isn't there any more (404 or 410)."""

    code = "not_found"


class AlreadyExists(GoogleError):
    code = "already_exists"


class GoogleUnavailable(GoogleError):
    """Google couldn't be reached, or kept asking us to slow down. Worth trying again later."""

    code = "unavailable"


class GoogleRefused(GoogleError):
    """Google understood and said no, e.g. a wrong client secret or a malformed request."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.code = f"refused_{reason}"[:60]


# --- OAuth ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tokens:
    access_token: str
    expires_in: int  # seconds
    refresh_token: str | None  # only sent the first time, or with prompt=consent
    scopes: tuple[str, ...]  # what the person actually granted


def new_code_verifier() -> str:
    return secrets.token_urlsafe(64)  # 86 characters; PKCE allows 43 to 128


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorization_url(state: str, verifier: str) -> str:
    """Google's consent page. `offline` plus `consent` makes Google send a refresh token."""
    settings = get_settings()
    query = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": code_challenge(verifier),
        "code_challenge_method": "S256",
    }
    return f"{settings.google_auth_url}?{urlencode(query)}"


def exchange_code(code: str, verifier: str) -> Tokens:
    return _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": get_settings().google_redirect_uri,
        }
    )


def refresh(refresh_token: str) -> Tokens:
    return _token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})


def revoke(token: str) -> bool:
    """Ask Google to end the grant. False if that couldn't be confirmed."""
    try:
        with _client() as client:
            response = client.post(get_settings().google_revoke_url, data={"token": token})
    except httpx.HTTPError:
        return False
    return response.status_code == 200


def _client() -> httpx.Client:
    return httpx.Client(timeout=get_settings().google_timeout_seconds, transport=transport)


def _token_request(form: dict[str, str]) -> Tokens:
    settings = get_settings()
    credentials = {
        "client_id": settings.google_client_id,
        "client_secret": settings.google_client_secret.get_secret_value(),
    }
    try:
        with _client() as client:
            response = client.post(settings.google_token_url, data=form | credentials)
    except httpx.HTTPError as error:
        raise GoogleUnavailable() from error
    if response.status_code == 429 or response.status_code >= 500:
        raise GoogleUnavailable()
    try:
        body = response.json()
        if response.status_code != 200:
            if body.get("error") == "invalid_grant":
                raise AccessEnded()
            raise GoogleRefused(str(body.get("error", response.status_code)))
        return Tokens(
            access_token=body["access_token"],
            expires_in=int(body["expires_in"]),
            refresh_token=body.get("refresh_token"),
            scopes=tuple(body.get("scope", "").split()),
        )
    except (ValueError, KeyError, AttributeError) as error:
        raise GoogleRefused("unexpected_reply") from error


# --- Calendar ------------------------------------------------------------------------------------


class CalendarApi:
    """Calendar v3 for one access token."""

    def __init__(self, access_token: str) -> None:
        self._headers = {"Authorization": f"Bearer {access_token}"}

    def busy(
        self, start: datetime, end: datetime, time_zone: str
    ) -> list[tuple[datetime, datetime]]:
        """When the person's main calendar is busy. Google sends time ranges and nothing else."""
        body = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "timeZone": time_zone,
            "items": [{"id": "primary"}],
        }
        reply = self._call("POST", "/freeBusy", body)
        [calendar] = reply["calendars"].values()
        if calendar.get("errors"):
            raise GoogleRefused(str(calendar["errors"][0].get("reason", "freebusy")))
        return [
            (datetime.fromisoformat(block["start"]), datetime.fromisoformat(block["end"]))
            for block in calendar.get("busy", [])
        ]

    def create_calendar(self, name: str, time_zone: str) -> str:
        # Not retried after a lost reply: a second try could make a second calendar.
        body = {"summary": name, "timeZone": time_zone}
        return self._call("POST", "/calendars", body, repeatable=False)["id"]

    def delete_calendar(self, calendar_id: str) -> None:
        self._call("DELETE", f"/calendars/{_path(calendar_id)}")

    def create_event(self, calendar_id: str, event: dict) -> None:
        """`event` carries its own id, so repeating a call whose reply was lost is safe."""
        self._call("POST", f"/calendars/{_path(calendar_id)}/events", event)

    def update_event(self, calendar_id: str, event_id: str, changes: dict) -> None:
        self._call("PATCH", f"/calendars/{_path(calendar_id)}/events/{_path(event_id)}", changes)

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        self._call("DELETE", f"/calendars/{_path(calendar_id)}/events/{_path(event_id)}")

    def _call(
        self, method: str, path: str, body: dict | None = None, repeatable: bool = True
    ) -> dict:
        """One call, waiting and trying again while Google is busy or asks us to slow down."""
        url = get_settings().google_calendar_api_url + path
        for delay in (*RETRY_DELAYS, None):
            try:
                with _client() as client:
                    response = client.request(method, url, json=body, headers=self._headers)
            except httpx.HTTPError as error:
                if delay is None or not repeatable:
                    raise GoogleUnavailable() from error
                sleep(delay)
                continue
            if response.is_success:
                return response.json() if response.content else {}
            slow_down = response.status_code == 429 or (
                response.status_code == 403 and _reason(response) in _RATE_LIMIT_REASONS
            )
            if slow_down or (response.status_code >= 500 and repeatable):
                if delay is None:
                    raise GoogleUnavailable()
                sleep(delay)
                continue
            raise _error(response)
        raise AssertionError("unreachable: the last attempt returns or raises")


def _path(value: str) -> str:
    return quote(value, safe="")


def _reason(response: httpx.Response) -> str:
    """Google's short reason, e.g. "rateLimitExceeded"; the status code if there isn't one."""
    try:
        return str(response.json()["error"]["errors"][0]["reason"])
    except (ValueError, KeyError, IndexError, TypeError):
        return str(response.status_code)


def _error(response: httpx.Response) -> GoogleError:
    match response.status_code:
        case 401:
            return TokenRejected()
        case 404 | 410:
            return NotFoundInGoogle()
        case 409:
            return AlreadyExists()
        case status if status >= 500:
            return GoogleUnavailable()
    return GoogleRefused(_reason(response))
