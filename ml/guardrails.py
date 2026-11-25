"""Score two cheap safeguards around the fine-tuned model, from saved evaluation results.

Run from ml/:  .venv/bin/python guardrails.py

No model is run: this re-scores results/<dataset>-finetuned.json with the predictions changed:
  fallback   when the reply isn't valid JSON (a repetition loop that ran out of tokens), use
             the rule-based splitter's list for that label instead
  visible    drop predicted entries that aren't readable in the OCR text, using the same
             check that kept invented ingredients out of the training data
Phase 7 decides whether the API uses them (DECISION_LOG.md D-035).
"""

import json

from common import RESULTS_DIR
from metrics import Scores, score

from app.ingredients.splitter import split_ingredient_list
from app.ingredients.visibility import ingredients_visible


def guarded(predicted: list[str] | None, ocr_text: str, fallback: bool, visible: bool):
    if predicted is None and fallback:
        predicted = split_ingredient_list(ocr_text)
    if predicted is not None and visible:
        predicted = [entry for entry in predicted if ingredients_visible(ocr_text, [entry])]
    return predicted


def main() -> None:
    variants = {
        "fine-tuned": (False, False),
        "+ fallback": (True, False),
        "+ visible": (False, True),
        "+ fallback + visible": (True, True),
    }
    report = {}
    for dataset in ("real", "synthetic"):
        examples = json.loads((RESULTS_DIR / f"{dataset}-finetuned.json").read_text())["examples"]
        report[dataset] = {}
        for name, (fallback, visible) in variants.items():
            scores = Scores()
            for e in examples:
                prediction = guarded(e["predicted"], e["ocr_text"], fallback, visible)
                score(scores, prediction, e["gold"], e["ocr_text"])
            report[dataset][name] = scores.summary()

    (RESULTS_DIR / "guardrails.json").write_text(json.dumps(report, indent=1) + "\n")
    print("| Dataset | Variant | ingredient F1 | precision | recall | valid reply |")
    print("|---|---|---|---|---|---|")
    for dataset, rows in report.items():
        for name, s in rows.items():
            print(
                f"| {dataset} | {name} | {s['ingredient_f1']:.3f} | {s['ingredient_precision']:.3f}"
                f" | {s['ingredient_recall']:.3f} | {s['valid_reply_rate']:.1%} |"
            )


if __name__ == "__main__":
    main()
