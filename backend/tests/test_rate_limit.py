"""The sliding-window rate limiter, with a clock the test moves (app/security/rate_limit.py)."""

from app.security.rate_limit import Limit, SlidingWindow

THREE_A_MINUTE = Limit("test", 3, 60)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_limit_then_a_wait_then_room_again() -> None:
    clock = Clock()
    window = SlidingWindow(clock)
    assert [window.hit(THREE_A_MINUTE, "a") for _ in range(3)] == [None, None, None]

    clock.now += 20
    assert window.hit(THREE_A_MINUTE, "a") == 40  # the first request leaves the window at 60

    clock.now += 40
    assert window.hit(THREE_A_MINUTE, "a") is None


def test_refused_requests_dont_count() -> None:
    clock = Clock()
    window = SlidingWindow(clock)
    for _ in range(3):
        window.hit(THREE_A_MINUTE, "a")
    for _ in range(10):  # hammering while blocked doesn't push the wait back
        window.hit(THREE_A_MINUTE, "a")
    clock.now += 60
    assert window.hit(THREE_A_MINUTE, "a") is None


def test_callers_and_limits_are_counted_apart() -> None:
    window = SlidingWindow(Clock())
    for _ in range(3):
        window.hit(THREE_A_MINUTE, "a")
    assert window.hit(THREE_A_MINUTE, "b") is None
    assert window.hit(Limit("other", 3, 60), "a") is None


def test_quiet_callers_are_forgotten() -> None:
    clock = Clock()
    window = SlidingWindow(clock)
    window.hit(THREE_A_MINUTE, "gone")
    clock.now += 3601
    for _ in range(1000):
        window.hit(Limit("busy", 10_000, 60), "busy")
    assert ("test", "gone") not in window._hits
