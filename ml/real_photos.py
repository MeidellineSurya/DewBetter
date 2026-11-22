"""The real-photo evaluation set: photos of real labels with hand-checked ingredient lists.

Run from ml/:
  .venv/bin/python real_photos.py fetch          # photos set aside by prepare_data.py
  .venv/bin/python real_photos.py add PHOTO...   # your own photos of labels
  .venv/bin/python real_photos.py status         # how many are checked

Each photo gets a label file, data/real/labels/<id>.json, holding the photo's OCR text (from
the API's own OCR code) and a draft ingredient list. A person then opens the photo, corrects
the list in "ingredients" to match exactly what the label says, and sets "checked" to true.
Only checked files count in evaluate.py; drafts can be scored with --provisional, clearly
marked as such.

Photos stay out of git (data/real/photos/ is ignored): Open Beauty Facts photos are
CC BY-SA and may show trademarked packaging, and your own photos are yours. The label files,
which carry the OCR text and the corrected list, are committed.
"""

import argparse
import json
import sys
import time
from pathlib import Path

from common import REAL_DIR, read_jsonl

from app.ingredients.splitter import split_ingredient_list
from app.ocr.image import prepare_image
from app.ocr.tesseract import extract_text

PHOTOS_DIR = REAL_DIR / "photos"
LABELS_DIR = REAL_DIR / "labels"
USER_AGENT = "DewBetter-evaluation-set/0.1 (portfolio project; one-off download)"
# As stated at https://world.openbeautyfacts.org/data, which names no licence version.
OBF_PHOTO_LICENCE = (
    "Open Beauty Facts product photo, CC BY-SA (https://world.openbeautyfacts.org/data)"
)


def _write_label(label_id: str, record: dict) -> Path:
    LABELS_DIR.mkdir(parents=True, exist_ok=True)
    path = LABELS_DIR / f"{label_id}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _ocr(photo: bytes) -> str:
    return extract_text(prepare_image(photo))


def fetch(limit: int) -> None:
    """Download the set-aside Open Beauty Facts photos at full size, and OCR them."""
    import httpx2 as httpx

    PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    candidates = read_jsonl(REAL_DIR / "candidates.jsonl")[:limit]
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60) as client:
        for candidate in candidates:
            code = candidate["product_code"]
            label_id = f"obf-{code}"
            if (LABELS_DIR / f"{label_id}.json").exists():
                continue  # never overwrite a file someone may have corrected
            url = candidate["photo_url"].replace(".400.jpg", ".full.jpg")
            response = client.get(url)
            response.raise_for_status()
            photo_path = PHOTOS_DIR / f"{label_id}.jpg"
            photo_path.write_bytes(response.content)
            _write_label(
                label_id,
                {
                    "id": label_id,
                    "photo": f"photos/{photo_path.name}",
                    "source": f"https://world.openbeautyfacts.org/product/{code}",
                    "photo_url": url,
                    "photo_licence": OBF_PHOTO_LICENCE,
                    "ocr_text": _ocr(response.content),
                    "draft_from": "Open Beauty Facts ingredient text (ODbL), split by the API",
                    "draft_ingredients": candidate["ingredients"],
                    "ingredients": None,
                    "checked": False,
                    "notes": "",
                },
            )
            print(f"  {label_id}")
            time.sleep(1)  # be gentle with a volunteer-run server


def add(photos: list[Path]) -> None:
    """Your own photos: OCR them and draft the list with the API's rule-based splitter."""
    PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    for source in photos:
        label_id = f"own-{source.stem}"
        if (LABELS_DIR / f"{label_id}.json").exists():
            print(f"  {label_id}: already there, skipped")
            continue
        data = source.read_bytes()
        target = PHOTOS_DIR / f"{label_id}{source.suffix.lower()}"
        target.write_bytes(data)
        text = _ocr(data)
        _write_label(
            label_id,
            {
                "id": label_id,
                "photo": f"photos/{target.name}",
                "source": "own photo",
                "photo_url": None,
                "photo_licence": "taken by the project author",
                "ocr_text": text,
                "draft_from": "the API's rule-based splitter on the OCR text",
                "draft_ingredients": split_ingredient_list(text),
                "ingredients": None,
                "checked": False,
                "notes": "",
            },
        )
        print(f"  {label_id}")


def load_labels(include_unchecked: bool = False) -> list[dict]:
    """Label files ready for evaluation. Unchecked ones use their draft as the answer."""
    labels = []
    for path in sorted(LABELS_DIR.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record.get("checked") and isinstance(record.get("ingredients"), list):
            labels.append(record)
        elif include_unchecked:
            labels.append({**record, "ingredients": record["draft_ingredients"]})
    return labels


def status() -> None:
    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(LABELS_DIR.glob("*.json"))]
    checked = [r for r in records if r.get("checked")]
    broken = [r["id"] for r in checked if not isinstance(r.get("ingredients"), list)]
    print(f"{len(records)} label files, {len(checked)} checked")
    if broken:
        print(f"  checked but 'ingredients' isn't a list: {', '.join(broken)}")
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_parser = commands.add_parser("fetch")
    fetch_parser.add_argument("--limit", type=int, default=60)
    add_parser = commands.add_parser("add")
    add_parser.add_argument("photos", nargs="+", type=Path)
    commands.add_parser("status")
    args = parser.parse_args()

    if args.command == "fetch":
        fetch(args.limit)
    elif args.command == "add":
        add(args.photos)
    status()


if __name__ == "__main__":
    main()
