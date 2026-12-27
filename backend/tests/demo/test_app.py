"""The demo's web app: the page, /check, /health, the limits, and what it never does (D-071).

Uses the real CosIng sample and rules.toml (the ingredient_db fixture), the real Tesseract on
rendered labels, and a fake Ollama (the fake_ollama fixture).
"""

import html
import logging
import re
from collections.abc import Iterator
from pathlib import Path

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.config import get_settings
from app.db import get_db
from app.demo import main
from tests.images import blank_png, label_png, requires_tesseract
from tests.ollama import FakeOllama

pytestmark = pytest.mark.usefixtures("ingredient_db")

PAIR = "Aqua, Retinol, Glycolic Acid"  # a never-together pair, and a flag for everyone


@pytest.fixture
def demo(db: Session) -> Iterator[TestClient]:
    app = main.create_app()
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as client:
        yield client


@pytest.fixture
def sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    photo = tmp_path / "sample-label.jpg"
    photo.write_bytes(label_png())
    monkeypatch.setattr(main, "SAMPLE_PHOTO", photo)
    return photo


def shown(response: httpx.Response) -> str:
    """The page's text as a visitor reads it: Jinja writes an apostrophe as &#39;."""
    return html.unescape(response.text)


def pasted(client: TestClient, text: str, **profile) -> httpx.Response:
    return client.post("/check", data={"source": "text", "ingredients": text, **profile})


def photographed(client: TestClient, photo: bytes, **profile) -> httpx.Response:
    return client.post(
        "/check",
        data={"source": "photo", **profile},
        files={"photo": ("label.png", photo, "image/png")},
    )


# --- the page ---------------------------------------------------------------------------------


def test_the_page_says_what_it_is_and_what_it_isnt(demo: TestClient) -> None:
    page = demo.get("/")
    assert page.status_code == 200
    assert "Information, not medical advice." in shown(page)
    assert "Nothing you send is stored or logged." in shown(page)
    assert "© European Union, reused under" in shown(page)
    assert "CC BY 4.0" in shown(page)


def test_every_response_says_the_page_loads_nothing_from_elsewhere(demo: TestClient) -> None:
    for response in (demo.get("/"), demo.get("/static/demo.css"), demo.get("/health")):
        assert response.headers["content-security-policy"].startswith("default-src 'none'")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"


SAMPLE_CREDIT = "Sample photo: a label from Open Beauty Facts, CC BY-SA. A sticker in one corner"


def visible_text(response: httpx.Response) -> str:
    """The page's words without its tags, so a sentence with links in it reads as one."""
    return " ".join(re.sub(r"<[^>]+>", "", shown(response)).split())


def test_the_demo_ships_its_sample_photo_and_credits_it(demo: TestClient) -> None:
    assert main.SAMPLE_PHOTO.is_file()
    page = demo.get("/")
    assert "Try a sample photo" in shown(page)
    assert SAMPLE_CREDIT in visible_text(page)
    assert demo.get("/static/sample-label.jpg").headers["content-type"] == "image/jpeg"


def test_the_sample_button_shows_only_when_there_is_a_sample(
    demo: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(main, "SAMPLE_PHOTO", tmp_path / "missing.jpg")
    assert "Try a sample photo" not in shown(demo.get("/"))
    assert "Sample photo:" not in shown(demo.get("/"))
    refused = demo.post("/check", data={"source": "sample"})
    assert refused.status_code == 404
    assert "no sample photo" in shown(refused)


# --- a pasted list -----------------------------------------------------------------------------


def test_a_pasted_list_gets_its_flags_and_sources(demo: TestClient) -> None:
    answer = pasted(demo, PAIR)
    assert answer.status_code == 200
    assert "You pasted a list, so the rule-based splitter read it." in shown(answer)
    assert "Can make skin more sensitive to the sun" in shown(answer)
    assert "Never together" in shown(answer)
    assert "Not on the same day" in shown(answer)
    assert 'href="https://www.aad.org/' in shown(answer)
    assert "Recognised 3 of 3 ingredients" in shown(answer)


def test_the_profile_changes_the_flags_and_is_filled_in_again(demo: TestClient) -> None:
    everyone = pasted(demo, PAIR)
    sensitive = pasted(demo, PAIR, sensitive="yes", skin_type="dry", concerns=["acne", "redness"])
    assert "May make sensitive skin more sensitive or peel" not in shown(everyone)
    assert "May make sensitive skin more sensitive or peel" in shown(sensitive)
    assert 'name="sensitive" value="yes" checked' in shown(sensitive)
    assert '<option value="dry" selected>' in shown(sensitive)
    assert 'value="acne" checked' in shown(sensitive)
    assert f">{PAIR}</textarea>" in shown(sensitive)


def test_what_a_visitor_sends_is_shown_as_text_never_as_html(demo: TestClient) -> None:
    answer = pasted(demo, "Aqua, <script>alert(1)</script>")
    assert answer.status_code == 200
    assert "<script>alert(1)</script>" not in answer.text  # the raw HTML, not shown()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in answer.text


def test_a_list_with_nothing_recognised_doesnt_look_like_a_clean_result(demo: TestClient) -> None:
    answer = pasted(demo, "Zinnialoe Extract, Moonpetal Oil")
    assert answer.status_code == 200
    assert "nothing could be checked" in shown(answer)
    assert "No flags for this profile" not in shown(answer)
    assert "Recognised 0 of 2 ingredients" in shown(answer)


@pytest.mark.parametrize(
    ("seconds", "words"), [(0.0001, "1 ms"), (0.0123, "12 ms"), (0.9994, "999 ms"), (2.34, "2.3 s")]
)
def test_the_time_a_check_took_reads_well(seconds: float, words: str) -> None:
    assert main._took(seconds) == words


def test_a_list_that_isnt_one_is_refused_on_the_page(demo: TestClient) -> None:
    answer = pasted(demo, "Ingredients:")
    assert answer.status_code == 422
    assert "No ingredients were found." in shown(answer)
    assert 'role="alert"' in shown(answer)


def test_a_list_over_the_typed_scan_limit_is_refused(demo: TestClient) -> None:
    answer = pasted(demo, "Aqua, " * 2000)
    assert answer.status_code == 413
    assert "longer than 10,000 characters" in shown(answer)


def test_a_skin_type_that_isnt_a_choice_is_refused(demo: TestClient) -> None:
    answer = pasted(demo, PAIR, skin_type="scaly")
    assert answer.status_code == 422
    assert "isn't one of the choices" in shown(answer)


# --- a photo ------------------------------------------------------------------------------------


@requires_tesseract
def test_a_photo_is_read_by_the_model(demo: TestClient, fake_ollama: FakeOllama) -> None:
    fake_ollama.reply = '{"ingredients": ["WATER", "GLYCERIN", "NIACINAMIDE", "RETINOL"]}'
    answer = photographed(demo, label_png(), sensitive="yes")
    assert answer.status_code == 200
    assert "DewBetter's fine-tuned model turned it into a list" in shown(answer)
    assert "May make sensitive skin more sensitive or peel" in shown(answer)  # retinol


@requires_tesseract
def test_when_the_model_is_down_the_page_says_the_splitter_read_it(
    demo: TestClient, fake_ollama: FakeOllama
) -> None:
    fake_ollama.error = httpx.ConnectError("refused")
    answer = photographed(demo, label_png())
    assert answer.status_code == 200
    assert "The model couldn't answer just now, so the rule-based splitter" in shown(answer)


@requires_tesseract
def test_the_sample_photo_is_checked_and_shown(demo: TestClient, sample: Path) -> None:
    assert "Try a sample photo" in shown(demo.get("/"))
    answer = demo.post("/check", data={"source": "sample"})
    assert answer.status_code == 200
    assert 'src="/static/sample-label.jpg"' in shown(answer)
    assert "Recognised" in shown(answer)
    # Credited under the photo it shows, and again by the button in the form below.
    assert visible_text(answer).count(SAMPLE_CREDIT) == 2


def test_pressing_check_the_photo_with_no_photo_says_so(demo: TestClient) -> None:
    answer = demo.post("/check", data={"source": "photo"})
    assert answer.status_code == 400
    assert "Choose a photo first" in shown(answer)


def test_a_file_that_isnt_a_photo_is_refused(demo: TestClient) -> None:
    answer = photographed(demo, b"%PDF-1.7 not a photo")
    assert answer.status_code == 415
    assert "isn't a JPEG, PNG or WebP photo" in shown(answer)


@requires_tesseract
def test_a_photo_with_no_text_is_refused(demo: TestClient) -> None:
    answer = photographed(demo, blank_png())
    assert answer.status_code == 422
    assert "No text was found in the photo." in shown(answer)


def test_a_photo_over_the_upload_limit_is_refused_before_its_read(
    demo: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 1024)
    answer = photographed(demo, b"x" * (200 * 1024))
    assert answer.status_code == 413


# --- the limits --------------------------------------------------------------------------------


def test_a_visitor_gets_ten_checks_a_minute(demo: TestClient) -> None:
    for _ in range(10):
        assert pasted(demo, PAIR).status_code == 200
    refused = pasted(demo, PAIR)
    assert refused.status_code == 429
    assert "Too many requests" in shown(refused)
    assert int(refused.headers["retry-after"]) >= 1
    assert 'role="alert"' in shown(refused)  # the page, not a bare error


def test_a_visitor_gets_five_photo_checks_a_minute(demo: TestClient) -> None:
    for _ in range(5):
        assert photographed(demo, b"not a photo").status_code == 415  # counted, then refused
    assert photographed(demo, b"not a photo").status_code == 429
    assert pasted(demo, PAIR).status_code == 200  # a pasted list still works


def test_a_mistake_doesnt_count_against_the_limits(demo: TestClient) -> None:
    for _ in range(20):
        assert demo.post("/check", data={"source": "photo"}).status_code == 400
    assert pasted(demo, PAIR).status_code == 200


def test_a_visitor_gets_sixty_requests_a_minute(demo: TestClient) -> None:
    for _ in range(60):
        assert demo.get("/").status_code == 200
    refused = demo.get("/health")
    assert refused.status_code == 429
    assert "content-security-policy" in refused.headers


def test_a_visitor_cant_change_who_they_are_with_a_forwarded_header(db: Session) -> None:
    # As deployed: uvicorn trusts X-Forwarded-For only from Caddy, which adds the visitor's
    # real address at the end. A visitor's own X-Forwarded-For comes before it and is ignored.
    app = main.create_app()
    app.dependency_overrides[get_db] = lambda: db
    behind_caddy = ProxyHeadersMiddleware(app, trusted_hosts="testclient")
    with TestClient(behind_caddy) as client:
        for made_up in range(60):
            forwarded = f"198.51.100.{made_up}, 203.0.113.7"
            assert client.get("/", headers={"X-Forwarded-For": forwarded}).status_code == 200
        refused = client.get("/", headers={"X-Forwarded-For": "198.51.100.250, 203.0.113.7"})
        assert refused.status_code == 429
        # Another real visitor is unaffected.
        assert client.get("/", headers={"X-Forwarded-For": "203.0.113.8"}).status_code == 200


def test_a_forwarded_header_from_anyone_but_caddy_is_ignored(db: Session) -> None:
    app = main.create_app()
    app.dependency_overrides[get_db] = lambda: db
    behind_caddy = ProxyHeadersMiddleware(app, trusted_hosts="10.89.0.2")  # Caddy, not us
    with TestClient(behind_caddy) as client:
        for made_up in range(60):
            forwarded = f"198.51.100.{made_up}"
            assert client.get("/", headers={"X-Forwarded-For": forwarded}).status_code == 200
        assert client.get("/", headers={"X-Forwarded-For": "198.51.100.99"}).status_code == 429


# --- health ------------------------------------------------------------------------------------


def test_health_runs_a_real_check(demo: TestClient) -> None:
    response = demo.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_is_down_when_the_check_gets_the_wrong_answer(
    demo: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "HEALTH_LIST", "AQUA")
    response = demo.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "down", "problem": "wrong answer"}


def test_health_is_down_when_the_database_cant_be_reached() -> None:
    nowhere = create_engine("postgresql+psycopg://nobody:none@127.0.0.1:1/none")
    app = main.create_app()
    app.dependency_overrides[get_db] = lambda: Session(bind=nowhere)
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "down", "problem": "database"}


# --- what the demo never does ------------------------------------------------------------------


def test_the_demo_has_only_its_own_routes(demo: TestClient) -> None:
    paths = {route.path for route in demo.app.routes}
    assert paths == {"/", "/check", "/health", "/static"}
    for path in ("/docs", "/openapi.json", "/redoc", "/auth/login", "/scans", "/plans"):
        assert demo.get(path).status_code == 404
        assert demo.post(path).status_code in (404, 405)


@requires_tesseract
def test_nothing_a_visitor_sends_is_logged(
    demo: TestClient, fake_ollama: FakeOllama, caplog: pytest.LogCaptureFixture
) -> None:
    fake_ollama.reply = '{"ingredients": ["WATER", "GLYCERIN", "NIACINAMIDE", "RETINOL"]}'
    with caplog.at_level(logging.DEBUG):
        pasted(demo, "Aqua, Zinnialoe Extract", sensitive="yes", skin_type="oily")
        photographed(demo, label_png(), concerns=["redness"])
        fake_ollama.error = httpx.ConnectError("refused")  # the fallback logs a warning
        photographed(demo, label_png())
    logged = "\n".join(record.getMessage() for record in caplog.records).upper()
    for sent in ("ZINNIALOE", "NIACINAMIDE", "GLYCERIN", "OILY", "REDNESS"):
        assert sent not in logged
