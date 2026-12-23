"""The AI quality gate's rules and plumbing, with a fake model (D-066). Whether the real model
passes is what the AI quality workflow checks; these tests check the gate itself."""

import json
import subprocess
import sys
from pathlib import Path

import httpx2 as httpx
import pytest

from app.agent import loop, wishes
from app.config import get_settings
from evals import gate
from evals.gate import GateCantRun, broken_rules
from evals.sentences import CASES

BACKEND = Path(__file__).resolve().parents[2]
MODEL = "qwen2.5:7b"
WISHES = {
    "model": MODEL,
    "metrics": {"sentences": 18, "exact": 18, "missed": 0, "invented": 0, "stopped_by_checks": 4},
    "tolerance": {"exact": 0, "stopped_by_checks": 0},
}
PLANNER = {
    "model": MODEL,
    "metrics": {"weeks": 9, "finished": 9, "questions": 6, "turns_left_out": 12},
    "tolerance": {"finished": 0, "questions": 0, "turns_left_out": 0},
}


# --- the rules -----------------------------------------------------------------------------------


def test_as_good_as_the_baseline_passes() -> None:
    assert broken_rules("wishes", WISHES["metrics"], WISHES) == []
    assert broken_rules("planner", PLANNER["metrics"], PLANNER) == []


def test_better_than_the_baseline_passes() -> None:
    better = {**PLANNER["metrics"], "questions": 5, "turns_left_out": 8}
    assert broken_rules("planner", better, PLANNER) == []


def test_an_invented_wish_always_fails_even_with_every_sentence_read() -> None:
    lenient = {**WISHES, "tolerance": {"exact": 18, "stopped_by_checks": 0}}
    broken = broken_rules("wishes", {**WISHES["metrics"], "invented": 1}, lenient)
    assert broken == ["1 invented wish(es); there must be none"]


def test_fewer_sentences_read_fails() -> None:
    assert broken_rules("wishes", {**WISHES["metrics"], "exact": 17}, WISHES) == [
        "17 sentences read exactly; at least 18 needed"
    ]


def test_more_readings_stopped_by_the_checks_fails() -> None:
    """The checks keep a guessing model's extra wishes out of the plan, so nothing is invented
    and every sentence still reads exactly. The gate must still see that the model got worse."""
    guessing = {**WISHES["metrics"], "stopped_by_checks": 11}
    assert broken_rules("wishes", guessing, WISHES) == [
        "11 readings stopped by the app's checks; at most 4 allowed"
    ]


@pytest.mark.parametrize(
    ("change", "broken"),
    [
        ({"finished": 8}, "8 weeks finished; at least 9 needed"),
        ({"questions": 7}, "7 questions; at most 6 allowed"),
        ({"turns_left_out": 13}, "13 turns left out; at most 12 allowed"),
    ],
)
def test_a_worse_plan_fails(change: dict, broken: str) -> None:
    assert broken_rules("planner", {**PLANNER["metrics"], **change}, PLANNER) == [broken]


def test_a_tolerance_allows_that_much_and_no_more() -> None:
    noisy = {**PLANNER, "tolerance": {"finished": 0, "questions": 1, "turns_left_out": 2}}
    assert broken_rules("planner", {**PLANNER["metrics"], "questions": 7}, noisy) == []
    assert broken_rules("planner", {**PLANNER["metrics"], "turns_left_out": 14}, noisy) == []
    assert broken_rules("planner", {**PLANNER["metrics"], "turns_left_out": 15}, noisy) == [
        "15 turns left out; at most 14 allowed"
    ]


# --- end to end, with a fake Ollama --------------------------------------------------------------


def reads(reply_for) -> httpx.MockTransport:
    """A fake wish reader: reply_for(sentence) gives the list of wishes it 'reads'."""

    def handle(request: httpx.Request) -> httpx.Response:
        question = json.loads(request.content)["messages"][1]["content"]
        sentence = question.split("What they want: ", 1)[1]
        content = json.dumps({"wishes": reply_for(sentence), "not_understood": []})
        return httpx.Response(200, json={"message": {"content": content}})

    return httpx.MockTransport(handle)


def light_monday(sentence: str) -> list[dict]:
    """A reader that invents: every sentence naming a day becomes 'keep Monday light'."""
    if wishes.DAY_WORDS.search(sentence):
        return [{"words": sentence, "kind": "light", "product": "", "days": ["Monday"]}]
    return []


@pytest.fixture
def ollama_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate, "ollama_version", lambda model: "test")


def test_record_a_baseline_then_pass_against_it(
    tmp_path: Path, ollama_ready: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(wishes, "transport", reads(lambda sentence: []))
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"wishes": {"tolerance": {"exact": 1}}}))  # set by hand earlier

    report = tmp_path / "report.json"

    args = ["--suite", "wishes", "--model", MODEL, "--baseline", str(baseline)]
    assert gate.main([*args, "--write-baseline", "--report", str(report)]) == 0
    written = json.loads(report.read_text())
    assert written["wrote_baseline"] and written["passed"] is None
    assert len(written["runs"]) == 18  # each sentence's outcome, to check the baseline by
    recorded = json.loads(baseline.read_text())["wishes"]
    nothing_to_read = sum(1 for _, wanted in CASES if not wanted["items"])
    assert recorded["metrics"] == {
        "sentences": 18,
        "exact": nothing_to_read,  # a reader that reads nothing is right only where there's nothing
        "missed": 27,
        "invented": 0,
        "stopped_by_checks": 0,
    }
    assert recorded["tolerance"] == {"exact": 1, "stopped_by_checks": 0}  # kept, and completed

    assert gate.main(args) == 0


def test_an_inventing_reader_fails_the_gate(
    tmp_path: Path, ollama_ready: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"wishes": WISHES}))
    report = tmp_path / "report.json"
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(wishes, "transport", reads(light_monday))

    code = gate.main(
        [
            "--suite",
            "wishes",
            "--model",
            MODEL,
            "--baseline",
            str(baseline),
            "--report",
            str(report),
        ]
    )

    assert code == 1
    result = json.loads(report.read_text())
    assert not result["passed"] and result["metrics"]["invented"] > 0
    assert "invented wish(es); there must be none" in result["broken"][0]
    assert "**Failed:**" in summary.read_text()


def test_a_planner_that_never_finishes_fails_the_gate(
    tmp_path: Path, ollama_ready: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A model that only ever writes text: the loop gives up on every week."""
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"planner": PLANNER}))
    silent = {"message": {"role": "assistant", "content": "I'll think about it."}}
    monkeypatch.setattr(
        loop, "transport", httpx.MockTransport(lambda r: httpx.Response(200, json=silent))
    )
    report = tmp_path / "report.json"

    code = gate.main(
        [
            "--suite",
            "planner",
            "--model",
            MODEL,
            "--baseline",
            str(baseline),
            "--report",
            str(report),
        ]
    )

    assert code == 1
    result = json.loads(report.read_text())
    assert result["metrics"]["finished"] == 0
    assert result["reported"]["rules_planner"]["finished"] == "9/9"  # the reference still runs
    assert "0 weeks finished; at least 9 needed" in result["broken"]


@pytest.mark.parametrize(
    "saved",
    [
        {},
        {"wishes": {**WISHES, "model": "qwen2.5:3b"}},
        {"wishes": {**WISHES, "metrics": {"sentences": 18, "exact": 18}}},
    ],
    ids=["no baseline", "another model's baseline", "a baseline from before a rule"],
)
def test_without_a_comparable_baseline_the_gate_doesnt_run(
    tmp_path: Path, saved: dict, ollama_ready: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checked before the model runs, so a run that can't be compared fails at once."""
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(saved))
    asked = []
    monkeypatch.setattr(wishes, "transport", reads(lambda sentence: asked.append(sentence) or []))

    assert gate.main(["--suite", "wishes", "--model", MODEL, "--baseline", str(baseline)]) == 2
    assert asked == []


def test_without_ollama_the_gate_says_it_couldnt_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ollama_url", "http://127.0.0.1:1")
    with pytest.raises(GateCantRun, match="isn't reachable"):
        gate.ollama_version("qwen2.5:7b")
    assert gate.main(["--suite", "wishes", "--model", MODEL]) == 2


def test_a_mutant_must_match_its_suite_and_never_becomes_the_baseline(ollama_ready: None) -> None:
    with pytest.raises(SystemExit):
        gate.main(["--suite", "wishes", "--mutant", "planner_no_steps"])
    with pytest.raises(SystemExit):
        gate.main(["--suite", "planner", "--mutant", "planner_no_steps", "--write-baseline"])


# --- the scripts still run on the moved code -----------------------------------------------------


@pytest.mark.parametrize("script", ["evaluate_planner.py", "evaluate_wishes.py"])
def test_the_evaluation_scripts_still_start(script: str) -> None:
    done = subprocess.run(
        [sys.executable, f"scripts/{script}", "--help"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
