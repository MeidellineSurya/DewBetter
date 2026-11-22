"""Build the OCR-cleanup training data from real ingredient lists (DECISION_LOG.md D-032).

Run from ml/:  .venv/bin/python prepare_data.py
Needs the Open Beauty Facts CSV export in data/raw/ (see data/README.md) and Tesseract.

1. Pick clean lists. From every Open Beauty Facts product with ingredient text, keep the
   list only if the API's splitter cuts it into 3 to 60 entries and EVERY entry matches a
   CosIng ingredient exactly or by alias. Many Open Beauty Facts lists were themselves
   typed in or OCR'd and contain mistakes; those would teach the model the mistakes.
   Identical lists (the same formula sold under several products) are kept once.
2. Set aside lists for the real-photo evaluation: products that have an ingredient photo.
   They are excluded from every split, so the model never trains on them.
3. Split the rest by list into train, validation and test, so no list is in two splits.
4. Turn each list into an input the model will see: a label composed around it, then
   rendered and read by Tesseract and/or given OCR-style typos (noise.py). A few examples
   have no list at all and must produce an empty answer.
5. Drop any example whose input lost an ingredient (e.g. a line cut off in the render).
   Its answer would contain something not in its input, which teaches the model to invent.

Every random choice is seeded per example, so reruns give identical files.
"""

import argparse
import hashlib
import json
import random
import re
import time
from collections import Counter
from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path

from common import GENERATED_DIR, RAW_DIR, REAL_DIR, cosing_matcher, read_obf_products, write_jsonl
from noise import add_typos, compose_label, compose_non_label, render_label

from app.ingredients.cleanup_format import build_messages, format_target
from app.ingredients.names import normalize_name
from app.ingredients.splitter import split_ingredient_list
from app.models.choices import MatchMethod

MIN_ENTRIES, MAX_ENTRIES = 3, 60
MAX_LIST_CHARS = 1500
# How each list becomes an input. "ocr": rendered and read by Tesseract. "ocr+typos": the
# same, plus extra character errors, since clean renders read almost perfectly. "typos":
# character errors on the label text, no image.
LIST_VARIANTS = {"ocr": 0.45, "ocr+typos": 0.37, "typos": 0.18}
# On top of those, this many extra examples per list have no ingredient list at all
# ("no_list"), so the model learns to answer with an empty list.
NO_LIST_SHARE = 0.05
# An ingredient counts as readable in the input if at least this share of its 3-letter
# sequences appear there. One or two OCR errors keep it above; a cut-off name falls below.
MIN_VISIBLE_COVERAGE = 0.5
ATTEMPTS_PER_EXAMPLE = 3


@dataclass(frozen=True)
class CleanList:
    product_code: str
    ingredients: tuple[str, ...]
    photo_url: str | None


# --- 1-3: choosing and splitting lists -----------------------------------------------------


def select_clean_lists(rows, stats: Counter) -> list[CleanList]:
    matcher = cosing_matcher()
    seen: set[tuple[str, ...]] = set()
    kept: list[CleanList] = []
    for row in rows:
        text = (row.get("ingredients_text") or "").strip()
        if not text:
            stats["no ingredient text"] += 1
            continue
        entries = split_ingredient_list(text)
        if not MIN_ENTRIES <= len(entries) <= MAX_ENTRIES:
            stats[f"fewer than {MIN_ENTRIES} or more than {MAX_ENTRIES} entries"] += 1
            continue
        if sum(map(len, entries)) > MAX_LIST_CHARS:
            stats["list too long"] += 1
            continue
        matches = matcher.match_many(entries)
        if not all(m and m.method in (MatchMethod.EXACT, MatchMethod.ALIAS) for m in matches):
            stats["an entry isn't an exact CosIng name"] += 1
            continue
        key = tuple(normalize_name(e) for e in entries)
        if key in seen:
            stats["duplicate list"] += 1
            continue
        seen.add(key)
        stats["kept"] += 1
        kept.append(
            CleanList(row["code"], tuple(entries), row.get("image_ingredients_url") or None)
        )
    return kept


def _stable_order(item: CleanList) -> str:
    # A hash of the product code: an order that looks random but never changes.
    return hashlib.sha256(item.product_code.encode()).hexdigest()


def split_lists(
    lists: list[CleanList], real_reserve: int, test: int, val: int, max_train: int
) -> dict[str, list[CleanList]]:
    ordered = sorted(lists, key=_stable_order)
    with_photo = [item for item in ordered if item.photo_url]
    reserved = with_photo[:real_reserve]
    reserved_codes = {item.product_code for item in reserved}
    rest = [item for item in ordered if item.product_code not in reserved_codes]
    return {
        "real_candidates": reserved,
        "test": rest[:test],
        "val": rest[test : test + val],
        "train": rest[test + val : test + val + max_train],
    }


# --- 4-5: making an example ------------------------------------------------------------------


def _trigrams(text: str) -> set[str]:
    letters = re.sub(r"[^A-Z0-9]", "", text.upper())
    return {letters[i : i + 3] for i in range(len(letters) - 2)}


def ingredients_visible(text: str, ingredients: list[str]) -> bool:
    """Is every ingredient still readable, allowing for a few OCR errors?"""
    available = _trigrams(text)
    for ingredient in ingredients:
        grams = _trigrams(ingredient)
        if grams and len(grams & available) / len(grams) < MIN_VISIBLE_COVERAGE:
            return False
    return True


def _ocr(jpeg: bytes) -> str:
    from app.ocr.image import prepare_image
    from app.ocr.tesseract import extract_text

    return extract_text(prepare_image(jpeg))


def make_example(task: tuple[str, int, int, tuple[str, ...] | None, str | None]) -> dict | None:
    """One training example, or None if every attempt lost an ingredient."""
    split, index, seed, ingredients, product_code = task
    for attempt in range(ATTEMPTS_PER_EXAMPLE):
        rng = random.Random(f"{seed}:{split}:{index}:{attempt}")
        if ingredients is None:
            variant = "no_list"
        else:
            variant = rng.choices(list(LIST_VARIANTS), weights=list(LIST_VARIANTS.values()))[0]
        target = [] if variant == "no_list" else list(ingredients)
        label = compose_non_label(rng) if variant == "no_list" else compose_label(target, rng)

        render = None
        if variant == "typos":
            text = add_typos(label, rng, rate=rng.uniform(0.02, 0.06))
        else:
            jpeg, render = render_label(label, rng)
            text = _ocr(jpeg)
            if variant == "ocr+typos":
                text = add_typos(text, rng, rate=rng.uniform(0.015, 0.04))
        text = text.strip()
        if variant == "no_list" or (text and ingredients_visible(text, target)):
            return {
                "id": f"{split}-{index:05d}",
                "product_code": product_code,
                "variant": variant,
                "render": render,
                "input": text,
                "ingredients": target,
                "prompt": build_messages(text),
                "completion": [{"role": "assistant", "content": format_target(target)}],
            }
    return None


def build_split(
    split: str, lists: list[CleanList], seed: int, workers: int
) -> tuple[list[dict], int]:
    tasks = [(split, i, seed, item.ingredients, item.product_code) for i, item in enumerate(lists)]
    # About 5% extra examples with no ingredient list.
    negatives = max(1, round(len(lists) * NO_LIST_SHARE))
    tasks += [(split, len(lists) + i, seed, None, None) for i in range(negatives)]
    with Pool(workers) as pool:
        results = pool.map(make_example, tasks, chunksize=16)
    examples = [r for r in results if r is not None]
    return examples, len(tasks) - len(examples)


def latest_obf_export() -> Path:
    exports = sorted(RAW_DIR.glob("obf_products_*.csv.gz"))
    if not exports:
        raise SystemExit(f"No Open Beauty Facts export in {RAW_DIR}; see data/README.md")
    return exports[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--obf-csv", type=Path, default=None)
    parser.add_argument("--seed", type=int, default=20261121)
    parser.add_argument("--real-reserve", type=int, default=60)
    parser.add_argument("--test", type=int, default=300)
    parser.add_argument("--val", type=int, default=200)
    parser.add_argument("--max-train", type=int, default=5000)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    started = time.perf_counter()
    source = args.obf_csv or latest_obf_export()
    stats: Counter = Counter()
    lists = select_clean_lists(read_obf_products(source), stats)
    splits = split_lists(lists, args.real_reserve, args.test, args.val, args.max_train)
    print(f"Clean, distinct lists: {len(lists)} from {source.name}")
    for reason, count in stats.most_common():
        print(f"  {reason}: {count}")

    write_jsonl(
        REAL_DIR / "candidates.jsonl",
        [
            {
                "product_code": c.product_code,
                "photo_url": c.photo_url,
                "ingredients": list(c.ingredients),
            }
            for c in splits["real_candidates"]
        ],
    )
    manifest = {
        "source": source.name,
        "source_licence": "Open Beauty Facts, Open Database License (ODbL) 1.0",
        "seed": args.seed,
        "selection": dict(stats),
        "real_photo_candidates": len(splits["real_candidates"]),
        "splits": {},
    }
    for split in ("train", "val", "test"):
        examples, dropped = build_split(split, splits[split], args.seed, args.workers)
        write_jsonl(GENERATED_DIR / f"{split}.jsonl", examples)
        variants = Counter(e["variant"] for e in examples)
        manifest["splits"][split] = {
            "examples": len(examples),
            "dropped_ingredient_lost": dropped,
            "variants": dict(variants),
        }
        print(f"{split}: {len(examples)} examples ({dropped} dropped), {dict(variants)}")
    (GENERATED_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Done in {time.perf_counter() - started:.0f} s")


if __name__ == "__main__":
    main()
