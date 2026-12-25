"""The broken prompts the gate is measured with (D-066): each breaks what it says, only while
applied, and the controls change nothing but whitespace."""

import pytest

from app.agent import loop, wishes
from evals.mutants import (
    MUTANTS,
    MutantOutOfDate,
    controls_moved,
    drop_paragraph,
    replace_line,
    space_at_end_of,
    tally,
    two_spaces_after,
)
from tests.evals.baselines import (
    CI_WEEKS,
    changed,
    planner_baseline,
    planner_run,
    wishes_baseline,
    wishes_run,
)


def current(target: str):
    return {
        "planner prompt": loop.SYSTEM,
        "wishes prompt": wishes.SYSTEM,
        "tool descriptions": loop.TOOLS,
    }[target]


def squeezed(text: str) -> str:
    return "".join(text.split())


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_each_mutant_changes_its_target_only_while_applied(name: str) -> None:
    """This also fails if a prompt edit removed the text a mutant changes, so no mutant can
    quietly become one that changes nothing."""
    mutant = MUTANTS[name]
    before = {target: current(target) for target in ("planner prompt", "wishes prompt")}
    tools_before = repr(loop.TOOLS)

    with mutant.applied():
        changed = current(mutant.target)
    assert changed != current(mutant.target)  # applied, then put back
    assert {t: current(t) for t in before} == before and repr(loop.TOOLS) == tools_before

    if mutant.target != "tool descriptions":
        assert (squeezed(changed) == squeezed(current(mutant.target))) == mutant.control


def test_there_are_breaks_and_several_controls_for_each_suite() -> None:
    """One control is one sample of how far a harmless edit moves the numbers."""
    for suite in ("planner", "wishes"):
        mine = [m for m in MUTANTS.values() if m.suite == suite]
        assert sum(m.control and not m.held_out for m in mine) >= 3
        assert sum(not m.control for m in mine) >= 4


def test_held_out_mutants_are_controls_and_some_exist() -> None:
    """D-070: a held-out control is a harmless edit kept out of setting the tolerance."""
    held_out = [m for m in MUTANTS.values() if m.held_out]
    assert len(held_out) == 3
    assert all(m.control for m in held_out)
    assert {m.suite for m in held_out} == {"planner", "wishes"}


def test_two_spaces_and_a_space_at_a_line_end_refuse_to_run_on_text_that_is_gone() -> None:
    with pytest.raises(MutantOutOfDate):
        two_spaces_after("A sentence that isn't in the prompt.")(loop.SYSTEM)
    with pytest.raises(MutantOutOfDate):
        space_at_end_of("A line that isn't in the prompt")(loop.SYSTEM)
    assert space_at_end_of("Steps:")("a\nSteps:\nb") == "a\nSteps: \nb"
    assert two_spaces_after("One.")("One. Two.") == "One.  Two."


def test_blank_tool_descriptions_keeps_names_and_arguments() -> None:
    with MUTANTS["planner_blank_tool_descriptions"].applied():
        blanked = loop.TOOLS
    assert [t["function"]["name"] for t in blanked] == [t["function"]["name"] for t in loop.TOOLS]
    assert all(t["function"]["description"] == "" for t in blanked)
    schedule = next(t for t in blanked if t["function"]["name"] == "schedule")["function"]
    assert schedule["parameters"]["required"] == ["rule", "slots"]
    assert schedule["parameters"]["properties"]["rule"]["description"] == ""


def test_a_mutant_whose_text_is_gone_refuses_to_run() -> None:
    with pytest.raises(MutantOutOfDate):
        drop_paragraph("This paragraph isn't in the prompt")(loop.SYSTEM)
    with pytest.raises(MutantOutOfDate):
        replace_line("9. A step that doesn't exist", None)(loop.SYSTEM)


def report(mutant: str, run: dict) -> dict:
    return {"mutant": mutant, "suite": MUTANTS[mutant].suite, **run}


BASELINE = {"planner": planner_baseline(), "wishes": wishes_baseline()}
REPORTS = [
    report("planner_no_steps", planner_run(changed(CI_WEEKS, w4=(2, 2)))),
    report("planner_no_ask_step", planner_run(CI_WEEKS)),
    report("wishes_guess_more", wishes_run(stopped_by_checks=11)),
    report("control_planner_whitespace", planner_run(changed(CI_WEEKS, w8=None))),
    report("control_wishes_whitespace", wishes_run()),
]


def test_tally_judges_each_report_against_the_baseline() -> None:
    text = tally(REPORTS, BASELINE)
    assert text.startswith("**Caught 2 of 3 broken prompts.** Controls passed: 1 of 2.")
    assert "| planner_no_ask_step | planner | missed |" in text
    assert (
        "| control_planner_whitespace | planner | control, FAILED: reacted to whitespace "
        "| 8 weeks finished; at least 9 needed |"
    ) in text


def test_the_controls_set_the_tolerance_and_the_same_reports_are_judged_again() -> None:
    assert controls_moved(REPORTS, BASELINE) == {
        "planner": {"finished": 1, "questions": 0, "turns_left_out": 0},
        "wishes": {"exact": 0, "invented": 0, "stopped_by_checks": 0},
    }
    tolerant = {**BASELINE, "planner": planner_baseline(finished=1)}
    text = tally(REPORTS, tolerant)
    assert text.startswith("**Caught 2 of 3 broken prompts.** Controls passed: 2 of 2.")
    assert "| planner_no_steps | planner | caught | 8 questions on the weeks finished" in text


HELD_OUT = [
    report("held_out_planner_two_spaces", planner_run(changed(CI_WEEKS, w9=None))),
    report("held_out_wishes_two_spaces", wishes_run()),
]


def test_held_out_controls_are_judged_but_dont_set_the_tolerance() -> None:
    """Every control that set the tolerance passes by design; only the held-out ones test it."""
    assert controls_moved(REPORTS + HELD_OUT, BASELINE) == controls_moved(REPORTS, BASELINE)

    tolerant = {**BASELINE, "planner": planner_baseline(finished=1)}
    text = tally(REPORTS + HELD_OUT, tolerant)
    assert text.startswith(
        "**Caught 2 of 3 broken prompts.** Controls passed: 2 of 2. "
        "Held-out controls, not used to set the tolerance, passed: 2 of 2."
    )
    assert "| held_out_wishes_two_spaces | wishes | held-out control, passed |" in text

    strict = tally(REPORTS + HELD_OUT, BASELINE)
    assert "Held-out controls, not used to set the tolerance, passed: 1 of 2." in strict
    assert (
        "| held_out_planner_two_spaces | planner | held-out control, FAILED: "
        "reacted to whitespace | 8 weeks finished; at least 9 needed |"
    ) in strict


def test_without_held_out_reports_the_tally_doesnt_mention_them() -> None:
    assert "Held-out" not in tally(REPORTS, BASELINE)
