"""Day suggestions and questions for the person, without any model."""

import pytest

from app.agent.constraints import check
from app.agent.questions import NotAQuestion, apply_edits, busy_question, short_question
from app.agent.suggestions import suggest
from tests.agent.factories import busy, clash, draft, every, problem, rule, slot, slots

CREAM = rule("r1", "Barrier cream", position=1)
SERUM = rule("r2", "Night serum", kind="every_n_days", every=2)
TONER = rule("r3", "AHA toner", kind="times_per_week", times=3)
APART = clash(SERUM, TONER)


def option_slots(suggestion, index: int = 0) -> set:
    return set(suggestion.options[index].slots)


# --- suggestions -------------------------------------------------------------------------------


def test_every_other_evening_starts_on_monday_with_nothing_else_planned() -> None:
    suggestion = suggest(problem(SERUM), draft(), SERUM)
    assert option_slots(suggestion) == slots("Mon pm", "Wed pm", "Fri pm", "Sun pm")


def test_a_clashing_product_takes_the_days_left_over() -> None:
    week = problem(SERUM, TONER, clashes=(APART,))
    placed = draft(r2=slots("Mon pm", "Wed pm", "Fri pm", "Sun pm"))
    suggestion = suggest(week, placed, TONER)
    assert option_slots(suggestion) == slots("Tue pm", "Thu pm", "Sat pm")
    assert len(suggestion.options) == 1


def test_when_a_clash_costs_a_turn_the_options_are_one_short_and_say_why() -> None:
    exfoliant = rule("r1", "Exfoliant", kind="weekdays", weekdays=(0, 3))  # Mon, Thu
    week = problem(exfoliant, SERUM, clashes=(clash(exfoliant, SERUM),))
    suggestion = suggest(week, draft(r1=slots("Mon pm", "Thu pm")), SERUM)
    assert suggestion.options == []
    assert set(suggestion.fewer[0].slots) == slots("Tue pm", "Fri pm", "Sun pm")
    assert "Mon 7 Dec: Exfoliant is that day (not on the same day)" in suggestion.ruled_out
    assert "Thu 10 Dec: Exfoliant is that day (not on the same day)" in suggestion.ruled_out


def test_either_goes_where_it_doesnt_share_a_session_with_its_clash() -> None:
    vitamin_c = rule("r1", "Vitamin C", when="either")
    week = problem(vitamin_c, SERUM, clashes=(clash(vitamin_c, SERUM, same_day=False),))
    suggestion = suggest(week, draft(r2=slots("Mon pm", "Wed pm", "Fri pm", "Sun pm")), vitamin_c)
    assert option_slots(suggestion) == every("am")  # one part all week rather than a mix


def test_a_busy_evening_is_avoided_when_there_is_a_choice() -> None:
    weekly = rule("r1", "Mask", kind="times_per_week", times=1)
    assert option_slots(suggest(problem(weekly), draft(), weekly)) == slots("Mon pm")

    full_monday = problem(weekly, busy_times=(busy("Mon", "17:00", "23:59"),))
    assert option_slots(suggest(full_monday, draft(), weekly)) == slots("Tue pm")


def test_a_session_busy_at_the_usual_time_but_free_nearby_is_marked_to_move() -> None:
    weekly = rule("r1", "Mask", kind="weekdays", weekdays=(0,))
    week = problem(weekly, busy_times=(busy("Mon", "21:00", "22:30"),))
    [option] = suggest(week, draft(), weekly).options
    assert option.to_move == (slot("Mon pm"),) and option.blocked == ()


# --- busy questions ----------------------------------------------------------------------------

# The design board's week: the toner and the cream on a full Thursday evening.
BOARD_BUSY = busy("Thu", "19:00", "23:45")
BOARD = problem(CREAM, SERUM, TONER, clashes=(APART,), busy_times=(BOARD_BUSY,))


def board_draft():
    return draft(
        r1=every("pm"),
        r2=slots("Mon pm", "Wed pm", "Fri pm", "Sun pm"),
        r3=slots("Tue pm", "Thu pm", "Sat pm"),
    )


def test_the_board_question_states_the_facts_and_offers_real_choices() -> None:
    question = busy_question(BOARD, board_draft(), slot("Thu pm"))
    assert question.title == "Thursday evening is full. Where should Wind down go?"
    assert question.detail == (
        "You’re busy 19:00–23:45. AHA toner and Barrier cream are due that evening."
    )
    assert [(c.label, c.detail) for c in question.choices] == [
        ("Later, at 23:45", "After you’re free"),
        ("Earlier, at 18:45", "Before you’re busy"),
        ("Skip Thursday evening this week", "AHA toner’s next turn is Saturday"),
        ("I’ll pick a time", None),
    ]


def test_every_choice_leaves_a_valid_plan() -> None:
    question = busy_question(BOARD, board_draft(), slot("Thu pm"))
    for choice in question.choices[:-1]:  # picking a time needs the person's time
        assert check(BOARD, apply_edits(board_draft(), choice.edits)) == [], choice.label


def test_picking_a_time_inside_the_busy_time_is_the_persons_call() -> None:
    question = busy_question(BOARD, board_draft(), slot("Thu pm"))
    pick = question.choices[-1]
    edits = [*pick.edits, {"op": "time", "slot": str(slot("Thu pm")), "time": "21:00"}]
    assert check(BOARD, apply_edits(board_draft(), edits)) == []


def test_no_question_when_a_free_time_is_near_enough() -> None:
    week = problem(CREAM, busy_times=(busy("Thu", "19:00", "23:00"),))
    with pytest.raises(NotAQuestion, match="23:00 is free"):
        busy_question(week, draft(r1=every("pm")), slot("Thu pm"))


def test_no_question_about_an_empty_or_free_session() -> None:
    with pytest.raises(NotAQuestion):
        busy_question(BOARD, board_draft(), slot("Mon am"))
    with pytest.raises(NotAQuestion):
        busy_question(BOARD, board_draft(), slot("Wed pm"))


def test_a_session_of_movable_products_can_move_to_another_day() -> None:
    mask = rule("r1", "Mask", kind="times_per_week", times=1)
    week = problem(mask, busy_times=(busy("Thu", "17:00", "23:59"),))
    question = busy_question(week, draft(r1=slots("Thu pm")), slot("Thu pm"))
    move = next(c for c in question.choices if c.kind == "move")
    assert move.label == "Move Mask to Wednesday"
    assert check(week, apply_edits(draft(r1=slots("Thu pm")), move.edits)) == []


# --- short questions ---------------------------------------------------------------------------

EXFOLIANT = rule("r1", "Exfoliant", kind="weekdays", weekdays=(0, 3))  # Mon, Thu
SHORT = problem(EXFOLIANT, SERUM, clashes=(clash(EXFOLIANT, SERUM),))


def short_draft():
    return draft(r1=slots("Mon pm", "Thu pm"), r2=slots("Tue pm", "Fri pm", "Sun pm"))


def test_a_product_short_of_a_turn_offers_a_swap_or_a_skip() -> None:
    question = short_question(SHORT, short_draft(), slot("Mon pm"), SERUM)
    assert question.title == "Night serum doesn’t fit Monday evening"
    assert question.detail == (
        "It’s due every 2 days, evenings. This is where a turn would go, but Exfoliant is there."
    )
    labels = [c.label for c in question.choices]
    assert labels == [
        "Use Night serum instead of Exfoliant on Monday",
        "Skip one turn of Night serum this week",
    ]
    for choice in question.choices:
        assert check(SHORT, apply_edits(short_draft(), choice.edits)) == [], choice.label

    swapped = apply_edits(short_draft(), question.choices[0].edits)
    assert swapped.slots_of("r2") == slots("Mon pm", "Wed pm", "Fri pm", "Sun pm")


def test_no_question_when_the_product_can_have_every_turn() -> None:
    with pytest.raises(NotAQuestion, match="can have all its turns"):
        short_question(problem(SERUM), draft(r2=slots("Mon pm")), slot("Wed pm"), SERUM)


def test_no_question_about_a_slot_with_nothing_in_the_way() -> None:
    with pytest.raises(NotAQuestion, match="Nothing clashes"):
        short_question(SHORT, short_draft(), slot("Wed pm"), SERUM)


def test_the_question_covers_the_missing_turn_so_the_week_can_be_reviewed() -> None:
    question = short_question(SHORT, short_draft(), slot("Mon pm"), SERUM)
    issues = check(SHORT, short_draft())
    assert issues and all(question.covers(issue) for issue in issues)
