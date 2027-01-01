# Evaluation results

Each JSON file here is one run of `evaluate.py`: every prediction, plus a summary. What the metrics mean is in `metrics.py` and DECISION_LOG.md D-034. In short:

- **ingredient F1** matters most: it compares the CosIng ingredients the API's matcher finds in the predicted list with those in the correct list, so it decides which flags a user sees.
- **entry F1** is stricter: each entry must be spelled as on the label.
- **OCR ceiling** is the share of correct entries still readable in Tesseract's output. No cleanup step can recover an ingredient OCR didn't see.

## Results (2026-11-24)

**Test sets.**
- **Real photos:** 60 Open Beauty Facts ingredient photos, set aside before training. Their answers were checked by hand against each photo on 2026-11-23. 46 of the 60 Open Beauty Facts drafts were right as they were, 13 needed fixes (67 entries added or corrected), and 1 photo had no readable list: 1,091 checked ingredients in all.
- **Synthetic test:** 275 held-out lists, noised like the training data.

| System | Real photos: ingredient F1 | precision | recall | exact lists | Synthetic: ingredient F1 | exact lists | valid JSON |
|---|---|---|---|---|---|---|---|
| Rule-based splitter (the API today) | 0.646 | **0.959** | 0.488 | 3.3% | 0.839 | 2.9% | n/a |
| Qwen2.5-0.5B-Instruct, prompted, not fine-tuned | 0.612 | 0.894 | 0.466 | 1.7% | 0.803 | 5.8% | 95.3% |
| **Fine-tuned (QLoRA)** | **0.752** | 0.932 | **0.631** | **13.3%** | **0.964** | **47.3%** | 99.6% |
| Fine-tuned + both safeguards (below) | **0.760** | 0.945 | **0.635** | | **0.968** | | 100% |

OCR ceiling: **0.782 on the real photos**, and 1.0 on the synthetic test by construction. About a fifth of real ingredients aren't readable in Tesseract's output at all. On real photos the fine-tuned model reaches 0.631 recall against that ceiling of 0.782, up from the splitter's 0.488. Better OCR, such as cropping or page segmentation, is the other lever, for Phase 7.

Real-photo scores are from 60 labels, so a difference of a few points is within noise. The gap between the fine-tuned model and the splitter is not. A paired bootstrap over the 60 photos, with 10,000 resamples, puts the F1 gap of 0.106 between 0.060 and 0.160 (95% interval), and the fine-tuned model was ahead in every resample. The safeguards' +0.008 is within noise; they're worth having for the guarantees they give, not for the score.

## The training run

Kaggle, Tesla T4, 4-bit NF4 QLoRA in float16, using the settings in `train_qlora.py`. Colab had no free GPU that day.

- **Size and time:** 582 steps (2 epochs over 4,643 examples) in **36.2 minutes**, training 8.8M of 503M parameters.
- **Validation loss:** by step, 0.078 → 0.059 → 0.049 → 0.040 → 0.037 → 0.036 → 0.035 → **0.034**. It fell every time it was measured, with no sign of overfitting. The final training loss was 0.028.
- **Kept checkpoint:** step 576, the lowest validation loss.

## What the fine-tuned model still gets wrong

On the real photos:
- **Repetition loops, 4 of 60 replies:** the model repeats an entry, such as `"CI 77291", "CI 77291", …`, or counts up a pattern, such as `"CI 77891 (RED 48)", "(RED 49)", …`, until it runs out of tokens. The reply is then invalid JSON. Small models are known to do this.
- **Inventions, 13 entries:** names not readable anywhere in the OCR text, such as GLYCERIN or Tocopherol. Another 31 wrong entries are readable in the text, mostly a name split or merged differently from the label.
- **Product names:** the one photo with no ingredient list got `["Serum Reparador", "SERUM REPARADOR"]`, its product name. The matcher finds no ingredient in that, so no flag would fire. Still, the model should have answered `[]`, as it did for all 15 such synthetic inputs.

## Two safeguards (`guardrails.py`)

These rescore the saved predictions; no model is rerun.

| Real photos | ingredient F1 | precision | recall | valid reply |
|---|---|---|---|---|
| fine-tuned | 0.752 | 0.932 | 0.631 | 93.3% |
| + fallback: use the rule-based splitter when the reply is invalid | 0.757 | 0.929 | 0.638 | 100% |
| + visible: drop entries not readable in the OCR text | 0.756 | 0.949 | 0.628 | 93.3% |
| + both | **0.760** | 0.945 | 0.635 | 100% |

Both are cheap, and together they guarantee a list for every photo and cut inventions. Phase 7 decides whether the API uses them (D-035).

## Served by Ollama (Phase 7)

The API runs the model through Ollama, from a GGUF export (`export_model.py`, D-036). These rows score exactly what the API does: Ollama, the readability check, and the fallback to the splitter.

| Real photos (60) | ingredient F1 | model alone | fallbacks | time for 60 |
|---|---|---|---|---|
| Phase 6 model, transformers, with both safeguards | 0.760 | 0.752 | | |
| 16-bit GGUF (994 MB), answers up to 768 tokens | 0.758 | 0.746 | 5 | 117 s |
| 8-bit GGUF (531 MB), answers up to 768 tokens | 0.758 | 0.745 | 5 | 68 s |
| **8-bit, answer limit tied to OCR length (what the API uses)** | **0.762 to 0.767** | 0.742 to 0.747 | 7 | 58 to 62 s |
| same, Ollama repetition penalty 1.1 | 0.752 | 0.736 | 4 | 59 s |
| same, repetition penalty 1.2 | 0.723 | 0.716 | 5 | 48 s |

- **8-bit loses nothing:** it scores the same as 16-bit, at half the size, and runs about 1.7 times faster here. "Time for 60" includes loading the model once, and isn't the per-stage benchmark; that's in `docs/benchmarks/`.
- **Answer limit:** a correct answer never used more than 0.85 tokens per OCR character, across 4,448 training and real answers. So an answer may use at most the OCR text's length plus 32 tokens, capped at 768. Each of the 7 fallbacks was checked: every correct answer fit well within its limit (93 to 261 tokens). The limit only cut off repetition loops and rambling, and falling back on those raised F1 slightly.
- **Run-to-run variation:** the API's settings were run twice, giving 0.762 and 0.767. Even at temperature 0, Ollama on the Mac's GPU isn't bit-for-bit repeatable, because floating-point sums can come out in slightly different orders. Treat differences under about 0.01 here as noise. The committed `real-served-q8_0.json` is the 0.767 run. On the synthetic test the served model scores 0.966, against the Phase 6 model's 0.968 with both safeguards.
- **Repetition penalty:** it hurts. Ingredient lists legitimately repeat words ("SODIUM …") and JSON punctuation, so the penalty stays off.

## The splitter on the free demo server (2026-12-31)

The public demo's free server runs without the model (D-073), so the splitter reads its photos. A label photographed by hand showed the splitter's two worst habits at the end of a list. A full stop between two names ("Ethyl Acetate. Citral") keeps them as one entry, and the text after the list ("Made in USA", an address) is glued to the last name. Both lose real ingredients. `app/ingredients/list_end.py` fixes the text before the splitter sees it, on the demo only (D-074). The splitter and the API are unchanged, so the rows above still describe them.

| System | Real photos: ingredient F1 | precision | recall | exact lists | entry F1 | Synthetic: ingredient F1 | exact lists |
|---|---|---|---|---|---|---|---|
| Rule-based splitter (as above) | 0.646 | 0.959 | 0.488 | 3.3% | 0.485 | 0.839 | 2.9% |
| Splitter after `tidy_for_splitter` (the demo) | 0.657 | 0.958 | 0.500 | 3.3% | 0.490 | 0.850 | 5.8% |

- **Small, but not noise:** a paired bootstrap over the 60 photos (10,000 resamples, seed 20261231) puts the F1 gap of 0.011 between 0.005 and 0.018 (95% interval). The new step was ahead in 9,999 of the 10,000 resamples. 11 photos score higher and 1 lower.
- **The one lower photo is a gap in its answer:** obf-8712561478762 ends "Stearamide AMP, Triethanolamine." The new step now reads Triethanolamine, which the photo shows but its hand-checked answer leaves out, as it does Isopropyl Myristate. The answer isn't corrected here, so every row in this file is still scored against the same answers.
- **Optimistic on the real photos:** the two rules were chosen by looking at these 60 photos' mistakes, so new photos may gain less. The synthetic test wasn't looked at while choosing them, so its gain (0.839 to 0.850) is the fairer one.
- **Still well behind the model:** 0.657 against the served model's 0.762 to 0.767. The demo page says a photo's list can come out rougher than in the app.
- Run with `.venv/bin/python evaluate.py --system splitter-tidied --dataset real` (or `--dataset synthetic`).

## What the untuned model gets wrong

For comparison. On the synthetic test, 144 answers contain an ingredient the correct list doesn't. Among those answers are 321 wrong extra entries:
- **Split names, 269 entries:** a fragment of a real ingredient that resolves to a different one. For example, "PEG-100 Stearate" becomes "Peg-100", and "Cetearyl Alcohol" becomes "Alcohol". The matcher then finds the real ingredients PEG-100 and ALCOHOL.
- **Not in the input at all, 52 entries:** invented or badly mangled, such as "clorox acid" or "Ethylenediamine".
- **Cut-off answers:** 13 replies weren't valid JSON, usually a list cut off mid-way.
- **Inventions:** on the 15 inputs with no ingredient list, it answered with ingredients 10 times. For example, "Dermatological tested." became `["steroids", "antibiotics"]`. The fine-tuned model answered `[]` to all 15.

Contains data from Open Beauty Facts, available under the Open Database License.
