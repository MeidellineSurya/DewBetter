"""Rate limits, counted in the API process (DECISION_LOG.md D-058).

A sliding window: for each limit and each caller (an address, an account or a user), the times
of their recent requests. A request is refused with 429 and a Retry-After header when the
window is already full. Refused requests aren't counted, so waiting always works.

    @router.post("/login", dependencies=[per_address(LOGIN)])

Limits:
    every request from an address   300 a minute (health and metrics aside)
    signing in                       20 a minute from an address, 10 per 15 minutes per account
    creating an account              10 an hour from an address
    renewing a session               60 a minute from an address
    photo scans                      10 a minute per user (OCR and a model behind each)
    typed scans                      30 a minute per user
    planning a week                  10 an hour per user (the planning model runs up to a minute)
    connecting Google                10 an hour per user; busy times 30 a minute per user
    exporting your data              5 an hour per user; deleting your account 5 an hour per address

Limits live in this process's memory: they reset when the API restarts, and several API
processes would each count separately. That fits this single-process API; a shared store
(Redis, or a table) is the change for more than one. Set RATE_LIMITS_ENABLED=false to turn them
off, e.g. for repeated end-to-end test runs.
"""

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

from fastapi import Depends, HTTPException, Request, status

from app.auth.dependencies import CurrentUser
from app.config import get_settings


@dataclass(frozen=True)
class Limit:
    name: str
    count: int  # requests allowed...
    seconds: int  # ...in any window this long


EVERYTHING = Limit("everything", 300, 60)
LOGIN = Limit("login", 20, 60)
LOGIN_ACCOUNT = Limit("login-account", 10, 15 * 60)
REGISTER = Limit("register", 10, 60 * 60)
REFRESH = Limit("refresh", 60, 60)
PHOTO_SCAN = Limit("photo-scan", 10, 60)
TYPED_SCAN = Limit("typed-scan", 30, 60)
PLAN = Limit("plan", 10, 60 * 60)
GOOGLE_CONNECT = Limit("google-connect", 10, 60 * 60)
BUSY_TIMES = Limit("busy-times", 30, 60)
EXPORT = Limit("export", 5, 60 * 60)
DELETE_ACCOUNT = Limit("delete-account", 5, 60 * 60)

SWEEP_EVERY = 1000  # requests between clearing out callers who have gone quiet


class SlidingWindow:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._lock = Lock()  # requests run in a thread pool
        self._since_sweep = 0

    def hit(self, limit: Limit, caller: str) -> float | None:
        """Count one request. Returns how many seconds to wait if the window is full (the
        request isn't counted then), or None if it may go ahead."""
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault((limit.name, caller), deque())
            while hits and hits[0] <= now - limit.seconds:
                hits.popleft()
            if len(hits) >= limit.count:
                return hits[0] + limit.seconds - now
            hits.append(now)
            self._since_sweep += 1
            if self._since_sweep >= SWEEP_EVERY:
                self._sweep(now)
            return None

    def _sweep(self, now: float) -> None:
        """Forget callers with nothing left in their window, so memory doesn't grow forever.
        The longest window is an hour, so anything older than that is gone either way."""
        self._since_sweep = 0
        quiet = [key for key, hits in self._hits.items() if not hits or hits[-1] <= now - 3600]
        for key in quiet:
            del self._hits[key]

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindow()


def too_many(wait: float) -> HTTPException:
    seconds = max(1, math.ceil(wait))
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Too many requests. Try again in {seconds} seconds.",
        headers={"Retry-After": str(seconds)},
    )


def check(limit: Limit, caller: str) -> None:
    """Refuse the request with 429 if this caller has used up the limit."""
    if not get_settings().rate_limits_enabled:
        return
    wait = limiter.hit(limit, caller)
    if wait is not None:
        raise too_many(wait)


def address(request: Request) -> str:
    """The caller's IP address. Behind a proxy, run uvicorn with --proxy-headers and
    --forwarded-allow-ips set to the proxy, so this is the real client, not the proxy."""
    return request.client.host if request.client else "unknown"


def per_address(limit: Limit):
    """A route dependency limiting each IP address."""

    def dependency(request: Request) -> None:
        check(limit, address(request))

    return Depends(dependency)


def per_user(limit: Limit):
    """A route dependency limiting each signed-in user."""

    def dependency(user: CurrentUser) -> None:
        check(limit, str(user.id))

    return Depends(dependency)
