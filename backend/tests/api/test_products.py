import uuid

import pytest
from fastapi.testclient import TestClient


def create_product(api: TestClient, headers: dict, **fields) -> dict:
    response = api.post("/products", json={"name": "Night Serum"} | fields, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_keeps_label_order_and_trims_names(api: TestClient, alice: dict) -> None:
    product = create_product(
        api,
        alice,
        name="  Night Serum ",
        brand="Acme",
        ingredients=[" Water", "Retinol", "Squalane"],
    )

    assert product["name"] == "Night Serum"
    assert product["brand"] == "Acme"
    # No ingredient database loaded in this test, so nothing matches.
    assert product["ingredients"] == [
        {"position": 1, "name": "Water", "match": None},
        {"position": 2, "name": "Retinol", "match": None},
        {"position": 3, "name": "Squalane", "match": None},
    ]


def test_a_product_needs_only_a_name(api: TestClient, alice: dict) -> None:
    product = create_product(api, alice, name="Homemade toner")

    assert product["brand"] is None
    assert product["notes"] is None
    assert product["ingredients"] == []


def test_list_shows_only_my_products_sorted_by_name(
    api: TestClient, alice: dict, bob: dict
) -> None:
    create_product(api, alice, name="Toner")
    create_product(api, alice, name="Cleanser")
    create_product(api, bob, name="Bob's moisturizer")

    names = [p["name"] for p in api.get("/products", headers=alice).json()]

    assert names == ["Cleanser", "Toner"]


def test_patch_changes_only_the_fields_sent(api: TestClient, alice: dict) -> None:
    product = create_product(api, alice, brand="Acme", notes="Use sparingly")
    url = f"/products/{product['id']}"

    renamed = api.patch(url, json={"name": "Retinol Serum"}, headers=alice).json()
    assert (renamed["name"], renamed["brand"], renamed["notes"]) == (
        "Retinol Serum",
        "Acme",
        "Use sparingly",
    )

    cleared = api.patch(url, json={"brand": None}, headers=alice).json()
    assert cleared["brand"] is None
    assert cleared["notes"] == "Use sparingly"


def test_patch_replaces_the_whole_ingredient_list(api: TestClient, alice: dict) -> None:
    product = create_product(api, alice, ingredients=["Water", "Glycerin", "Retinol"])

    # Reuses names and positions from the old list, which exercises delete-before-insert.
    response = api.patch(
        f"/products/{product['id']}", json={"ingredients": ["Retinol", "Water"]}, headers=alice
    )

    assert response.status_code == 200
    assert [(i["position"], i["name"]) for i in response.json()["ingredients"]] == [
        (1, "Retinol"),
        (2, "Water"),
    ]


INVALID_PRODUCTS = {
    "blank name": {"name": "   "},
    "201-character name": {"name": "x" * 201},
    "blank ingredient": {"name": "Serum", "ingredients": ["Water", " "]},
    "151 ingredients": {"name": "Serum", "ingredients": [f"Ingredient {i}" for i in range(151)]},
    "unknown field": {"name": "Serum", "price": 12},
}


@pytest.mark.parametrize("body", INVALID_PRODUCTS.values(), ids=INVALID_PRODUCTS.keys())
def test_invalid_products_are_rejected(api: TestClient, alice: dict, body: dict) -> None:
    assert api.post("/products", json=body, headers=alice).status_code == 422


@pytest.mark.parametrize("field", ["name", "ingredients"])
def test_patch_cannot_null_a_required_field(api: TestClient, alice: dict, field: str) -> None:
    product = create_product(api, alice)

    response = api.patch(f"/products/{product['id']}", json={field: None}, headers=alice)

    assert response.status_code == 422


def test_another_users_product_is_404_for_every_action(
    api: TestClient, alice: dict, bob: dict
) -> None:
    url = f"/products/{create_product(api, bob)['id']}"

    assert api.get(url, headers=alice).status_code == 404
    assert api.patch(url, json={"name": "Mine now"}, headers=alice).status_code == 404
    assert api.delete(url, headers=alice).status_code == 404
    # Bob's product is untouched.
    assert api.get(url, headers=bob).json()["name"] == "Night Serum"


def test_unknown_and_malformed_ids(api: TestClient, alice: dict) -> None:
    assert api.get(f"/products/{uuid.uuid4()}", headers=alice).status_code == 404
    assert api.get("/products/not-a-uuid", headers=alice).status_code == 422


def test_deleting_a_product_removes_it_from_routines(api: TestClient, alice: dict) -> None:
    product = create_product(api, alice)
    routine = api.post("/routines", json={"name": "Evening"}, headers=alice).json()
    api.put(
        f"/routines/{routine['id']}/products/{product['id']}",
        json={"time_of_day": "pm", "frequency": {"kind": "daily"}},
        headers=alice,
    )

    assert api.delete(f"/products/{product['id']}", headers=alice).status_code == 204

    assert api.get(f"/products/{product['id']}", headers=alice).status_code == 404
    assert api.get(f"/routines/{routine['id']}", headers=alice).json()["rules"] == []
