"""Checks every request goes through before reaching a route (DECISION_LOG.md D-058).

BodySizeLimit       refuses bodies bigger than any route accepts, before reading them
limit_everything    the per-address rate limit on every request
RedactQueryStrings  keeps the query strings of some paths out of the access log
"""

import logging

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings
from app.security import rate_limit

# Requests that skip the per-address limit: a load balancer may check health often.
UNLIMITED_PATHS = ("/health", "/metrics")
# Paths whose query strings carry something secret, such as Google's one-time sign-in code.
REDACTED_PATHS = ("/calendar/google/callback",)
UPLOAD_PATHS = ("/scans",)  # the only multipart route: a label photo
MULTIPART_OVERHEAD = 64 * 1024  # form boundaries and headers around the photo


def _too_large(limit: int) -> JSONResponse:
    return JSONResponse(
        {"detail": f"The request body is too large (at most {limit // 1024} KB)."},
        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
    )


class BodySizeLimit:
    """Refuses a body over the limit: at once, when it says its length up front, or as soon as
    it passes the limit, when it's sent in chunks. So an oversized body is never held in
    memory. JSON bodies are small; only the photo upload gets the upload limit.

    Written as plain ASGI middleware because it has to see the body as it arrives.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def limit_for(self, scope: Scope) -> int:
        settings = get_settings()
        if scope["method"] == "POST" and scope["path"] in UPLOAD_PATHS:
            return settings.max_upload_bytes + MULTIPART_OVERHEAD
        return settings.max_json_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope)
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await _too_large(limit)(scope, receive, send)
            return

        received = 0

        async def counted() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # FastAPI passes an HTTPException from reading the body straight through.
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        f"The request body is too large (at most {limit // 1024} KB).",
                    )
            return message

        await self.app(scope, counted, send)


async def limit_everything(request: Request, call_next):
    """The per-address limit on every request, health and metrics aside."""
    if not request.url.path.startswith(UNLIMITED_PATHS):
        try:
            rate_limit.check(rate_limit.EVERYTHING, rate_limit.address(request))
        except HTTPException as refused:
            return JSONResponse(
                {"detail": refused.detail}, status_code=refused.status_code, headers=refused.headers
            )
    return await call_next(request)


class RedactQueryStrings(logging.Filter):
    """Uvicorn's access log records each request's path with its query string. For the paths
    above, the query string is replaced, so a sign-in code never lands in a log file."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        # uvicorn.access logs (client address, method, path with query, HTTP version, status).
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
            path, has_query, _ = args[2].partition("?")
            if has_query and path in REDACTED_PATHS:
                record.args = (args[0], args[1], f"{path}?[redacted]", args[3], args[4])
        return True


def redact_access_log() -> None:
    """Add the filter to uvicorn's access log, once however many apps are created."""
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactQueryStrings) for f in access.filters):
        access.addFilter(RedactQueryStrings())
