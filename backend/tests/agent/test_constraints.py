"""The plan rules, checked without any model (app/agent/constraints.py)."""

from datetime import datetime, time, timedelta

from app.agent.constraints import check, free_times, nearby_free_time, turns_due
from app.agent.problem import Slot
from tests.agent.factories import (
    DAY,
    MONDAY,
    ZONE,
    busy,
    clash,
    codes,
    draft,
    every,
    problem,
    rule,
    slot,
    slots,
)

CREAM = rule("r1", "Barrier cream")  # every evening
RETINOL = rule("r2", "Retinol serum", kind="every_n_days", every=2)
TONER = rule("r3", "AHA toner", kind="times_per_week", times=2)


# --- how often ---------------------------------------------------------------------------------


def test_a_daily_product_every_evening_is_complete() -> None:
    assert check(problem(CREAM), draft(r1=every("pm"))) == []


def test_a_missing_evening_is_reported_where_it_belongs() -> None:
    issues = check(problem(CREAM), draft(r1=every("pm") - slots("Wed pm")))
    assert codes(issues) == [("missing", "r1", str(slot("Wed pm")))]


def test_a_product_in_the_wrong_part_of_the_day() -> None:
    issues = check(problem(CREAM), draft(r1=every("pm") | slots("Tue am")))
    assert codes(issues) == [("wrong_part", "r1", str(slot("Tue am")))]


def test_both_means_morning_and_evening() -> None:
    moisturiser = rule("r1", "Moisturiser", when="both")
    assert check(problem(moisturiser), draft(r1=every("am") | every("pm"))) == []
    issues = check(problem(moisturiser), draft(r1=(every("am") | every("pm")) - slots("Fri am")))
    assert codes(issues) == [("missing", "r1", str(slot("Fri am")))]


def test_either_means_one_part_a_day_of_the_planners_choosing() -> None:
    vitamin_c = rule("r1", "Vitamin C", when="either")
    mixed = slots("Mon am", "Tue pm", "Wed am", "Thu am", "Fri pm", "Sat am", "Sun am")
    assert check(problem(vitamin_c), draft(r1=mixed)) == []
    issues = check(problem(vitamin_c), draft(r1=mixed | slots("Mon pm")))
    assert codes(issues) == [("twice_a_day", "r1", str(DAY["Mon"]))]


def test_set_weekdays_only_on_those_days() -> None:
    exfoliant = rule("r1", "Exfoliant", kind="weekdays", weekdays=(0, 3))  # Mon, Thu
    assert check(problem(exfoliant), draft(r1=slots("Mon pm", "Thu pm"))) == []
    issues = check(problem(exfoliant), draft(r1=slots("Mon pm", "Tue pm")))
    assert codes(issues) == [
        ("missing", "r1", str(slot("Thu pm"))),
        ("not_due", "r1", str(DAY["Tue"])),
    ]


def test_every_other_day_without_history_has_four_turns() -> None:
    assert turns_due(problem(RETINOL), RETINOL) == 4
    assert check(problem(RETINOL), draft(r2=slots("Mon pm", "Wed pm", "Fri pm", "Sun pm"))) == []


def test_every_other_day_counts_from_the_last_use_before_the_plan() -> None:
    sunday_before = DAY["Mon"] - timedelta(days=1)
    used_sunday = rule("r2", "Retinol serum", kind="every_n_days", every=2, last_used=sunday_before)
    week = problem(used_sunday)
    assert turns_due(week, used_sunday) == 3  # Tue, Thu, Sat

    issues = check(week, draft(r2=slots("Mon pm", "Wed pm", "Fri pm")))
    assert codes(issues) == [("too_close", "r2", str(DAY["Mon"]))]
    assert check(week, draft(r2=slots("Tue pm", "Thu pm", "Sat pm"))) == []
    # Any three days at least two apart will do, not only the earliest.
    assert check(week, draft(r2=slots("Tue pm", "Thu pm", "Sun pm"))) == []


def test_every_other_day_too_close_too_few_and_too_many() -> None:
    week = problem(RETINOL)
    assert codes(check(week, draft(r2=slots("Mon pm", "Tue pm", "Thu pm", "Sat pm")))) == [
        ("too_close", "r2", str(DAY["Tue"]))
    ]
    assert codes(check(week, draft(r2=slots("Mon pm", "Wed pm")))) == [("too_few", "r2", "None")]


def test_a_few_times_a_week_is_exact_and_spread_out() -> None:
    week = problem(TONER)
    assert check(week, draft(r3=slots("Tue pm", "Fri pm"))) == []
    assert codes(check(week, draft(r3=slots("Tue pm", "Wed pm")))) == [
        ("too_close", "r3", str(DAY["Wed"]))
    ]
    assert codes(check(week, draft(r3=slots("Mon pm", "Wed pm", "Fri pm")))) == [
        ("too_many", "r3", "None")
    ]


def test_four_times_a_week_may_use_consecutive_days() -> None:
    often = rule("r1", "Toner", kind="times_per_week", times=4)
    assert check(problem(often), draft(r1=slots("Mon pm", "Tue pm", "Thu pm", "Fri pm"))) == []


# --- clashes -----------------------------------------------------------------------------------


def test_never_together_products_are_kept_off_the_same_day() -> None:
    week = problem(RETINOL, TONER, clashes=(clash(RETINOL, TONER),))
    plan = draft(r2=slots("Mon pm", "Wed pm", "Fri pm", "Sun pm"), r3=slots("Tue pm", "Fri pm"))
    assert codes(check(week, plan)) == [("clash_day", None, str(DAY["Fri"]))]


def test_a_same_session_clash_allows_morning_and_evening_on_one_day() -> None:
    vitamin_c = rule("r1", "Vitamin C", when="am")
    week = problem(vitamin_c, RETINOL, clashes=(clash(vitamin_c, RETINOL, same_day=False),))
    plan = draft(r1=every("am"), r2=slots("Mon pm", "Wed pm", "Fri pm", "Sun pm"))
    assert check(week, plan) == []


def test_a_product_in_two_routines_never_clashes_with_itself() -> None:
    morning = rule("r1", "Sunscreen", when="am", routine="Morning")
    evening = rule("r2", "Sunscreen", routine="Evening")
    plan = draft(r1=every("am"), r2=every("pm"))
    assert check(problem(morning, evening), plan) == []


# --- times -------------------------------------------------------------------------------------


def test_a_session_may_not_overlap_a_busy_time() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "19:00", "23:30"),))
    assert codes(check(week, draft(r1=every("pm")))) == [("busy", None, str(slot("Thu pm")))]


def test_a_busy_time_ending_as_the_session_starts_is_fine() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "19:00", "22:00"),))
    assert check(week, draft(r1=every("pm"))) == []


def test_moving_a_session_clears_the_busy_time_but_not_too_far() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "19:00", "22:30"),))
    plan = draft(r1=every("pm"))
    plan.times[slot("Thu pm")] = time(22, 30)
    assert check(week, plan) == []

    plan.times[slot("Thu pm")] = time(17, 0)
    assert codes(check(week, plan)) == [("moved_too_far", None, str(slot("Thu pm")))]


def test_a_time_the_person_picked_is_theirs_even_when_busy() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "19:00", "23:30"),))
    plan = draft(r1=every("pm"))
    plan.times[slot("Thu pm")] = time(20, 0)
    plan.picked.add(slot("Thu pm"))
    assert check(week, plan) == []


def test_sessions_stay_within_morning_and_evening_hours() -> None:
    plan = draft(r1=every("pm"))
    plan.times[slot("Mon pm")] = time(16, 30)
    plan.picked.add(slot("Mon pm"))
    assert codes(check(problem(CREAM), plan)) == [("outside_hours", None, str(slot("Mon pm")))]


def test_sessions_whose_time_has_passed_today_cannot_be_planned() -> None:
    noon_monday = datetime.combine(MONDAY, time(12, 0), ZONE)
    vitamin_c = rule("r1", "Vitamin C", when="am")
    week = problem(vitamin_c, now=noon_monday)

    plan = draft(r1=every("am") - slots("Mon am"))
    assert check(week, plan) == []  # Monday morning is gone, so it isn't due
    assert codes(check(week, draft(r1=every("am")))) == [("in_the_past", "r1", str(slot("Mon am")))]


# --- skipped turns -----------------------------------------------------------------------------


def test_a_skipped_turn_is_no_longer_missing() -> None:
    plan = draft(r1=every("pm") - slots("Thu pm"))
    plan.skipped.add(("r1", slot("Thu pm")))
    assert check(problem(CREAM), plan) == []


def test_a_skipped_turn_lowers_the_count_due() -> None:
    plan = draft(r2=slots("Mon pm", "Wed pm", "Fri pm"))
    plan.skipped.add(("r2", slot("Sun pm")))
    assert check(problem(RETINOL), plan) == []


# --- free times --------------------------------------------------------------------------------


def test_free_times_start_nearest_the_usual_time() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "21:00", "22:30"),))
    found = free_times(week, slot("Thu pm"))
    assert found[:5] == [time(22, 30), time(22, 45), time(23, 0), time(23, 15), time(20, 45)]
    assert nearby_free_time(week, slot("Thu pm")) == time(22, 30)


def test_later_is_preferred_on_a_tie() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "21:45", "22:15"),))
    # 22:30 and 21:30 are both 30 minutes from 22:00 (a session at 21:30 ends at 21:45).
    assert free_times(week, slot("Thu pm"))[:3] == [time(22, 15), time(22, 30), time(21, 30)]


def test_nothing_nearby_when_the_free_time_is_too_far() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "19:00", "23:45"),))
    assert free_times(week, slot("Thu pm"))[0] == time(23, 45)
    assert nearby_free_time(week, slot("Thu pm")) is None


def test_slot_names_round_trip() -> None:
    assert Slot.parse("2026-12-10 pm") == slot("Thu pm")
    assert str(slot("Thu pm")) == "2026-12-10 pm"
    assert slot("Thu pm").describe() == "Thursday evening"
