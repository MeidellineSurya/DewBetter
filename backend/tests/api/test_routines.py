import pytest
from fastapi.testclient import TestClient

from tests.api.test_products import create_product


def create_routine(api: TestClient, headers: dict, name: str = "Evening", **fields) -> dict:
    response = api.post("/routines", json={"name": name} | fields, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def set_rule(api: TestClient, headers: dict, routine: dict, product: dict, **rule):
    body = {"time_of_day": "pm", "frequency": {"kind": "daily"}} | rule
    return api.put(
        f"/routines/{routine['id']}/products/{product['id']}", json=body, headers=headers
    )


# --- routines --------------------------------------------------------------------------------


def test_create_then_get_a_routine(api: TestClient, alice: dict) -> None:
    routine = create_routine(api, alice, "  Morning ")

    assert routine["name"] == "Morning"
    assert routine["is_active"] is True
    assert routine["rules"] == []
    assert api.get(f"/routines/{routine['id']}", headers=alice).json() == routine


def test_a_user_can_have_several_routines(api: TestClient, alice: dict) -> None:
    create_routine(api, alice, "Summer", is_active=False)
    create_routine(api, alice, "Evening")
    create_routine(api, alice, "Morning")

    names = [r["name"] for r in api.get("/routines", headers=alice).json()]

    assert names == ["Evening", "Morning", "Summer"]


def test_a_duplicate_routine_name_is_409_and_the_session_recovers(
    api: TestClient, alice: dict
) -> None:
    create_routine(api, alice, "Evening")

    assert api.post("/routines", json={"name": "Evening"}, headers=alice).status_code == 409
    # After the rolled-back failure, the next request still works.
    create_routine(api, alice, "Morning")


def test_renaming_onto_an_existing_name_is_409(api: TestClient, alice: dict) -> None:
    create_routine(api, alice, "Evening")
    morning = create_routine(api, alice, "Morning")

    response = api.patch(f"/routines/{morning['id']}", json={"name": "Evening"}, headers=alice)

    assert response.status_code == 409


def test_two_users_can_each_have_an_evening_routine(
    api: TestClient, alice: dict, bob: dict
) -> None:
    create_routine(api, alice, "Evening")
    create_routine(api, bob, "Evening")


def test_patch_can_deactivate_a_routine(api: TestClient, alice: dict) -> None:
    routine = create_routine(api, alice)

    response = api.patch(f"/routines/{routine['id']}", json={"is_active": False}, headers=alice)

    assert response.json()["is_active"] is False
    assert response.json()["name"] == "Evening"


@pytest.mark.parametrize("body", [{"name": None}, {"is_active": None}, {"name": "  "}])
def test_patch_rejects_null_or_blank_values(api: TestClient, alice: dict, body: dict) -> None:
    routine = create_routine(api, alice)

    assert api.patch(f"/routines/{routine['id']}", json=body, headers=alice).status_code == 422


def test_deleting_a_routine_keeps_its_products(api: TestClient, alice: dict) -> None:
    routine = create_routine(api, alice)
    product = create_product(api, alice)
    set_rule(api, alice, routine, product)

    assert api.delete(f"/routines/{routine['id']}", headers=alice).status_code == 204

    assert api.get(f"/routines/{routine['id']}", headers=alice).status_code == 404
    assert api.get(f"/products/{product['id']}", headers=alice).status_code == 200


def test_another_users_routine_is_404_for_every_action(
    api: TestClient, alice: dict, bob: dict
) -> None:
    url = f"/routines/{create_routine(api, bob)['id']}"

    assert api.get(url, headers=alice).status_code == 404
    assert api.patch(url, json={"name": "Mine"}, headers=alice).status_code == 404
    assert api.delete(url, headers=alice).status_code == 404
    assert len(api.get("/routines", headers=alice).json()) == 0


# --- schedule rules --------------------------------------------------------------------------


def test_add_a_product_then_replace_its_rule(api: TestClient, alice: dict) -> None:
    routine = create_routine(api, alice)
    product = create_product(api, alice, name="Retinol Serum")

    added = set_rule(
        api, alice, routine, product, frequency={"kind": "every_n_days", "every_n_days": 2}
    )
    assert added.status_code == 201
    assert added.json() == {
        "product_id": product["id"],
        "product_name": "Retinol Serum",
        "time_of_day": "pm",
        "frequency": {"kind": "every_n_days", "every_n_days": 2},
    }

    replaced = set_rule(api, alice, routine, product, time_of_day="am")
    assert replaced.status_code == 200

    rules = api.get(f"/routines/{routine['id']}", headers=alice).json()["rules"]
    assert len(rules) == 1
    assert rules[0]["time_of_day"] == "am"
    assert rules[0]["frequency"] == {"kind": "daily"}


def test_one_product_can_follow_different_rules_in_two_routines(
    api: TestClient, alice: dict
) -> None:
    summer = create_routine(api, alice, "Summer")
    winter = create_routine(api, alice, "Winter")
    retinol = create_product(api, alice, name="Retinol Serum")

    set_rule(api, alice, summer, retinol, frequency={"kind": "times_per_week", "times_per_week": 2})
    set_rule(api, alice, winter, retinol, frequency={"kind": "every_n_days", "every_n_days": 2})

    summer_rule = api.get(f"/routines/{summer['id']}", headers=alice).json()["rules"][0]
    winter_rule = api.get(f"/routines/{winter['id']}", headers=alice).json()["rules"][0]
    assert summer_rule["frequency"]["kind"] == "times_per_week"
    assert winter_rule["frequency"]["kind"] == "every_n_days"


VALID_FREQUENCIES = {
    "daily": ({"kind": "daily"}, {"kind": "daily"}),
    "every 3 days": (
        {"kind": "every_n_days", "every_n_days": 3},
        {"kind": "every_n_days", "every_n_days": 3},
    ),
    "twice a week": (
        {"kind": "times_per_week", "times_per_week": 2},
        {"kind": "times_per_week", "times_per_week": 2},
    ),
    "weekdays are sorted and deduplicated": (
        {"kind": "weekdays", "weekdays": [3, 0, 3]},
        {"kind": "weekdays", "weekdays": [0, 3]},
    ),
}


@pytest.mark.parametrize(
    ("sent", "stored"), VALID_FREQUENCIES.values(), ids=VALID_FREQUENCIES.keys()
)
def test_valid_frequencies_round_trip(
    api: TestClient, alice: dict, sent: dict, stored: dict
) -> None:
    routine = create_routine(api, alice)
    set_rule(api, alice, routine, create_product(api, alice), frequency=sent)

    rule = api.get(f"/routines/{routine['id']}", headers=alice).json()["rules"][0]

    assert rule["frequency"] == stored


INVALID_RULES = {
    "every_n_days without the number": {"frequency": {"kind": "every_n_days"}},
    "every 1 day": {"frequency": {"kind": "every_n_days", "every_n_days": 1}},
    "every 32 days": {"frequency": {"kind": "every_n_days", "every_n_days": 32}},
    "daily with an extra field": {"frequency": {"kind": "daily", "every_n_days": 2}},
    "8 times a week": {"frequency": {"kind": "times_per_week", "times_per_week": 8}},
    "no weekdays": {"frequency": {"kind": "weekdays", "weekdays": []}},
    "weekday 7": {"frequency": {"kind": "weekdays", "weekdays": [7]}},
    "unknown kind": {"frequency": {"kind": "hourly"}},
    "missing frequency": {"frequency": None},
    "unknown time of day": {"time_of_day": "noon"},
}


@pytest.mark.parametrize("rule", INVALID_RULES.values(), ids=INVALID_RULES.keys())
def test_invalid_rules_are_rejected(api: TestClient, alice: dict, rule: dict) -> None:
    routine = create_routine(api, alice)

    response = set_rule(api, alice, routine, create_product(api, alice), **rule)

    assert response.status_code == 422


def test_cannot_put_another_users_product_in_my_routine(
    api: TestClient, alice: dict, bob: dict
) -> None:
    my_routine = create_routine(api, alice)
    bobs_product = create_product(api, bob)

    response = set_rule(api, alice, my_routine, bobs_product)

    assert response.status_code == 404
    assert response.json()["detail"] == "Product not found"


def test_cannot_add_my_product_to_another_users_routine(
    api: TestClient, alice: dict, bob: dict
) -> None:
    bobs_routine = create_routine(api, bob)
    my_product = create_product(api, alice)

    response = set_rule(api, alice, bobs_routine, my_product)

    assert response.status_code == 404
    assert response.json()["detail"] == "Routine not found"


def test_remove_a_product_from_a_routine(api: TestClient, alice: dict) -> None:
    routine = create_routine(api, alice)
    product = create_product(api, alice)
    set_rule(api, alice, routine, product)
    url = f"/routines/{routine['id']}/products/{product['id']}"

    assert api.delete(url, headers=alice).status_code == 204
    assert api.delete(url, headers=alice).status_code == 404
    assert api.get(f"/products/{product['id']}", headers=alice).status_code == 200


def test_rules_are_listed_in_the_order_they_were_added(api: TestClient, alice: dict) -> None:
    routine = create_routine(api, alice)
    for name in ["toner", "Cleanser", "Moisturizer"]:
        set_rule(api, alice, routine, create_product(api, alice, name=name))

    rules = api.get(f"/routines/{routine['id']}", headers=alice).json()["rules"]

    assert [r["product_name"] for r in rules] == ["toner", "Cleanser", "Moisturizer"]


def test_reorder_a_routine(api: TestClient, alice: dict) -> None:
    routine = create_routine(api, alice)
    products = [create_product(api, alice, name=n) for n in ["Toner", "Serum", "Cream"]]
    for product in products:
        set_rule(api, alice, routine, product)
    toner, serum, cream = (p["id"] for p in products)

    response = api.put(
        f"/routines/{routine['id']}/order",
        json={"product_ids": [cream, toner, serum]},
        headers=alice,
    )

    assert response.status_code == 200, response.text
    assert [r["product_name"] for r in response.json()["rules"]] == ["Cream", "Toner", "Serum"]
    # Replacing a rule keeps its place; a new product goes last.
    set_rule(api, alice, routine, products[0], time_of_day="am")
    set_rule(api, alice, routine, create_product(api, alice, name="Oil"))
    rules = api.get(f"/routines/{routine['id']}", headers=alice).json()["rules"]
    assert [r["product_name"] for r in rules] == ["Cream", "Toner", "Serum", "Oil"]


@pytest.mark.parametrize("which", ["missing", "duplicate", "stranger"])
def test_a_reorder_must_name_each_product_once(api: TestClient, alice: dict, which: str) -> None:
    routine = create_routine(api, alice)
    products = [create_product(api, alice, name=n) for n in ["Toner", "Serum"]]
    for product in products:
        set_rule(api, alice, routine, product)
    ids = [p["id"] for p in products]
    stranger = create_product(api, alice, name="Not in it")["id"]
    body = {
        "missing": [ids[0]],
        "duplicate": [ids[0], ids[0]],
        "stranger": [ids[0], stranger],
    }[which]

    response = api.put(
        f"/routines/{routine['id']}/order", json={"product_ids": body}, headers=alice
    )

    assert response.status_code == 422
    rules = api.get(f"/routines/{routine['id']}", headers=alice).json()["rules"]
    assert [r["product_name"] for r in rules] == ["Toner", "Serum"]


def test_another_users_routine_cannot_be_reordered(api: TestClient, alice: dict, bob: dict) -> None:
    routine = create_routine(api, alice)
    response = api.put(f"/routines/{routine['id']}/order", json={"product_ids": []}, headers=bob)
    assert response.status_code == 404
