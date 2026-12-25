"""The AI quality gate's plumbing, with a fake model (D-066). Whether the real model passes is
what the AI quality workflow checks; these tests check the gate itself. Its rules are tested in
test_rules.py."""

import json
import subprocess
import sys
from pathlib import Path

import httpx2 as httpx
import pytest

from app.agent import loop, wishes
from app.config import get_settings
from evals import gate
from evals.gate import GateCantRun
from evals.sentences import CASES
from evals.weeks import scenarios
from tests.evals.baselines import (
    CI_WEEKS,
    MODEL,
    WEEKS,
    planner_baseline,
    planner_run,
    wishes_baseline,
)

BACKEND = Path(__file__).resolve().parents[2]
WISHES = wishes_baseline()
PLANNER = planner_baseline()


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
    assert len(written["runs"]) == len(CASES)
    recorded = json.loads(baseline.read_text())["wishes"]
    nothing_to_read = [sentence for sentence, wanted in CASES if not wanted["items"]]
    assert recorded["metrics"] == {
        "sentences": len(CASES),
        "exact": len(nothing_to_read),  # reading nothing is right only where there's nothing
        "missed": sum(len(wanted["items"]) for _, wanted in CASES),
        "invented": 0,
        "invented_on_developers": 0,
        "stopped_by_checks": 0,
    }
    # each sentence's outcome, so a baseline for other sentences can't be compared
    assert recorded["per_sentence"] == {s: s in nothing_to_read for s, _ in CASES}
    assert recorded["tolerance"] == {"exact": 1, "invented": 0, "stopped_by_checks": 0}  # kept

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
    assert "on the developer's sentences; there must be none" in result["broken"][0]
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
        {"wishes": {**WISHES, "metrics": {"sentences": 28, "exact": 18}}},
        {"wishes": {**WISHES, "per_sentence": {"Keep weekends light": True}}},
    ],
    ids=[
        "no baseline",
        "another model's baseline",
        "a baseline from before a rule",
        "a baseline for other sentences",
    ],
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


def test_a_planner_baseline_keeps_each_weeks_outcome(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    gate.write_baseline(path, "planner", MODEL, "test", planner_run(CI_WEEKS))
    recorded = json.loads(path.read_text())["planner"]
    assert set(recorded["per_week"]) == set(scenarios())
    assert recorded["per_week"][WEEKS[7]] == {"finished": True, "questions": 3, "turns_left_out": 4}
    assert recorded == {**PLANNER, "recorded": recorded["recorded"]}


@pytest.mark.parametrize(
    "per_week",
    [None, {"a week that was renamed": {"finished": True, "questions": 0, "turns_left_out": 0}}],
    ids=["no week's outcome", "other weeks"],
)
def test_a_planner_baseline_for_other_weeks_doesnt_run(
    tmp_path: Path, per_week: dict | None, ollama_ready: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = {key: value for key, value in PLANNER.items() if key != "per_week"}
    if per_week is not None:
        saved["per_week"] = per_week
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"planner": saved}))
    asked = []
    monkeypatch.setattr(
        loop, "transport", httpx.MockTransport(lambda r: asked.append(r) or httpx.Response(500))
    )

    assert gate.main(["--suite", "planner", "--model", MODEL, "--baseline", str(baseline)]) == 2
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
