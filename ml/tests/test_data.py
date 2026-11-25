"""Training-data generation: noise, the readable-ingredient check, and list selection."""

import random
from collections import Counter

import noise
import prepare_data
from prepare_data import CleanList, select_clean_lists, split_lists

from app.ingredients.visibility import ingredients_visible

LIST = ["Aqua", "Glycerin", "Cetearyl Alcohol", "Phenoxyethanol"]


def test_a_composed_label_contains_every_ingredient_in_order() -> None:
    for seed in range(20):
        label = noise.compose_label(LIST, random.Random(seed))
        positions = [label.index(name) for name in LIST]
        assert positions == sorted(positions), label


def test_noise_is_repeatable_with_the_same_seed() -> None:
    first = noise.add_typos("Sodium Laureth Sulfate, Glycerin", random.Random(7), rate=0.2)
    second = noise.add_typos("Sodium Laureth Sulfate, Glycerin", random.Random(7), rate=0.2)

    assert first == second
    assert first != "Sodium Laureth Sulfate, Glycerin"


def test_zero_typo_rate_changes_nothing() -> None:
    assert noise.add_typos("Glycerin", random.Random(1), rate=0.0) == "Glycerin"


def test_render_produces_a_jpeg_and_says_how() -> None:
    jpeg, description = noise.render_label("INGREDIENTS: Aqua, Glycerin", random.Random(3))

    assert jpeg[:3] == b"\xff\xd8\xff"  # JPEG magic number
    assert "px" in description and "jpeg" in description


VISIBLE = {
    "all present": ("INGREDIENTS: AQUA, GLYCERIN", ["Aqua", "Glycerin"], True),
    "a few OCR errors are fine": ("lNGREDIENTS: AQUA, GLYCERlN", ["Aqua", "Glycerin"], True),
    "spacing and line breaks don't matter": ("CETEARYL\nALCO HOL", ["Cetearyl Alcohol"], True),
    "a cut-off name is not visible": ("AQUA, PHEN", ["Aqua", "Phenoxyethanol"], False),
    "a missing name is not visible": ("AQUA", ["Aqua", "Glycerin"], False),
    "nothing to find": ("", [], True),
}


def test_ingredients_visible() -> None:
    for name, (text, ingredients, expected) in VISIBLE.items():
        assert ingredients_visible(text, ingredients) is expected, name


def _row(code: str, text: str, photo: str = "") -> dict:
    return {"code": code, "ingredients_text": text, "image_ingredients_url": photo}


def test_only_fully_clean_distinct_lists_are_kept() -> None:
    rows = [
        _row("1", "Aqua, Glycerin, Phenoxyethanol"),
        _row("2", "AQUA, GLYCERIN, PHENOXYETHANOL"),  # the same list again
        _row("3", "Aqua, Glycerln, Phenoxyethanol"),  # an OCR error in the source
        _row("4", "Aqua, Glycerin"),  # too short
        _row("5", ""),
    ]
    stats = Counter()

    kept = select_clean_lists(rows, stats)

    assert [item.product_code for item in kept] == ["1"]
    assert stats == Counter(
        {
            "kept": 1,
            "duplicate list": 1,
            "an entry isn't an exact CosIng name": 1,
            f"fewer than {prepare_data.MIN_ENTRIES} or more than {prepare_data.MAX_ENTRIES} "
            "entries": 1,
            "no ingredient text": 1,
        }
    )


def test_splits_never_share_a_list_and_photos_are_set_aside() -> None:
    lists = [
        CleanList(
            str(n), (f"Item {n}", "Aqua", "Glycerin"), f"https://photo/{n}" if n % 3 else None
        )
        for n in range(100)
    ]

    splits = split_lists(lists, real_reserve=10, test=15, val=5, max_train=1000)

    codes = {name: {item.product_code for item in items} for name, items in splits.items()}
    assert [len(codes[n]) for n in ("real_candidates", "test", "val", "train")] == [10, 15, 5, 70]
    for first, second in [
        ("real_candidates", "train"),
        ("test", "train"),
        ("val", "train"),
        ("test", "val"),
        ("real_candidates", "test"),
    ]:
        assert not codes[first] & codes[second], (first, second)
    assert all(item.photo_url for item in splits["real_candidates"])
    # The same input always gives the same split.
    assert split_lists(lists, 10, 15, 5, 1000) == splits
