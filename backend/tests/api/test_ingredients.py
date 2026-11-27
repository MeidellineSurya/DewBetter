"""One ingredient's detail page: names, CosIng functions, DewBetter groups, and the flags and
never-together rules it is part of, each with sources.

Uses the real CosIng sample and rules.toml (the ingredient_db fixture).
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Ingredient

pytestmark = pytest.mark.usefixtures("ingredient_db")


def ingredient(api: TestClient, headers: dict, db: Session, inci_name: str) -> dict:
    ingredient_id = db.scalar(select(Ingredient.id).where(Ingredient.inci_name == inci_name))
    response = api.get(f"/ingredients/{ingredient_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_glycolic_acid(api: TestClient, alice: dict, db: Session) -> None:
    detail = ingredient(api, alice, db, "GLYCOLIC ACID")

    assert detail["in_cosing"] is True
    # CosIng lists it only as buffering: its exfoliating group comes from the FDA, below.
    assert detail["functions"] == ["BUFFERING"]
    [group] = detail["groups"]
    assert group["label"] == "exfoliating acid (AHA or BHA)"
    assert "\n" not in group["interpretation"]  # one paragraph, not rules.toml's line breaks
    assert any("fda.gov" in source["url"] for source in group["sources"])
    pairs = {(rule["kind"], rule["with_group"]) for rule in detail["pairing_rules"]}
    assert pairs == {("avoid_same_day", "retinoid"), ("avoid_same_day", "benzoyl peroxide")}
    # No profile yet: only the flag shown to everyone applies to this person.
    assert [flag["code"] for flag in detail["flags_for_you"]] == ["sun_sensitivity"]


def test_flags_for_you_follow_the_profile(api: TestClient, alice: dict, db: Session) -> None:
    api.put("/profile", json={"is_sensitive": True}, headers=alice)

    detail = ingredient(api, alice, db, "GLYCOLIC ACID")

    codes = [flag["code"] for flag in detail["flags_for_you"]]
    assert codes == ["sun_sensitivity", "exfoliant_choose_mild"]
    assert detail["flags_for_you"][1]["shown_because"]["sensitive"] is True


def test_tretinoin_other_names_and_two_groups(api: TestClient, alice: dict, db: Session) -> None:
    detail = ingredient(api, alice, db, "RETINOIC ACID")

    names = {other["name"]: other["source"]["url"] for other in detail["other_names"]}
    assert "pubchem.ncbi.nlm.nih.gov" in names["TRETINOIN"]
    assert detail["functions"] == []  # CosIng says NOT REPORTED
    assert {group["key"] for group in detail["groups"]} == {"retinoid", "tretinoin"}
    kinds = {(rule["kind"], rule["with_group"]) for rule in detail["pairing_rules"]}
    assert ("avoid_same_session", "benzoyl peroxide") in kinds
    assert ("avoid_same_day", "exfoliating acid (AHA or BHA)") in kinds


def test_an_ingredient_cosing_lacks_says_dewbetter_added_it(
    api: TestClient, alice: dict, db: Session
) -> None:
    detail = ingredient(api, alice, db, "ADAPALENE")

    assert detail["in_cosing"] is False
    assert detail["added_by_dewbetter"]["description"].startswith("A retinoid acne medicine")
    assert detail["functions"] == []
    # A retinoid, so the same-day rule applies; the tretinoin-only timing rule doesn't.
    kinds = {(rule["kind"], rule["with_group"]) for rule in detail["pairing_rules"]}
    assert kinds == {("avoid_same_day", "exfoliating acid (AHA or BHA)")}


def test_an_avoided_ingredient_shows_the_avoid_flag(
    api: TestClient, alice: dict, db: Session
) -> None:
    api.put("/profile", json={"avoided_ingredients": [{"name": "Fragrance"}]}, headers=alice)

    detail = ingredient(api, alice, db, "PARFUM")

    assert detail["flags_for_you"][0]["title"] == "Contains Fragrance, which you avoid"
    assert detail["flags_for_you"][0]["shown_because"]["avoid_list"] is True


def test_unknown_ingredient_is_404_and_signing_in_is_required(
    api: TestClient, alice: dict, db: Session
) -> None:
    assert api.get(f"/ingredients/{uuid.uuid4()}", headers=alice).status_code == 404
    glycerin = db.scalar(select(Ingredient.id).where(Ingredient.inci_name == "GLYCERIN"))
    assert api.get(f"/ingredients/{glycerin}").status_code == 401
