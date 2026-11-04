import pytest
from fastapi.testclient import TestClient

FULL_PROFILE = {
    "skin_type": "combination",
    "is_sensitive": True,
    "concerns": ["acne", "redness"],
    "avoided_ingredients": [
        {"name": "Fragrance", "reason": "Makes my skin itch"},
        {"name": "  Denatured Alcohol "},
    ],
}


def test_profile_is_404_until_created(api: TestClient, alice: dict) -> None:
    assert api.get("/profile", headers=alice).status_code == 404


def test_put_creates_the_profile(api: TestClient, alice: dict) -> None:
    response = api.put("/profile", json=FULL_PROFILE, headers=alice)

    assert response.status_code == 201
    body = response.json()
    assert body["skin_type"] == "combination"
    assert body["is_sensitive"] is True
    assert body["concerns"] == ["acne", "redness"]
    # Returned alphabetically, names trimmed.
    assert body["avoided_ingredients"] == [
        {"name": "Denatured Alcohol", "reason": None, "ingredient_id": None},
        {"name": "Fragrance", "reason": "Makes my skin itch", "ingredient_id": None},
    ]
    assert api.get("/profile", headers=alice).json() == body


def test_a_second_put_replaces_everything(api: TestClient, alice: dict) -> None:
    api.put("/profile", json=FULL_PROFILE, headers=alice)

    response = api.put("/profile", json={"skin_type": "dry"}, headers=alice)

    assert response.status_code == 200
    body = response.json()
    # Omitted fields reset to their defaults: PUT means "this is the whole profile".
    assert body["skin_type"] == "dry"
    assert body["is_sensitive"] is False
    assert body["concerns"] == []
    assert body["avoided_ingredients"] == []


def test_put_can_keep_an_avoided_ingredient_from_the_previous_version(
    api: TestClient, alice: dict
) -> None:
    # Guards the delete-before-insert step: re-sending the same name must not trip the
    # unique (profile, name) constraint.
    body = {"avoided_ingredients": [{"name": "Fragrance"}]}
    api.put("/profile", json=body, headers=alice)

    response = api.put("/profile", json=body, headers=alice)

    assert response.status_code == 200
    assert [a["name"] for a in response.json()["avoided_ingredients"]] == ["Fragrance"]


def test_repeated_concerns_are_kept_once(api: TestClient, alice: dict) -> None:
    response = api.put("/profile", json={"concerns": ["acne", "aging", "acne"]}, headers=alice)

    assert response.json()["concerns"] == ["acne", "aging"]


def test_skin_type_can_be_left_unknown(api: TestClient, alice: dict) -> None:
    response = api.put("/profile", json={"is_sensitive": True}, headers=alice)

    assert response.status_code == 201
    assert response.json()["skin_type"] is None


INVALID_PROFILES = {
    "unknown skin type": {"skin_type": "glowing"},
    "unknown concern": {"concerns": ["wrinkles"]},
    "same avoided ingredient twice, any case": {
        "avoided_ingredients": [{"name": "Fragrance"}, {"name": "fragrance "}]
    },
    "blank avoided ingredient": {"avoided_ingredients": [{"name": "   "}]},
    "reason over 500 characters": {
        "avoided_ingredients": [{"name": "Fragrance", "reason": "x" * 501}]
    },
    "unknown field": {"skin_tpye": "dry"},
}


@pytest.mark.parametrize("body", INVALID_PROFILES.values(), ids=INVALID_PROFILES.keys())
def test_invalid_profiles_are_rejected(api: TestClient, alice: dict, body: dict) -> None:
    assert api.put("/profile", json=body, headers=alice).status_code == 422


def test_each_user_sees_only_their_own_profile(api: TestClient, alice: dict, bob: dict) -> None:
    api.put("/profile", json=FULL_PROFILE, headers=alice)

    assert api.get("/profile", headers=bob).status_code == 404
