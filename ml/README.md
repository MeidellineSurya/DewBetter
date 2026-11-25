# ml/: the OCR-cleanup model (Phase 6)

A small language model reads Tesseract's noisy text from a label photo and returns the ingredient list as JSON:

```
Hydrating cream INGREDIENTS: AQUA, GLYCERlN, CETEARY: ALCOHOL, PARFUM. Made in France
  ->  {"ingredients": ["AQUA", "GLYCERIN", "CETEARYL ALCOHOL", "PARFUM"]}
```

The model is **Qwen2.5-0.5B-Instruct** (Apache 2.0), fine-tuned with **QLoRA** on a free Colab or Kaggle GPU. It only reads and cleans the list. Deciding which CosIng ingredient each entry is stays with the deterministic matcher (DECISION_LOG.md D-027, D-031).

This folder has its own environment, so torch never enters the API's (D-001). Its scripts import the backend's OCR, splitter and matcher code, so data and evaluation go through exactly what the API runs.

## Status

Done. The fine-tuned model beats both baselines on real label photos: ingredient F1 **0.752**, against 0.646 for the rule-based splitter the API uses today and 0.612 for the untuned model. Full results and failure analysis: [results/README.md](results/README.md).

| Step | State |
|---|---|
| Training data | 4,643 train, 183 validation, 275 test examples |
| Training | Done on a Kaggle T4: 36 minutes, validation loss 0.078 → 0.034. The adapter is in `outputs/adapter/` (not committed, 35 MB) |
| Real-photo evaluation set | 60 photos, every answer checked by hand |
| Evaluation | Rule-based splitter, untuned model, fine-tuned model, plus two safeguards (`guardrails.py`) |

## Setup (Mac)

```bash
cd ml
/usr/local/bin/python3.12 -m venv .venv      # or any Python 3.12
.venv/bin/pip install -r requirements.txt    # about 1.4 GB: torch, transformers, peft, trl
.venv/bin/pytest -q                           # data, metrics and label-loading tests
```

Tesseract must be installed (`brew install tesseract`), as for the backend.

## 1. Download the source data

Real ingredient lists come from Open Beauty Facts (ODbL), see [data/README.md](data/README.md):

```bash
mkdir -p data/raw
curl -o data/raw/obf_products_$(date +%F).csv.gz \
  https://static.openbeautyfacts.org/data/en.openbeautyfacts.org.products.csv.gz
```

## 2. Generate the training data

```bash
.venv/bin/python prepare_data.py     # about 6 minutes on an M5
```

It keeps only lists whose every entry is an exact CosIng name: 6,602 distinct lists from 80,897 products. It sets aside 60 products that have an ingredient photo for the real-photo evaluation, then splits the rest by list into train, validation and test. Each list becomes a label with packaging text around it. That label is rendered and read by Tesseract, and/or given OCR-style typos. Any example whose input lost an ingredient is dropped, so the model is never taught to invent one. Output goes to `data/generated/` (not committed: regenerate it with this command). How and why: D-032.

## 3. Check the training script locally (optional)

```bash
.venv/bin/python train_qlora.py --smoke-test   # 3 CPU steps on 16 examples, no 4-bit
```

4-bit quantization (bitsandbytes) needs an NVIDIA GPU, so a Mac can only run this check.

## 4. Train on a free GPU: your step

1. `.venv/bin/python make_colab_bundle.py` creates `dist/dewbetter_colab_bundle.zip` (1.7 MB: the script, its requirements and the data).
2. Open `notebooks/train_on_colab.ipynb` in [Colab](https://colab.research.google.com) (File → Upload notebook). Set Runtime → Change runtime type → **T4 GPU**.
3. Run the cells in order, uploading the zip when asked. The last cell downloads `dewbetter_adapter.zip`.
4. Unzip it here so that `ml/outputs/adapter/` exists.

**Train on Kaggle** instead, when Colab has no free GPU ("No backend with GPU available"). Kaggle needs an account with a verified phone number before it allows a GPU and internet access.

1. Kaggle → **Datasets → New Dataset**: upload `dist/dewbetter_colab_bundle.zip`, name it `dewbetter-bundle`, keep it private, create.
2. Kaggle → **Code → New Notebook**, then **File → Import Notebook** and choose `notebooks/train_on_kaggle.ipynb`.
3. In the notebook's settings panel, set **Accelerator → GPU T4 x2** and **Internet → On**. Then **+ Add Input** → your datasets → `dewbetter-bundle`.
4. Run the cells in order. The last one prints a link to `dewbetter_adapter.zip`. Unzip it here so that `ml/outputs/adapter/` exists.

The free tiers have usage limits and can disconnect long sessions. 2 epochs over about 4,600 short examples on a 0.5B model is a small job, but I haven't run it on a T4. The measured time will be in `outputs/training_summary.json`. Settings and reasons: D-033.

## 5. Check the real-photo labels: your step

`real_photos.py fetch` has already downloaded 60 Open Beauty Facts ingredient photos into `data/real/photos/`, which isn't committed. It ran the API's OCR on each and wrote `data/real/labels/<id>.json` with a **draft** list taken from Open Beauty Facts. Drafts are often close but not exact, so every file needs a human check:

The easiest way is the label checker page:

```bash
make ml-label        # or: cd ml && .venv/bin/python label_tool.py
```

Open <http://127.0.0.1:8765>. For each photo:

1. Read the ingredient list on the photo. Click the photo to zoom in, or rotate it if it's sideways.
2. Fix the list on the right so it matches the photo exactly, one ingredient per line, in order. It starts from the draft. "Split pasted text" turns a pasted comma-separated list into lines.
3. Press **Save as checked**, or ⌘/Ctrl+Enter, to save and open the next unchecked photo. If the photo isn't an ingredient list or can't be read, press **Not an ingredient list / unreadable** instead.

The page only runs on your computer, and it writes to the same label files. You can also edit them by hand: set `"ingredients"` to the list as printed, then set `"checked": true`.

`.venv/bin/python real_photos.py status` counts the checked files. Thirty or more makes a usable test set. Expect two to three minutes per label.

To add your own photos: `.venv/bin/python real_photos.py add ~/Pictures/label1.jpg ...`, then check them the same way.

## 6. Evaluate

```bash
.venv/bin/python evaluate.py --system splitter  --dataset real
.venv/bin/python evaluate.py --system base      --dataset real
.venv/bin/python evaluate.py --system finetuned --dataset real --adapter outputs/adapter
.venv/bin/python evaluate.py --system finetuned --dataset synthetic --adapter outputs/adapter
```

`--provisional` scores unchecked labels against their drafts, and the results file says so. Each run writes `results/<dataset>-<system>.json` with every prediction. What the numbers mean: D-034 and [results/README.md](results/README.md).

## 7. Export the model for the API (Phase 7)

The API doesn't load the model itself. Ollama serves it as a separate local program, so torch never enters the API (D-036). Exporting folds the adapter into the base model, converts it to a single GGUF file with llama.cpp's converter, and registers it with Ollama:

```bash
brew install ollama && brew services start ollama
git clone --depth 1 --branch v1.0.0 https://github.com/ggml-org/llama.cpp.git vendor/llama.cpp   # the converter, not committed
.venv/bin/python export_model.py               # 8-bit, 531 MB: what the API uses
.venv/bin/python export_model.py --outtype f16 # optional: 16-bit, 994 MB, for comparison
ollama list                                    # shows dewbetter-cleanup:q8_0
```

To check the served model is still as accurate, scoring exactly what the API does (Ollama, plus the safeguards):

```bash
.venv/bin/python evaluate.py --system served --dataset real
```

The results are in [results/README.md](results/README.md): the 8-bit model scores the same as before export.

## Files

| File | Purpose |
|---|---|
| `common.py` | Paths; puts `backend/` on the import path; builds the API's matcher from the CosIng snapshot |
| `noise.py` | Composes a label around a list, renders and degrades it, adds OCR-style typos |
| `prepare_data.py` | Steps 1 to 5 of the training data, above |
| `train_qlora.py` | The fine-tuning script, self-contained for Colab |
| `make_colab_bundle.py` | Zips the script and data for upload |
| `notebooks/train_on_colab.ipynb` | The Colab notebook |
| `real_photos.py` | Builds and checks the real-photo evaluation set |
| `label_tool.py`, `label_tool.html` | The local page for checking the labels |
| `metrics.py`, `evaluate.py` | Scoring and the evaluation runs |
| `export_model.py` | Merges the adapter, converts to GGUF and registers the model with Ollama |
| `guardrails.py` | Rescores saved predictions with the fallback and visibility safeguards |
| `../backend/app/ingredients/cleanup_format.py` | The model's prompt and reply format, shared with the API |
