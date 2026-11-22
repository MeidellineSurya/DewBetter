"""The local label-checking page's API."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from label_tool import create_app


@pytest.fixture
def setup(tmp_path: Path) -> tuple[TestClient, Path]:
    labels = tmp_path / "labels"
    photos = tmp_path / "photos"
    labels.mkdir()
    photos.mkdir()
    (photos / "obf-1.jpg").write_bytes(b"\xff\xd8\xff fake jpeg")
    record = {
        "id": "obf-1",
        "photo": "photos/obf-1.jpg",
        "source": "https://example.org/product/1",
        "ocr_text": "AQUA, GLYCERlN",
        "draft_from": "a draft",
        "draft_ingredients": ["AQUA", "GLYCERIN"],
        "ingredients": None,
        "checked": False,
        "notes": "",
    }
    (labels / "obf-1.json").write_text(json.dumps(record))
    return TestClient(create_app(labels_dir=labels, real_dir=tmp_path)), labels


def test_lists_labels_with_their_state(setup) -> None:
    client, _ = setup

    assert client.get("/api/labels").json() == [{"id": "obf-1", "checked": False}]


def test_saving_writes_the_list_and_marks_it_checked(setup) -> None:
    client, labels = setup

    response = client.put(
        "/api/labels/obf-1",
        json={"ingredients": [" AQUA ", "", "GLYCERIN", "PARFUM"], "notes": " cut off "},
    )

    assert response.status_code == 200
    saved = json.loads((labels / "obf-1.json").read_text())
    assert saved["ingredients"] == ["AQUA", "GLYCERIN", "PARFUM"]
    assert saved["checked"] is True
    assert saved["notes"] == "cut off"
    assert saved["draft_ingredients"] == ["AQUA", "GLYCERIN"]  # everything else is kept


def test_an_empty_list_means_no_ingredients_on_the_photo(setup) -> None:
    client, labels = setup

    client.put("/api/labels/obf-1", json={"ingredients": [], "notes": "wrong side of the box"})

    saved = json.loads((labels / "obf-1.json").read_text())
    assert saved["ingredients"] == [] and saved["checked"] is True


def test_serves_the_photo(setup) -> None:
    client, _ = setup

    response = client.get("/photo/obf-1")

    assert response.status_code == 200
    assert response.content.startswith(b"\xff\xd8\xff")


@pytest.mark.parametrize("bad_id", ["missing", "..%2F..%2Fsecret", "obf-1.json"])
def test_only_existing_labels_can_be_read_or_written(setup, bad_id: str) -> None:
    client, _ = setup

    assert client.get(f"/api/labels/{bad_id}").status_code == 404
    assert client.put(f"/api/labels/{bad_id}", json={"ingredients": []}).status_code == 404
    assert client.get(f"/photo/{bad_id}").status_code == 404


def test_a_photo_path_outside_the_folder_is_refused(setup, tmp_path: Path) -> None:
    client, labels = setup
    record = json.loads((labels / "obf-1.json").read_text())
    record["photo"] = "../../etc/passwd"
    (labels / "obf-1.json").write_text(json.dumps(record))

    assert client.get("/photo/obf-1").status_code == 404


def test_split_uses_the_api_splitter(setup) -> None:
    client, _ = setup

    response = client.post("/api/split", json={"text": "Aqua, 1,2-Hexanediol, Parfum (Fragrance)"})

    assert response.json() == ["Aqua", "1,2-Hexanediol", "Parfum (Fragrance)"]


def test_the_page_loads(setup) -> None:
    client, _ = setup

    response = client.get("/")

    assert response.status_code == 200
    assert "Label checker" in response.text
