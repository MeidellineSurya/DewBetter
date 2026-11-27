"""Known never-together cases, end to end: save products, read GET /conflicts.

Every test here loads the real CosIng sample and rules.toml (the ingredient_db fixture).
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ingredients.importer import LoadReport

pytestmark = pytest.mark.usefixtures("ingredient_db")


def product(api: TestClient, headers: dict, name: str, *ingredients: str) -> str:
    response = api.post(
        "/products", json={"name": name, "ingredients": list(ingredients)}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def conflicts(api: TestClient, headers: dict, **params) -> list[dict]:
    response = api.get("/conflicts", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def summary(api: TestClient, headers: dict) -> set[tuple]:
    """Each mark as (source, product names, kind, clashing ingredients)."""
    return {
        (
            c["source"],
            frozenset(p["name"] for p in c["products"]),
            c["kind"],
            frozenset(c["ingredients"] or ()),
        )
        for c in conflicts(api, headers)
    }


# --- known cases -------------------------------------------------------------------------------

KNOWN_CASES = {
    "retinol and a glycolic acid toner: separate days (AAD)": (
        ["Aqua", "Retinol", "Squalane"],
        ["Aqua", "Glycolic Acid", "Glycerin"],
        {("avoid_same_day", frozenset({"RETINOL", "GLYCOLIC ACID"}))},
    ),
    "tretinoin and benzoyl peroxide: separate sessions (Martin 1998)": (
        ["Tretinoin 0.025%", "Glycerin"],  # matched through the TRETINOIN alias
        ["Benzoyl Peroxide 5%", "Aqua"],
        {("avoid_same_session", frozenset({"RETINOIC ACID", "BENZOYL PEROXIDE"}))},
    ),
    "benzoyl peroxide and salicylic acid: separate days (AAD)": (
        ["Benzoyl Peroxide 2.5%"],
        ["Salicylic Acid 2%", "Aqua"],
        {("avoid_same_day", frozenset({"BENZOYL PEROXIDE", "SALICYLIC ACID"}))},
    ),
    "adapalene and an AHA: separate days (AAD lists adapalene as a retinoid)": (
        ["Adapalene 0.1%"],
        ["Lactic Acid"],
        {("avoid_same_day", frozenset({"ADAPALENE", "LACTIC ACID"}))},
    ),
    "an OCR misread still counts": (
        ["Aqua", "Retin0l"],
        ["Glycolic Acid"],
        {("avoid_same_day", frozenset({"RETINOL", "GLYCOLIC ACID"}))},
    ),
    "adapalene and benzoyl peroxide: no rule, adapalene stayed stable (Martin 1998)": (
        ["Adapalene 0.1%"],
        ["Benzoyl Peroxide 2.5%"],
        set(),
    ),
    "vitamin C and niacinamide: no rule, a myth": (
        ["Ascorbic Acid", "Aqua"],
        ["Niacinamide", "Aqua"],
        set(),
    ),
    "retinol and citric acid: no rule, citric acid is left out as a pH adjuster": (
        ["Retinol"],
        ["Aqua", "Citric Acid"],
        set(),
    ),
    "retinyl palmitate and glycolic acid: no rule, no source covers retinyl esters": (
        ["Retinyl Palmitate"],
        ["Glycolic Acid"],
        set(),
    ),
    "retinol and benzoyl peroxide: no rule, the study tested tretinoin only": (
        ["Retinol"],
        ["Benzoyl Peroxide"],
        set(),
    ),
}


@pytest.mark.parametrize("first, second, expected", KNOWN_CASES.values(), ids=KNOWN_CASES.keys())
def test_known_conflict_cases(
    api: TestClient, alice: dict, first: list, second: list, expected: set
) -> None:
    product(api, alice, "First", *first)
    product(api, alice, "Second", *second)

    found = {(kind, ingredients) for _, _, kind, ingredients in summary(api, alice)}

    assert found == expected


def test_a_derived_mark_explains_itself(api: TestClient, alice: dict) -> None:
    serum = product(api, alice, "Night serum", "Retinol")
    toner = product(api, alice, "Toner", "Glycolic Acid")

    [mark] = conflicts(api, alice)

    assert mark["source"] == "ingredient_rule"
    assert {p["id"] for p in mark["products"]} == {serum, toner}
    assert "American Academy of Dermatology" in mark["reason"]
    # DewBetter's reading comes separately, so the app can show it as its own note.
    assert "conservative reading" not in mark["reason"]
    assert "conservative reading" in mark["interpretation"]
    assert "aad.org" in mark["source_citation"]
    assert mark["note"] is None


def test_one_mark_per_clashing_rule(api: TestClient, alice: dict) -> None:
    product(api, alice, "Double retinoid", "Retinol", "Adapalene")
    product(api, alice, "Toner", "Glycolic Acid")

    assert {i for _, _, _, i in summary(api, alice)} == {
        frozenset({"RETINOL", "GLYCOLIC ACID"}),
        frozenset({"ADAPALENE", "GLYCOLIC ACID"}),
    }


def test_one_product_containing_both_is_not_marked_against_itself(
    api: TestClient, alice: dict
) -> None:
    combined = product(api, alice, "Retinol peel", "Retinol", "Glycolic Acid")

    assert conflicts(api, alice) == []
    # The analysis still points it out, as a finding within the product.
    analysis = api.get(f"/products/{combined}/analysis", headers=alice).json()
    assert [(i["ingredients"], i["other_product"]) for i in analysis["interactions"]] == [
        (["Retinol", "Glycolic Acid"], None)
    ]


def test_editing_the_ingredients_updates_the_marks(api: TestClient, alice: dict) -> None:
    product(api, alice, "Serum", "Retinol")
    toner = product(api, alice, "Toner", "Glycolic Acid")
    assert len(conflicts(api, alice)) == 1

    api.patch(f"/products/{toner}", json={"ingredients": ["Aqua", "Glycerin"]}, headers=alice)
    assert conflicts(api, alice) == []

    api.patch(f"/products/{toner}", json={"ingredients": ["Salicylic Acid"]}, headers=alice)
    assert {i for _, _, _, i in summary(api, alice)} == {frozenset({"RETINOL", "SALICYLIC ACID"})}


def test_an_unchanged_mark_keeps_its_id(api: TestClient, alice: dict) -> None:
    serum = product(api, alice, "Serum", "Retinol")
    product(api, alice, "Toner", "Glycolic Acid")
    [before] = conflicts(api, alice)

    api.patch(f"/products/{serum}", json={"ingredients": ["Aqua", "Retinol"]}, headers=alice)

    assert [c["id"] for c in conflicts(api, alice)] == [before["id"]]


def test_renaming_alone_keeps_the_marks(api: TestClient, alice: dict) -> None:
    serum = product(api, alice, "Serum", "Retinol")
    product(api, alice, "Toner", "Glycolic Acid")

    api.patch(f"/products/{serum}", json={"name": "Night Serum"}, headers=alice)

    assert {n for _, names, _, _ in summary(api, alice) for n in names} == {"Night Serum", "Toner"}


def test_deleting_a_product_deletes_its_marks(api: TestClient, alice: dict) -> None:
    product(api, alice, "Serum", "Retinol")
    toner = product(api, alice, "Toner", "Glycolic Acid")

    api.delete(f"/products/{toner}", headers=alice)

    assert conflicts(api, alice) == []


def test_marks_are_only_between_one_users_products(api: TestClient, alice: dict, bob: dict) -> None:
    product(api, alice, "Alice's serum", "Retinol")
    product(api, bob, "Bob's toner", "Glycolic Acid")

    assert conflicts(api, alice) == []
    assert conflicts(api, bob) == []


def test_filter_by_product(api: TestClient, alice: dict) -> None:
    serum = product(api, alice, "Serum", "Retinol")
    product(api, alice, "Toner", "Glycolic Acid")
    wash = product(api, alice, "Wash", "Benzoyl Peroxide")
    product(api, alice, "Peel", "Lactic Acid")

    marks = conflicts(api, alice, product_id=wash)

    assert len(conflicts(api, alice)) == 4  # serum and wash, each with toner and peel
    assert len(marks) == 2
    assert all(wash in {p["id"] for p in m["products"]} for m in marks)
    assert serum not in {p["id"] for m in marks for p in m["products"]}


# --- user-declared marks -------------------------------------------------------------------


def declare(api: TestClient, headers: dict, a: str, b: str, note: str | None = None):
    return api.post("/conflicts", json={"product_ids": [a, b], "note": note}, headers=headers)


def test_a_user_can_declare_any_pair(api: TestClient, alice: dict) -> None:
    cream = product(api, alice, "Cream", "Aqua")
    mask = product(api, alice, "Mask", "Glycerin")

    response = declare(api, alice, mask, cream, note="Stings together")

    assert response.status_code == 201
    mark = response.json()
    assert mark["source"] == "user"
    assert mark["kind"] == "avoid_same_day"  # "never together" means not on the same day
    assert mark["reason"] is None and mark["ingredients"] is None
    assert mark["note"] == "Stings together"
    assert conflicts(api, alice) == [mark]


def test_declaring_a_pair_twice_is_409_in_either_order(api: TestClient, alice: dict) -> None:
    cream = product(api, alice, "Cream", "Aqua")
    mask = product(api, alice, "Mask", "Glycerin")
    declare(api, alice, cream, mask)

    assert declare(api, alice, mask, cream).status_code == 409


def test_a_user_mark_can_sit_beside_a_derived_one(api: TestClient, alice: dict) -> None:
    serum = product(api, alice, "Serum", "Retinol")
    toner = product(api, alice, "Toner", "Glycolic Acid")

    assert declare(api, alice, serum, toner).status_code == 201
    assert {source for source, _, _, _ in summary(api, alice)} == {"user", "ingredient_rule"}


def test_declaring_needs_two_of_my_own_products(api: TestClient, alice: dict, bob: dict) -> None:
    mine = product(api, alice, "Cream", "Aqua")
    bobs = product(api, bob, "Bob's mask", "Aqua")

    assert declare(api, alice, mine, bobs).status_code == 404
    assert declare(api, alice, mine, str(uuid.uuid4())).status_code == 404
    assert declare(api, alice, mine, mine).status_code == 422
    single = api.post("/conflicts", json={"product_ids": [mine]}, headers=alice)
    assert single.status_code == 422


def test_only_user_marks_can_be_deleted(api: TestClient, alice: dict, bob: dict) -> None:
    serum = product(api, alice, "Serum", "Retinol")
    toner = product(api, alice, "Toner", "Glycolic Acid")
    [derived] = conflicts(api, alice)
    declared = declare(api, alice, serum, toner).json()

    assert api.delete(f"/conflicts/{derived['id']}", headers=alice).status_code == 409
    assert api.delete(f"/conflicts/{declared['id']}", headers=bob).status_code == 404
    assert api.delete(f"/conflicts/{declared['id']}", headers=alice).status_code == 204
    assert [c["id"] for c in conflicts(api, alice)] == [derived["id"]]


def test_recomputing_never_touches_user_marks(api: TestClient, alice: dict) -> None:
    serum = product(api, alice, "Serum", "Retinol")
    toner = product(api, alice, "Toner", "Glycolic Acid")
    declare(api, alice, serum, toner)

    api.patch(f"/products/{toner}", json={"ingredients": ["Aqua"]}, headers=alice)

    assert {source for source, _, _, _ in summary(api, alice)} == {"user"}


def test_the_sample_database_is_loaded(ingredient_db: LoadReport) -> None:
    # Guards the tests above: with no ingredients loaded they would trivially see no marks.
    assert ingredient_db.interaction_pairs == 31
