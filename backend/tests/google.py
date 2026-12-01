"""A stand-in for Google: OAuth plus the few Calendar calls DewBetter makes, held in memory.

Follows Google's documented rules where they matter: exact redirect addresses, PKCE, one-time
codes, invalid_grant, client-supplied event IDs, 409 on a repeated ID, and 404 or 410 for what
isn't there. Used by the tests, and by scripts/fake_google.py for trying the app by hand.
"""

import base64
import hashlib
import json
import re
import secrets
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

import httpx2 as httpx

CLIENT_ID = "fake-client-id"
CLIENT_SECRET = "fake-client-secret"
REDIRECT_URI = "http://localhost:8000/calendar/google/callback"
SCOPES = {
    "https://www.googleapis.com/auth/calendar.freebusy",
    "https://www.googleapis.com/auth/calendar.app.created",
}


class FakeGoogle:
    def __init__(self) -> None:
        self.codes: dict[str, dict] = {}  # one-time code -> what was asked and granted
        self.refresh_tokens: dict[str, set[str]] = {}  # refresh token -> scopes
        self.access_tokens: dict[str, str] = {}  # access token -> its refresh token
        self.calendars: dict[str, dict[str, dict]] = {}  # calendar ID -> event ID -> event
        self.calendar_names: dict[str, str] = {}
        self.deleted_events: set[str] = set()
        self.busy: list[dict] = []
        self.calls: list[str] = []  # "POST /calendars", without tokens
        self.refreshes = 0
        self.expires_in = 3599  # seconds each access token says it lasts
        self.revoked: list[str] = []
        # What to do instead of the next calendar calls: a response, or an exception to raise.
        self.next_calendar: list[httpx.Response | Exception] = []
        # The call is carried out, but its reply is lost on the way back.
        self.lose_next_reply = False

    # --- what the person does in the browser ---

    def consent(self, authorization_url: str, granted: set[str] | None = None) -> str:
        """The person presses Allow. Returns where Google sends the browser."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(authorization_url).query).items()}
        assert query["client_id"] == CLIENT_ID
        assert query["redirect_uri"] == REDIRECT_URI
        assert query["response_type"] == "code"
        assert (query["access_type"], query["prompt"]) == ("offline", "consent")
        assert query["code_challenge_method"] == "S256"
        code = secrets.token_urlsafe(16)
        self.codes[code] = {
            "challenge": query["code_challenge"],
            "scopes": set(query["scope"].split()) if granted is None else granted,
        }
        return f"{REDIRECT_URI}?{urlencode({'state': query['state'], 'code': code})}"

    def deny(self, authorization_url: str) -> str:
        state = parse_qs(urlsplit(authorization_url).query)["state"][0]
        return f"{REDIRECT_URI}?{urlencode({'error': 'access_denied', 'state': state})}"

    def end_access(self) -> None:
        """The person removed DewBetter in their Google Account, or access expired."""
        self.refresh_tokens.clear()
        self.access_tokens.clear()

    def expire_access_tokens(self) -> None:
        self.access_tokens.clear()

    # --- HTTP ---

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/token"):
            return self._token({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        if path.endswith("/revoke"):
            return self._revoke(parse_qs(request.content.decode())["token"][0])
        return self._calendar(request, unquote(path.split("/calendar/v3", 1)[-1]))

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if (form["client_id"], form["client_secret"]) != (CLIENT_ID, CLIENT_SECRET):
            return httpx.Response(401, json={"error": "invalid_client"})
        if form["grant_type"] == "authorization_code":
            grant = self.codes.pop(form["code"], None)
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            good = grant and grant["challenge"] == challenge
            if not good or form["redirect_uri"] != REDIRECT_URI:
                return httpx.Response(400, json={"error": "invalid_grant"})
            refresh_token = f"refresh-{secrets.token_hex(8)}"
            self.refresh_tokens[refresh_token] = grant["scopes"]
            return self._tokens(refresh_token, include_refresh=True)
        self.refreshes += 1
        if form["refresh_token"] not in self.refresh_tokens:
            return httpx.Response(400, json={"error": "invalid_grant"})
        return self._tokens(form["refresh_token"], include_refresh=False)

    def _tokens(self, refresh_token: str, include_refresh: bool) -> httpx.Response:
        access_token = f"access-{secrets.token_hex(8)}"
        self.access_tokens[access_token] = refresh_token
        body = {
            "access_token": access_token,
            "expires_in": self.expires_in,
            "scope": " ".join(sorted(self.refresh_tokens[refresh_token])),
            "token_type": "Bearer",
        }
        if include_refresh:
            body["refresh_token"] = refresh_token
        return httpx.Response(200, json=body)

    def _revoke(self, token: str) -> httpx.Response:
        refresh_token = self.access_tokens.get(token, token)
        self.revoked.append(refresh_token)
        if self.refresh_tokens.pop(refresh_token, None) is None:
            return httpx.Response(400, json={"error": "invalid_token"})
        for access, owner in list(self.access_tokens.items()):
            if owner == refresh_token:
                del self.access_tokens[access]
        return httpx.Response(200)

    def _calendar(self, request: httpx.Request, path: str) -> httpx.Response:
        self.calls.append(f"{request.method} {path}")
        if self.next_calendar:
            outcome = self.next_calendar.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        token = request.headers["Authorization"].removeprefix("Bearer ")
        if token not in self.access_tokens:
            return problem(401, "authError")
        reply = self._answer(request, path)
        if self.lose_next_reply:
            self.lose_next_reply = False
            raise httpx.ReadTimeout("reply lost")
        return reply

    def _answer(self, request: httpx.Request, path: str) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        if path == "/freeBusy":
            assert body["items"] == [{"id": "primary"}]  # never anyone else's calendar
            return httpx.Response(200, json={"calendars": {"primary": {"busy": self.busy}}})
        if path == "/calendars":
            calendar_id = f"{secrets.token_hex(6)}@group.calendar.google.com"
            self.calendars[calendar_id] = {}
            self.calendar_names[calendar_id] = body["summary"]
            return httpx.Response(200, json={"id": calendar_id, "summary": body["summary"]})
        _, _, calendar_id, *rest = path.split("/")
        if calendar_id not in self.calendars:
            return problem(404, "notFound")
        events = self.calendars[calendar_id]
        if not rest:
            del self.calendars[calendar_id]
            return httpx.Response(204)
        if len(rest) == 1:
            assert re.fullmatch(r"[a-v0-9]{5,1024}", body["id"]), body["id"]
            if body["id"] in events:
                return problem(409, "duplicate")
            events[body["id"]] = body
            return httpx.Response(200, json=body)
        event_id = rest[1]
        if event_id in self.deleted_events:
            return problem(410, "deleted")
        if event_id not in events:
            return problem(404, "notFound")
        if request.method == "DELETE":
            del events[event_id]
            self.deleted_events.add(event_id)
            return httpx.Response(204)
        events[event_id] |= body
        return httpx.Response(200, json=events[event_id])


def problem(status: int, reason: str) -> httpx.Response:
    """An error the way the Calendar API words it."""
    return httpx.Response(status, json={"error": {"code": status, "errors": [{"reason": reason}]}})
