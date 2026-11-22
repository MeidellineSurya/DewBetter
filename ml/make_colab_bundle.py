"""Pack everything the training notebook needs into one zip to upload to Colab or Kaggle.

Run from ml/:  .venv/bin/python make_colab_bundle.py
Writes dist/dewbetter_colab_bundle.zip (not committed). Upload it in
notebooks/train_on_colab.ipynb.
"""

import zipfile

from common import GENERATED_DIR, ML_DIR

BUNDLE = ML_DIR / "dist" / "dewbetter_colab_bundle.zip"
DATA_LICENCE = """\
The training data in data/ was generated from Open Beauty Facts
(https://world.openbeautyfacts.org), available under the Open Database License (ODbL) 1.0,
with individual contents under the Database Contents License (DbCL).
Contains data from Open Beauty Facts, available under the Open Database License.
Changes: lists filtered and noised by DewBetter's ml/prepare_data.py.
"""


def main() -> None:
    files = {
        "train_qlora.py": ML_DIR / "train_qlora.py",
        "requirements-colab.txt": ML_DIR / "requirements-colab.txt",
        "data/train.jsonl": GENERATED_DIR / "train.jsonl",
        "data/val.jsonl": GENERATED_DIR / "val.jsonl",
        "data/manifest.json": GENERATED_DIR / "manifest.json",
    }
    missing = [str(path) for path in files.values() if not path.exists()]
    if missing:
        raise SystemExit(f"Missing {missing}. Run prepare_data.py first.")
    BUNDLE.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(BUNDLE, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, path in files.items():
            bundle.write(path, name)
        bundle.writestr("DATA_LICENCE.txt", DATA_LICENCE)
    print(f"Wrote {BUNDLE} ({BUNDLE.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
