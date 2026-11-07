# Ingredient matching: how the method and threshold were chosen

Measurements behind DECISION_LOG.md D-027. Reproduce with:

```bash
cd backend && .venv/bin/python scripts/evaluate_matching.py            # about 25 s
.venv/bin/python scripts/evaluate_matching.py --neural                 # needs sentence-transformers
```

Every number below comes from that script, run on 2026-11-05 to 2026-11-06 on an Apple M5 with the CosIng snapshot of 2026-11-05. Runs are seeded and repeat exactly.

## The problem

A label entry has to be matched to one of 30,380 CosIng ingredients (plus about 1,600 aliases). Most entries match exactly after normalizing case, spacing and punctuation. The rest are OCR misreads ("Glycerln", "Ethythexyt Methoxycinnamate"), or text that isn't an ingredient at all ("Made in France", "Fragrance Free"). A wrong match is worse than no match: it can add a false warning or hide a real one. An unmatched entry is shown to the user as "not recognized", so they can correct it.

## Test sets

| Set | Size | What it is |
|---|---|---|
| common-synthetic | 330 | 110 everyday label ingredients, each with 1, 2 and 3 simulated OCR errors: lookalike swaps (O/0, I/L/1, rn/m, cl/d), dropped and added letters, missing or extra spaces |
| random-synthetic | 3,000 | 1,000 random CosIng names, same errors. Many are long botanical or peptide names. |
| common-ocr | 199 | The 110 everyday names drawn as label lines at three blur and resolution levels and read back by **Tesseract**: real OCR mistakes. 131 more images came back empty and are left out, since there was nothing to match. |
| negatives | 53 | Packaging text that is not an ingredient: "MADE IN FRANCE", "FRAGRANCE FREE", "WATER RESISTANT 40 MINUTES", "SPF 30", "NON-COMEDOGENIC"… |

## Step 1: a vector method alone isn't enough

The first design compared character n-gram TF-IDF vectors by cosine similarity and accepted the closest name above a threshold.

| Threshold | common-synthetic | negatives matched |
|---|---|---|
| 0.65 | 55.2% right, 3.0% wrong | 8% |
| 0.75 | 36.4% right, 1.2% wrong | 2% |

To reject the negatives, the threshold had to be so high that most misreads were lost. The worst negative was "FRAGRANCE FREE", which scored 0.82 against FRAGRANCE: that would put a fragrance warning on a fragrance-free product.

What the vectors are good at is **finding** the right name: it was in the 10 closest names 94 to 99% of the time. So they became the first of two stages.

## Step 2: retrieve with vectors, decide with edit distance

1. **Retrieve:** the 10 names whose character n-gram vectors are closest to the entry (cosine similarity, one sparse matrix product over all ~32,000 names and aliases).
2. **Decide:** score those 10 by edit similarity, `1 - edit distance / length of the longer name`, and accept the best at or above the threshold. Edit distance counts the character changes between two strings, which is what an OCR error is.

Variants of the retrieval vectors, on common-synthetic (prototype run):

| Vectors | right name first | right name in top 10 |
|---|---|---|
| words' 2- to 4-letter n-grams, TF-IDF weighted | 81.5% | 93.6% |
| words' 1- to 3-letter n-grams, TF-IDF weighted | 85.2% | 94.8% |
| 2- to 3-letter n-grams across word boundaries, TF-IDF weighted | 80.0% | 91.8% |
| **words' 2- to 3-letter n-grams, no IDF weighting** | **89.1%** | **97.3%** |

IDF weighting makes rare n-grams count most, and an OCR error tends to create exactly those, so turning it off helped.

## Step 3: two more fixes found by the tests

- **Whole entry before its parts.** Labels write "Aqua/Water/Eau", so each part is also tried. But 4,400 real INCI names contain a slash ("LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRATE"). A misread one was exact-matching its first part, LACTOBACILLUS, a different ingredient. Trying the whole entry first (exact, alias, then fuzzy) and only then its parts cut random-synthetic wrong matches from 5.5% to 1.5%.
- **OCR lookalikes cost half an edit.** "RETIN0L" is one edit from both RETINOL and RETINAL, and the tie went to RETINAL. Swapping 0/O, 1/I/L, 5/S, 8/B or 2/Z now costs 0.5, so the likelier reading wins. This raised common-synthetic from 84.5% to 86.4% right, but that gain is partly by construction, since the synthetic errors use the same lookalikes. On real Tesseract output it changed nothing.

Plus one rule: an entry containing the word FREE is never fuzzy-matched. No INCI name contains it, and it is how labels write claims.

## Final results

Character n-gram vectors, then weighted edit distance:

| Threshold | common-synthetic | random-synthetic | common-ocr (real Tesseract) | negatives matched |
|---|---|---|---|---|
| 0.60 | 94.5% right, 2.7% wrong | 98.2% right, 1.7% wrong | 98.0% right, 1.0% wrong | 2% |
| 0.65 | 93.0% right, 2.7% wrong | 98.0% right, 1.6% wrong | 98.0% right, 0.5% wrong | 0% |
| 0.70 | 90.0% right, 2.7% wrong | 97.5% right, 1.5% wrong | 96.5% right, 0.0% wrong | 0% |
| **0.75** | **86.4% right, 2.1% wrong** | **97.0% right, 1.4% wrong** | **96.5% right, 0.0% wrong** | **0%** |
| 0.80 | 77.6% right, 1.5% wrong | 95.1% right, 1.2% wrong | 96.0% right, 0.0% wrong | 0% |
| 0.85 | 60.9% right, 0.9% wrong | 89.3% right, 0.7% wrong | 95.5% right, 0.0% wrong | 0% |

Building the index takes 0.4 s. Matching a 30-entry label takes 8 to 67 ms, measured on this machine inside the script. Proper per-stage latency comes in Phase 7.

### Why 0.75

- No negative is accepted at 0.65 or above; the highest scores 0.60 ("VEGAN" against LEVAN). 0.75 leaves a margin of 0.15.
- On real Tesseract output, 0.70 and 0.75 are equally good: 96.5% right, nothing wrong. Below 0.70, wrong matches appear.
- Going from 0.70 to 0.75 trades 3.6 points of right answers on simulated errors for fewer wrong ones. A wrong match is worse than "not recognized", which the user can fix.

It is `FUZZY_MATCH_THRESHOLD` in settings, so it can be tuned without code changes.

### The mistakes it still makes

These are all the wrong matches on common-synthetic at 0.75. Each is genuinely ambiguous, about as close to another real ingredient as to the right one:

| Read as | Matched | Should be |
|---|---|---|
| RNETHYLPARABEN | ETHYLPARABEN | METHYLPARABEN ("rn" for "m") |
| SODIUM CNLORIOE | SODIUM CHLORITE | SODIUM CHLORIDE |
| CER4MIDE P | CERAMIDE AP | CERAMIDE NP |
| PEG-O 0 STEARATE | PEG-10 STEARATE | PEG-100 STEARATE |
| CARBORNF | CARBON | CARBOMER |
| CI 779 | CI 77947 | CI 77491 |

This is why the API returns each match's method and score. The app should show fuzzy matches as "did you mean…?", not as certain.

## Neural sentence embeddings, measured and rejected

The brief asked for embedding-based matching, so a neural embedding model was measured in the retrieval stage in place of the n-gram vectors: `sentence-transformers/all-MiniLM-L6-v2` (Apache 2.0, 22M parameters). It ran in a throwaway virtualenv, and nothing was added to the backend. These numbers were taken before the lookalike weighting was added, which doesn't affect retrieval.

| | n-gram vectors | MiniLM embeddings |
|---|---|---|
| common-synthetic: right name first / in top 10 | 90.6% / 97.6% | 44.5% / 70.3% |
| random-synthetic: right name first / in top 10 | 96.7% / 99.6% | 70.1% / 88.6% |
| common-ocr: right name first / in top 10 | 96.5% / 98.5% | 89.4% / 94.5% |
| common-synthetic at 0.75 | 84.5% right, 2.7% wrong | 66.1% right, 3.0% wrong |
| common-ocr at 0.75 | 96.5% right, 0.0% wrong | 92.5% right, 1.0% wrong |
| Index build | 0.4 s | 34 s |
| Install size | scikit-learn, scipy, numpy: 180 MB | torch, transformers and the model: 1.2 GB plus 87 MB |

MiniLM was trained on sentences, where meaning matters. Here spelling matters: "GLYCERLN" is meaningless to it but only one letter away from GLYCERIN. Character n-gram vectors are still embeddings, sparse ones, built from spelling, and they fit this problem better.

## Limits of this evaluation

- The synthetic errors are my model of OCR noise, not measured from real labels.
- The OCR set uses rendered text in one font on a plain background. Real labels are curved, glossy, multi-column and multilingual. Phase 7 evaluates on real photos.
- "Everyday ingredients" is a hand-picked list of 110 names, not frequencies from real products.
- The negatives are 53 hand-written phrases.
