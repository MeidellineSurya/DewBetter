"""The demo's rate limits: per visitor, and for everyone together."""

from fastapi import HTTPException

from app.demo import limits
from app.security import rate_limit
from app.security.rate_limit import Limit


def refused(call) -> bool:
    try:
        call()
    except HTTPException as error:
        assert error.status_code == 429
        assert int(error.headers["Retry-After"]) >= 1
        return True
    return False


def test_a_visitor_gets_ten_checks_a_minute() -> None:
    for _ in range(10):
        limits.allow_check("203.0.113.1", photo=False)
    assert refused(lambda: limits.allow_check("203.0.113.1", photo=False))


def test_a_visitor_gets_five_photo_checks_a_minute() -> None:
    for _ in range(5):
        limits.allow_check("203.0.113.1", photo=True)
    assert refused(lambda: limits.allow_check("203.0.113.1", photo=True))
    # A pasted list is still allowed: it costs no OCR and no model.
    limits.allow_check("203.0.113.1", photo=False)


def test_one_visitors_limit_leaves_others_alone() -> None:
    for _ in range(10):
        limits.allow_check("203.0.113.1", photo=False)
    limits.allow_check("203.0.113.2", photo=False)


def test_everyone_together_gets_twenty_photo_checks_a_minute() -> None:
    for visitor in range(20):
        limits.allow_check(f"198.51.100.{visitor}", photo=True)
    assert refused(lambda: limits.allow_check("198.51.100.99", photo=True))


def test_everyone_together_gets_120_checks_a_minute() -> None:
    for visitor in range(120):
        limits.allow_check(f"198.51.100.{visitor}", photo=False)
    assert refused(lambda: limits.allow_check("198.51.100.200", photo=False))


def test_a_visitor_over_their_limit_doesnt_use_up_everyone_elses() -> None:
    for _ in range(10):
        limits.allow_check("203.0.113.1", photo=False)
    for _ in range(200):
        refused(lambda: limits.allow_check("203.0.113.1", photo=False))
    # The 200 refused retries never reached the overall limit, so 110 more visitors fit.
    for visitor in range(110):
        limits.allow_check(f"198.51.100.{visitor}", photo=False)


def test_a_visitor_gets_sixty_requests_a_minute() -> None:
    for _ in range(60):
        limits.allow_request("203.0.113.1")
    assert refused(lambda: limits.allow_request("203.0.113.1"))


def test_the_demo_counts_its_limits_apart_from_the_apis() -> None:
    def names(module) -> set[str]:
        return {value.name for value in vars(module).values() if isinstance(value, Limit)}

    assert len(names(limits)) == 5
    assert not names(limits) & names(rate_limit)
