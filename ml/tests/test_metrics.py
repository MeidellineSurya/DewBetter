"""Scoring predicted ingredient lists."""

import json

import pytest

import real_photos
from metrics import Counts, Scores, score


def test_counts_treat_lists_as_multisets() -> None:
    counts = Counts()
    counts.add(["AQUA", "GLYCERIN", "GLYCERIN", "EXTRA"], ["AQUA", "GLYCERIN", "PARFUM"])

    assert (counts.true_positive, counts.false_positive, counts.false_negative) == (2, 2, 1)
    assert counts.precision == pytest.approx(0.5)
    assert counts.recall == pytest.approx(2 / 3)


def test_empty_prediction_for_an_empty_answer_is_perfect() -> None:
    counts = Counts()
    counts.add([], [])

    assert counts.precision == counts.recall == 1.0


def test_a_perfect_prediction() -> None:
    scores = Scores()
    score(scores, ["aqua", "Glycerin"], ["Aqua", "GLYCERIN"], "Aqua, Glycerin")

    summary = scores.summary()
    assert summary["exact_list_rate"] == summary["entry_f1"] == summary["ingredient_f1"] == 1.0


def test_a_spelling_slip_costs_an_entry_but_not_an_ingredient() -> None:
    scores = Scores()
    # "Glycerln" is not the label's spelling, but the matcher still resolves it to GLYCERIN.
    score(scores, ["Aqua", "Glycerln"], ["Aqua", "Glycerin"], "Aqua, Glycerin")

    summary = scores.summary()
    assert summary["entry_f1"] == pytest.approx(0.5)
    assert summary["ingredient_f1"] == 1.0
    assert summary["exact_list_rate"] == 0.0


def test_an_invalid_reply_counts_as_an_empty_prediction() -> None:
    scores = Scores()
    score(scores, None, ["Aqua"], "Aqua")

    summary = scores.summary()
    assert summary["valid_reply_rate"] == 0.0
    assert summary["entry_recall"] == 0.0


def test_the_ocr_ceiling_counts_answers_readable_in_the_input() -> None:
    scores = Scores()
    score(scores, ["Aqua"], ["Aqua", "Phenoxyethanol"], "AQUA, PHEN")

    assert scores.summary()["ocr_ceiling"] == pytest.approx(0.5)


def test_only_checked_labels_count_unless_provisional(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(real_photos, "LABELS_DIR", tmp_path)
    base = {"ocr_text": "Aqua", "draft_ingredients": ["Aqua"], "notes": ""}
    (tmp_path / "a.json").write_text(
        json.dumps({**base, "id": "a", "ingredients": ["Aqua"], "checked": True})
    )
    (tmp_path / "b.json").write_text(
        json.dumps({**base, "id": "b", "ingredients": None, "checked": False})
    )

    assert [r["id"] for r in real_photos.load_labels()] == ["a"]
    provisional = real_photos.load_labels(include_unchecked=True)
    assert [(r["id"], r["ingredients"]) for r in provisional] == [("a", ["Aqua"]), ("b", ["Aqua"])]


def test_guardrails_fall_back_and_drop_invisible_entries() -> None:
    from guardrails import guarded

    ocr = "INGREDIENTS: AQUA, GLYCERIN"
    # An invalid reply falls back to the rule-based splitter.
    assert guarded(None, ocr, fallback=True, visible=False) == ["AQUA", "GLYCERIN"]
    assert guarded(None, ocr, fallback=False, visible=False) is None
    # An entry not readable in the OCR text is dropped.
    assert guarded(["AQUA", "TOCOPHEROL"], ocr, fallback=False, visible=True) == ["AQUA"]
