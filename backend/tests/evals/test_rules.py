"""The AI quality gate's rules (D-066): what counts as worse than the baseline, and how much a
tolerance allows."""

import pytest

from evals.rules import broken_rules, tolerance_needed
from tests.evals.baselines import (
    CI_WEEKS,
    changed,
    planner_baseline,
    planner_run,
    wishes_baseline,
    wishes_run,
)

# --- the wish reader -----------------------------------------------------------------------------


def test_reading_as_well_as_the_baseline_passes() -> None:
    assert broken_rules("wishes", wishes_run(), wishes_baseline()) == []


def test_a_wish_invented_on_the_developers_sentences_always_fails() -> None:
    lenient = wishes_baseline(exact=18, invented=18, stopped_by_checks=18)
    run = wishes_run(invented=1, invented_on_developers=1)
    assert broken_rules("wishes", run, lenient) == [
        "1 invented wish(es) on the developer's sentences; there must be none"
    ]


def test_more_wishes_invented_than_the_baseline_fails() -> None:
    """On the sentences other people wrote, the reader still invents some (D-068): no more than
    the baseline did."""
    assert broken_rules("wishes", wishes_run(invented=2), wishes_baseline()) == [
        "2 wishes invented; at most 0 allowed"
    ]
    assert broken_rules("wishes", wishes_run(invented=2), wishes_baseline(invented=2)) == []


def test_fewer_sentences_read_fails() -> None:
    assert broken_rules("wishes", wishes_run(exact=17), wishes_baseline()) == [
        "17 sentences read exactly; at least 18 needed"
    ]


def test_more_readings_stopped_by_the_checks_fails() -> None:
    """The checks keep a guessing model's extra wishes out of the plan, so nothing is invented
    and every sentence still reads exactly. The gate must still see that the model got worse."""
    assert broken_rules("wishes", wishes_run(stopped_by_checks=11), wishes_baseline()) == [
        "11 readings stopped by the app's checks; at most 4 allowed"
    ]


# --- the planner ---------------------------------------------------------------------------------


def test_planning_as_well_as_the_baseline_passes() -> None:
    assert broken_rules("planner", planner_run(CI_WEEKS), planner_baseline()) == []


def test_planning_better_than_the_baseline_passes() -> None:
    better = planner_run(changed(CI_WEEKS, w8=(2, 2)))
    assert broken_rules("planner", better, planner_baseline()) == []


@pytest.mark.parametrize(
    ("weeks", "broken"),
    [
        ({"w8": None}, "8 weeks finished; at least 9 needed"),
        ({"w1": (3, 2)}, "8 questions on the weeks finished in both; at most 7 allowed"),
        ({"w9": (1, 8)}, "15 turns left out on the weeks finished in both; at most 14 allowed"),
    ],
)
def test_a_worse_plan_fails(weeks: dict, broken: str) -> None:
    worse = planner_run(changed(CI_WEEKS, **weeks))
    assert broken_rules("planner", worse, planner_baseline()) == [broken]


def test_a_lost_week_cant_hide_a_worse_one() -> None:
    """Week 8 doesn't finish, taking its 3 questions out of the totals, and week 1 asks 2 more.
    As totals that's 6 questions against 7. On the 8 weeks finished in both, it's 6 against 4."""
    run = planner_run(changed(CI_WEEKS, w8=None, w1=(4, 2)))
    assert run["metrics"]["questions"] == 6
    assert broken_rules("planner", run, planner_baseline(finished=1)) == [
        "6 questions on the weeks finished in both; at most 4 allowed"
    ]


def test_a_tolerance_allows_that_much_and_no_more() -> None:
    baseline = planner_baseline(finished=1, questions=1)
    within = planner_run(changed(CI_WEEKS, w8=None, w1=(3, 2)))
    assert broken_rules("planner", within, baseline) == []
    beyond = planner_run(changed(CI_WEEKS, w8=None, w2=None, w1=(4, 2)))
    assert broken_rules("planner", beyond, baseline) == [
        "7 weeks finished; at least 8 needed",
        "6 questions on the weeks finished in both; at most 5 allowed",
    ]


def test_the_tolerance_needed_is_how_far_a_run_is_worse() -> None:
    run = planner_run(changed(CI_WEEKS, w8=None, w1=(3, 2), w9=(1, 6)))
    assert tolerance_needed("planner", run, planner_baseline()) == {
        "finished": 1,
        "questions": 1,
        "turns_left_out": 0,  # one fewer: better, so none is needed
    }
    assert tolerance_needed("wishes", wishes_run(exact=16), wishes_baseline()) == {
        "exact": 2,
        "invented": 0,
        "stopped_by_checks": 0,
    }
