"""The broken prompts the gate is measured with (D-066): each breaks what it says, only while
applied, and the controls change nothing but whitespace."""

import pytest

from app.agent import loop, wishes
from evals.mutants import MUTANTS, MutantOutOfDate, drop_paragraph, replace_line, tally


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


def test_there_are_breaks_and_a_control_for_each_suite() -> None:
    for suite in ("planner", "wishes"):
        mine = [m for m in MUTANTS.values() if m.suite == suite]
        assert sum(m.control for m in mine) == 1
        assert sum(not m.control for m in mine) >= 4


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


def report(mutant: str, passed: bool, broken: tuple[str, ...] = ()) -> dict:
    return {"mutant": mutant, "suite": MUTANTS[mutant].suite, "passed": passed, "broken": broken}


def test_tally_counts_caught_breaks_and_passed_controls() -> None:
    text = tally(
        [
            report(
                "planner_no_steps", passed=False, broken=("8 weeks finished; at least 9 needed",)
            ),
            report("planner_no_ask_step", passed=True),
            report(
                "wishes_guess_more",
                passed=False,
                broken=("2 invented wish(es); there must be none",),
            ),
            report("control_planner_whitespace", passed=True),
            report(
                "control_wishes_whitespace", passed=False, broken=("17 sentences read exactly",)
            ),
        ]
    )
    assert text.startswith("**Caught 2 of 3 broken prompts.** Controls passed: 1 of 2.")
    assert "| planner_no_ask_step | planner | missed |" in text
    assert "| control_wishes_whitespace | wishes | control, FAILED: reacted to whitespace |" in text
