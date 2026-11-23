# Evaluation results

Each JSON file here is one run of `evaluate.py`: every prediction, plus a summary. What the metrics mean is in `metrics.py` and DECISION_LOG.md D-034. In short:

- **ingredient F1** matters most: it compares the CosIng ingredients the API's matcher finds in the predicted list with those in the correct list, so it decides which flags a user sees.
- **entry F1** is stricter: each entry must be spelled as on the label.
- **OCR ceiling** is the share of correct entries still readable in Tesseract's output. No cleanup step can recover an ingredient OCR didn't see.

## So far (2026-11-23)

The real-photo answers were checked by hand against each photo on 2026-11-23. 46 of the 60 Open Beauty Facts drafts were right as they were. 13 needed fixes (67 entries added or corrected), and 1 photo had no readable list, giving 1,091 checked ingredients in all. Numbers taken earlier against the unchecked drafts were within 0.02 of these and have been removed.

| System | Synthetic test (275): ingredient F1 | precision | recall | valid JSON | Real photos (60, checked): ingredient F1 | precision | recall |
|---|---|---|---|---|---|---|---|
| Rule-based splitter (the API today) | 0.839 | 0.993 | 0.726 | n/a | 0.646 | 0.959 | 0.488 |
| Qwen2.5-0.5B-Instruct, prompted, not fine-tuned | 0.803 | 0.907 | 0.721 | 95.3% | 0.612 | 0.894 | 0.466 |
| Fine-tuned (QLoRA) | not trained yet | | | | | | |

OCR ceiling: 1.0 on the synthetic test, by construction, and **0.782 on the real photos**. About a fifth of real ingredients aren't readable in Tesseract's output at all, so no cleanup model can reach full recall on these photos. Better OCR, such as cropping or page segmentation, is a separate lever for Phase 7.

### What the untuned model gets wrong

On the synthetic test, 144 answers contain an ingredient the correct list doesn't. Among those answers are 321 wrong extra entries:
- **Split names, 269 entries:** a fragment of a real ingredient that resolves to a different one. For example, "PEG-100 Stearate" becomes "Peg-100", and "Cetearyl Alcohol" becomes "Alcohol". The matcher then finds the real ingredients PEG-100 and ALCOHOL.
- **Not in the input at all, 52 entries:** invented or badly mangled, such as "clorox acid" or "Ethylenediamine".
- **Cut-off answers:** 13 replies weren't valid JSON, usually a list cut off mid-way.
- **Inventions:** on the 15 inputs with no ingredient list, it answered with ingredients 10 times. For example, "Dermatological tested." became `["steroids", "antibiotics"]`.

That last case is why the model's output always goes through the deterministic matcher, and why fine-tuning on examples that must produce an empty list is part of the training data.

Contains data from Open Beauty Facts, available under the Open Database License.
