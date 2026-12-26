"""The demo's rate limits (DECISION_LOG.md D-071), counted by the API's own SlidingWindow (D-058).

Per visitor, one IP address:
    every request      60 a minute    (a page load is three or four: the page, CSS, script)
    checks             10 a minute
    photo checks        5 a minute
For everyone together:
    checks            120 a minute
    photo checks       20 a minute    (Tesseract and the model share the server's two cores)

The visitor's address is the real one only because uvicorn trusts X-Forwarded-For from Caddy
and nobody else (--forwarded-allow-ips). Each visitor's limits are checked before everyone's,
so one visitor retrying past their own limit can't use up everyone else's.
"""

from app.security.rate_limit import Limit, check

VISITOR_REQUESTS = Limit("demo-visitor-requests", 60, 60)
VISITOR_CHECKS = Limit("demo-visitor-checks", 10, 60)
VISITOR_PHOTOS = Limit("demo-visitor-photos", 5, 60)
ALL_CHECKS = Limit("demo-all-checks", 120, 60)
ALL_PHOTOS = Limit("demo-all-photos", 20, 60)

EVERYONE = "everyone"  # the caller name the overall limits are counted under


def allow_request(visitor: str) -> None:
    """Raises a 429 HTTPException when this visitor has sent too many requests."""
    check(VISITOR_REQUESTS, visitor)


def allow_check(visitor: str, *, photo: bool) -> None:
    """Raises a 429 HTTPException when this visitor, or everyone together, has used up a check
    limit. A photo counts as a check and as a photo check."""
    check(VISITOR_CHECKS, visitor)
    if photo:
        check(VISITOR_PHOTOS, visitor)
    check(ALL_CHECKS, EVERYONE)
    if photo:
        check(ALL_PHOTOS, EVERYONE)
