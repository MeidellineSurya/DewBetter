"""Matches and personalized analysis through the API: products, scans and the profile.

Uses the real CosIng sample and rules.toml (the ingredient_db fixture).
"""

import pytest
from fastapi.testclient import TestClient

from tests.images import encode, render_label, requires_tesseract

pytestmark = pytest.mark.usefixtures("ingredient_db")

TONER = "Ingredients: Aqua, Glycolic Acid, Parfum, Linalool, Made in France"


def set_profile(api: TestClient, headers: dict, **fields) -> dict:
    response = api.put("/profile", json=fields, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


def typed_scan(api: TestClient, headers: dict, text: str) -> dict:
    response = api.post("/scans/text", json={"text": text}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def flag_codes(analysis: dict) -> list[str]:
    return [flag["code"] for flag in analysis["flags"]]


# --- matches on saved products and the profile ----------------------------------------------


def test_product_ingredients_are_matched(api: TestClient, alice: dict) -> None:
    names = ["Aqua/Water/Eau", "Fragrance", "Glycerln", "Mystery Extract"]
    response = api.post("/products", json={"name": "Cream", "ingredients": names}, headers=alice)

    matches = [line["match"] for line in response.json()["ingredients"]]

    assert [(m["inci_name"], m["method"]) for m in matches[:3]] == [
        ("AQUA", "exact"),
        ("PARFUM", "alias"),
        ("GLYCERIN", "fuzzy"),
    ]
    assert matches[0]["score"] == 1.0 and 0.75 <= matches[2]["score"] < 1
    assert matches[3] is None
    # Stored, not just computed for the response.
    product_id = response.json()["id"]
    assert api.get(f"/products/{product_id}", headers=alice).json() == response.json()


def test_avoided_ingredients_are_matched(api: TestClient, alice: dict) -> None:
    profile = set_profile(
        api, alice, avoided_ingredients=[{"name": "Fragrance"}, {"name": "Unicorn Tears"}]
    )

    matches = {a["name"]: a["match"] for a in profile["avoided_ingredients"]}
    assert matches["Fragrance"]["inci_name"] == "PARFUM"
    assert matches["Unicorn Tears"] is None


# --- scan analysis ---------------------------------------------------------------------------


def test_a_typed_scan_returns_its_analysis(api: TestClient, alice: dict) -> None:
    analysis = typed_scan(api, alice, TONER)["analysis"]

    entries = [
        (e["name"], e["match"]["inci_name"] if e["match"] else None)
        for e in analysis["ingredients"]
    ]
    assert entries == [
        ("Aqua", "AQUA"),
        ("Glycolic Acid", "GLYCOLIC ACID"),
        ("Parfum", "PARFUM"),
        ("Linalool", "LINALOOL"),
        ("Made in France", None),  # the splitter keeps it; the matcher rejects it
    ]
    # No profile yet: only the flag meant for everyone.
    assert flag_codes(analysis) == ["sun_sensitivity"]


def test_flags_follow_the_profile(api: TestClient, alice: dict) -> None:
    set_profile(api, alice, is_sensitive=True)

    analysis = typed_scan(api, alice, TONER)["analysis"]

    assert flag_codes(analysis) == [
        "exfoliant_choose_mild",
        "fragrance_sensitive_skin",
        "sun_sensitivity",
    ]
    fragrance = next(f for f in analysis["flags"] if f["code"] == "fragrance_sensitive_skin")
    assert fragrance["ingredients"] == ["Parfum", "Linalool"]
    assert {s["url"] for s in fragrance["sources"]} == {
        "https://www.fda.gov/cosmetics/cosmetic-ingredients/fragrances-cosmetics",
        "https://eur-lex.europa.eu/eli/reg/2023/1545/oj",
    }


def test_an_avoided_ingredient_is_a_warning_under_any_of_its_names(
    api: TestClient, alice: dict
) -> None:
    set_profile(api, alice, avoided_ingredients=[{"name": "Fragrance", "reason": "Itchy"}])

    [warning, *_] = typed_scan(api, alice, TONER)["analysis"]["flags"]

    assert warning["code"] == "avoided_ingredient"
    assert warning["severity"] == "warning"
    assert warning["ingredients"] == ["Parfum"]
    assert warning["message"] == "Itchy"


def test_a_fragrance_free_claim_is_not_fragrance(api: TestClient, alice: dict) -> None:
    set_profile(api, alice, is_sensitive=True)

    analysis = typed_scan(api, alice, "Aqua, Glycerin, Fragrance Free")["analysis"]

    assert analysis["ingredients"][2]["match"] is None
    assert analysis["flags"] == []


def test_a_scan_is_checked_against_my_saved_products(
    api: TestClient, alice: dict, bob: dict
) -> None:
    api.post("/products", json={"name": "Retinol Serum", "ingredients": ["Retinol"]}, headers=alice)
    api.post("/products", json={"name": "Bob's Retinol", "ingredients": ["Retinol"]}, headers=bob)

    [finding] = typed_scan(api, alice, TONER)["analysis"]["interactions"]

    assert finding["kind"] == "avoid_same_day"
    assert finding["ingredients"] == ["Glycolic Acid", "Retinol"]
    assert finding["other_product"]["name"] == "Retinol Serum"
    assert "aad.org" in finding["source"]


def test_reading_a_scan_reanalyses_it_with_my_current_profile(api: TestClient, alice: dict) -> None:
    scan = typed_scan(api, alice, TONER)
    assert "fragrance_sensitive_skin" not in flag_codes(scan["analysis"])

    set_profile(api, alice, is_sensitive=True)
    again = api.get(f"/scans/{scan['id']}", headers=alice).json()

    assert "fragrance_sensitive_skin" in flag_codes(again["analysis"])
    assert again["raw_text"] == scan["raw_text"]


def test_the_scan_list_has_no_analysis(api: TestClient, alice: dict) -> None:
    typed_scan(api, alice, TONER)

    assert "analysis" not in api.get("/scans", headers=alice).json()[0]


@requires_tesseract
def test_a_photo_scan_is_analysed_end_to_end(api: TestClient, alice: dict) -> None:
    set_profile(api, alice, is_sensitive=True)
    photo = encode(render_label("INGREDIENTS: Aqua, Glycolic Acid,\nParfum, Linalool."))

    response = api.post("/scans", files={"image": ("label", photo, "image/png")}, headers=alice)

    assert response.status_code == 201
    analysis = response.json()["analysis"]
    assert [e["match"]["inci_name"] for e in analysis["ingredients"]] == [
        "AQUA",
        "GLYCOLIC ACID",
        "PARFUM",
        "LINALOOL",
    ]
    assert "fragrance_sensitive_skin" in flag_codes(analysis)


# --- product analysis ------------------------------------------------------------------------


def test_product_analysis_compares_with_my_other_products_only(
    api: TestClient, alice: dict
) -> None:
    set_profile(api, alice, skin_type="dry")
    toner = api.post(
        "/products", json={"name": "Toner", "ingredients": ["Aqua", "Lactic Acid"]}, headers=alice
    ).json()
    api.post("/products", json={"name": "Wash", "ingredients": ["Benzoyl Peroxide"]}, headers=alice)

    analysis = api.get(f"/products/{toner['id']}/analysis", headers=alice).json()

    assert flag_codes(analysis) == ["exfoliant_choose_mild", "sun_sensitivity"]
    assert [(i["ingredients"], i["other_product"]["name"]) for i in analysis["interactions"]] == [
        (["Lactic Acid", "Benzoyl Peroxide"], "Wash")
    ]


def test_another_users_product_analysis_is_404(api: TestClient, alice: dict, bob: dict) -> None:
    bobs = api.post("/products", json={"name": "Bob's"}, headers=bob).json()

    assert api.get(f"/products/{bobs['id']}/analysis", headers=alice).status_code == 404


# --- why each flag is shown, and what was checked ---------------------------------------------


def test_each_flag_says_why_it_is_shown(api: TestClient, alice: dict) -> None:
    set_profile(
        api,
        alice,
        skin_type="dry",
        is_sensitive=True,
        concerns=["acne"],
        avoided_ingredients=[{"name": "Fragrance", "reason": "Makes my skin itch"}],
    )
    flags = {f["code"]: f for f in typed_scan(api, alice, TONER)["analysis"]["flags"]}

    assert flags["avoided_ingredient"]["shown_because"]["avoid_list"] is True
    assert flags["sun_sensitivity"]["shown_because"]["everyone"] is True
    assert flags["exfoliant_choose_mild"]["shown_because"] == {
        "everyone": False,
        "avoid_list": False,
        "sensitive": True,
        "skin_type": "dry",
        "concerns": ["acne"],
    }


def test_an_analysis_says_how_many_checks_applied(api: TestClient, alice: dict) -> None:
    # No profile yet: only the flag shown to everyone applies. Every pairing rule always does.
    before = typed_scan(api, alice, "Aqua, Glycerin")["analysis"]["rules_checked"]
    set_profile(api, alice, skin_type="dry", is_sensitive=True, concerns=["acne"])
    after = typed_scan(api, alice, "Aqua, Glycerin")["analysis"]["rules_checked"]

    assert before == {"skin_checks": 1, "pairing_rules": 3}
    assert after == {"skin_checks": 4, "pairing_rules": 3}


def test_a_clash_keeps_dewbetters_reading_apart_from_the_source(
    api: TestClient, alice: dict
) -> None:
    [finding] = typed_scan(api, alice, "Retinol, Glycolic Acid")["analysis"]["interactions"]

    assert finding["reason"].startswith("Retinoids can make skin more sensitive or peel")
    assert finding["interpretation"].startswith("The AAD doesn't give a schedule.")
