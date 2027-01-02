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


def count_line(page: str) -> str:
    """The count at the end of the strip, with its no-break spaces read as plain ones."""
    found = re.search(r'id="recognised"[^>]*>([^<]*)</span>', page)
    assert found, "no count in the strip"
    return found.group(1).replace("\u00a0", " ")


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


def test_on_a_server_without_the_model_the_page_says_so_up_front(
    demo: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The free 1 GB server runs no model (D-073); a visitor should know before sending a photo."""
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "splitter")
    page = shown(demo.get("/"))
    assert "This free server runs without the label-reading model" in page
    assert "On this free server, a rule-based splitter turns the raw text" in page
    assert "A small model fine-tuned for DewBetter turns the raw text" not in page


def test_with_the_model_the_page_describes_the_model(
    demo: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "model")
    page = shown(demo.get("/"))
    assert "runs without the label-reading model" not in page
    assert "A small model fine-tuned for DewBetter turns the raw text" in page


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
    assert "Check the sample label" in shown(page)
    assert SAMPLE_CREDIT in visible_text(page)
    assert demo.get("/static/sample-label.jpg").headers["content-type"] == "image/jpeg"


def test_the_page_loads_nothing_the_security_policy_would_block(demo: TestClient) -> None:
    # The policy allows no inline styles or scripts, and nothing from other sites.
    for page in (demo.get("/"), pasted(demo, PAIR), pasted(demo, "Ingredients:")):
        assert " style=" not in page.text
        assert "<style" not in page.text
        assert re.findall(r"<script[^>]*>", page.text) == ['<script src="/static/demo.js">']
        loads = r'<(?:img|link|script|video|source)[^>]+(?:src|href|poster)="([^"]+)"'
        for loaded in re.findall(loads, page.text):
            assert loaded.startswith("/static/"), loaded


def test_browsers_check_the_css_and_script_again_so_a_deploy_reaches_them(
    demo: TestClient,
) -> None:
    first = demo.get("/static/demo.js")
    assert first.headers["cache-control"] == "no-cache"
    again = demo.get("/static/demo.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304  # unchanged: no body sent
    assert again.headers["cache-control"] == "no-cache"


def test_no_id_is_used_twice_so_every_in_page_link_finds_its_place(demo: TestClient) -> None:
    for page in (demo.get("/"), pasted(demo, PAIR, sensitive="yes"), pasted(demo, "Ingredients:")):
        ids = re.findall(r'\sid="([^"]+)"', page.text)
        assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
        for target in re.findall(r'href="#([^"]+)"', page.text):
            assert target in ids, target


def test_every_link_to_another_site_says_rel_noopener_noreferrer(demo: TestClient) -> None:
    for page in (demo.get("/"), pasted(demo, PAIR)):
        links = re.findall(r'<a href="https://[^"]+"[^>]*>', page.text)
        assert links
        for link in links:
            assert 'rel="noopener noreferrer"' in link, link


def test_the_sample_tab_is_open_first_so_no_photo_is_needed(demo: TestClient) -> None:
    page = shown(demo.get("/"))
    assert '<div class="pane on" id="pane-sample"' in page
    assert 'id="tab-sample" aria-controls="pane-sample" aria-selected="true"' in page
    assert 'src="/static/sample-label-small.jpg"' in page


def test_the_pressed_buttons_tab_stays_open_after_a_problem(demo: TestClient) -> None:
    refused = pasted(demo, "Ingredients:")
    assert refused.status_code == 422
    assert '<div class="pane on" id="pane-text"' in shown(refused)
    assert '<div class="pane on" id="pane-sample"' not in shown(refused)


def test_the_skin_answers_open_their_section_and_show_in_one_line(demo: TestClient) -> None:
    assert '<details class="prof" id="profile">' in shown(demo.get("/"))  # closed, nothing set
    answer = pasted(demo, PAIR, skin_type="dry", sensitive="yes", concerns=["hyperpigmentation"])
    assert '<details class="prof" id="profile" open>' in shown(answer)
    assert '<span class="lens">Dry · Sensitive · Dark spots</span>' in shown(answer)
    assert "Read for: Dry · Sensitive · Dark spots." in shown(answer)


def test_the_sample_button_shows_only_when_there_is_a_sample(
    demo: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(main, "SAMPLE_PHOTO", tmp_path / "missing.jpg")
    assert "Check the sample label" not in shown(demo.get("/"))
    assert "Sample photo:" not in shown(demo.get("/"))
    refused = demo.post("/check", data={"source": "sample"})
    assert refused.status_code == 404
    assert "no sample photo" in shown(refused)


# --- the rest of the app -----------------------------------------------------------------------

APP_FEATURES = (
    "Plans your week",
    "Reads wishes in your own words",
    "Syncs with Google Calendar",
    "Knows your shelf",
    "Works inside Claude",
)


def test_the_page_shows_what_the_full_app_does_that_the_demo_doesnt(demo: TestClient) -> None:
    page = visible_text(demo.get("/"))
    assert "Not in this demo" in page
    for feature in APP_FEATURES:
        assert feature in page, feature


def test_the_bar_and_the_top_of_the_page_point_to_the_full_app(demo: TestClient) -> None:
    page = shown(demo.get("/"))
    assert '<section class="band app" id="app"' in page
    assert page.count('href="#app"') >= 2  # the bar, and under the headline


def test_the_full_app_is_shown_in_screenshots_served_from_here(demo: TestClient) -> None:
    page = shown(demo.get("/"))
    for name in ("app-week.png", "app-trace.png"):
        assert f'src="/static/{name}"' in page, name
        assert demo.get(f"/static/{name}").headers["content-type"] == "image/png"
    for image in re.findall(r"<img [^>]+>", page):
        for attribute in ('alt="', 'width="', 'height="'):
            assert attribute in image, image  # sized, so the page doesn't jump as they load


def test_the_app_video_plays_from_here_even_on_a_phone(demo: TestClient) -> None:
    page = shown(demo.get("/"))
    assert '<video controls preload="none" playsinline poster="/static/app-video.jpg"' in page
    assert '<source src="/static/app-video.mp4" type="video/mp4">' in page
    assert "media-src 'self'" in demo.get("/").headers["content-security-policy"]
    # iPhones fetch a video in parts and won't play one served only whole.
    part = demo.get("/static/app-video.mp4", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206
    assert part.headers["content-type"] == "video/mp4"
    assert len(part.content) == 100


def test_without_the_model_the_fine_tuned_reader_is_one_of_the_missing_parts(
    demo: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "splitter")
    assert "A fine-tuned label reader" in visible_text(demo.get("/"))
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "model")
    assert "A fine-tuned label reader" not in visible_text(demo.get("/"))


def test_an_answer_says_what_the_app_would_do_with_it_next(demo: TestClient) -> None:
    answer = visible_text(pasted(demo, PAIR))
    assert "In the app, this label would also be checked against the products you have" in answer
    assert 'href="#app"' in shown(pasted(demo, PAIR))


# --- a pasted list -----------------------------------------------------------------------------


def test_a_pasted_list_gets_its_flags_and_sources(demo: TestClient) -> None:
    answer = pasted(demo, PAIR)
    assert answer.status_code == 200
    assert "You pasted a list, so the rule-based splitter read it." in shown(answer)
    assert "Can make skin more sensitive to the sun" in shown(answer)
    assert "Never together" in shown(answer)
    assert "Not on the same day" in shown(answer)
    assert 'href="https://www.aad.org/' in shown(answer)
    assert count_line(shown(answer)) == "3 names read · 3 recognised"


def test_the_profile_changes_the_flags_and_is_filled_in_again(demo: TestClient) -> None:
    everyone = pasted(demo, PAIR)
    sensitive = pasted(demo, PAIR, sensitive="yes", skin_type="dry", concerns=["acne", "redness"])
    assert "May make sensitive skin more sensitive or peel" not in shown(everyone)
    assert "May make sensitive skin more sensitive or peel" in shown(sensitive)
    assert 'name="sensitive" value="yes" checked' in shown(sensitive)
    assert 'name="skin_type" value="dry" checked' in shown(sensitive)
    assert 'value="acne" checked' in shown(sensitive)
    assert f">{PAIR}</textarea>" in shown(sensitive)


def test_the_strip_counts_the_flags_and_links_to_the_first_of_each(demo: TestClient) -> None:
    answer = shown(pasted(demo, PAIR, sensitive="yes", skin_type="dry"))
    assert '<a class="pill caution" href="#flag-caution">' in answer
    assert "2 cautions</a>" in answer
    assert '<a class="pill know" href="#flag-know">' in answer
    assert "1 good to know</a>" in answer
    assert answer.count('id="flag-caution"') == 1  # the first caution only
    assert "1 never together</a>" in answer
    assert count_line(answer) == "3 names read · 3 recognised"


def test_a_flag_says_why_its_shown_and_links_its_sources_as_chips(demo: TestClient) -> None:
    answer = shown(pasted(demo, PAIR, sensitive="yes", skin_type="dry", concerns=["acne"]))
    assert "Shown because: dry · sensitive · acne" in answer
    assert "Shown to everyone with this on the label." in answer  # the sun flag
    assert '<span class="tag">Glycolic Acid</span>' in answer
    assert "<b>AAD</b> How to safely exfoliate at home" in answer
    assert "<b>FDA</b> Alpha Hydroxy Acids" in answer
    assert 'href="https://www.fda.gov/' in answer


def test_every_name_is_listed_in_label_order_with_the_guesses_marked(demo: TestClient) -> None:
    answer = shown(pasted(demo, "Aqua, GLYCERlN, Moonpetal Oil, Retinol"))
    rows = re.findall(r'<li class="ing( guess| none)?"', answer)
    assert rows == ["", " guess", " none", ""]
    assert answer.index(">Aqua<") < answer.index(">GLYCERlN<") < answer.index(">Moonpetal Oil<")
    assert "Read as GLYCERIN?" in answer
    assert 'data-inci="GLYCERIN" hidden>Yes, Glycerin</button>' in answer  # shown by demo.js
    assert "Not recognized" in answer
    # The standard name shows only where the label says something else, not just in other case.
    assert '>Aqua</span><span class="sr-only">recognised</span>' in answer
    alias = shown(pasted(demo, "Fragrance, AQUA"))
    assert (
        '>Fragrance</span><span class="inci"><span class="sr-only">recognised as </span>PARFUM<'
        in alias
    )
    assert alias.count('class="inci"') == 1
    # As the app counts: the guess isn't recognised until the visitor says yes to it.
    assert count_line(answer) == "4 names read · 2 recognised · 1 to confirm · 1 not found"


@pytest.mark.parametrize(
    ("url", "chip"),
    [
        ("https://www.aad.org/public/everyday-care", "AAD"),
        ("https://www.fda.gov/cosmetics/x", "FDA"),
        ("https://eur-lex.europa.eu/eli/reg/2023/1545/oj", "EU"),
        ("https://doi.org/10.1111/x", "Study"),
        ("https://pubchem.ncbi.nlm.nih.gov/compound/444795", "PubChem"),
        ("https://ec.europa.eu/growth/tools-databases/cosing/", "CosIng"),
        ("https://www.example.org/page", "example.org"),
    ],
)
def test_a_sources_chip_is_named_for_its_site_as_in_the_app(url: str, chip: str) -> None:
    assert main._chip(url) == chip


def test_a_sources_short_title_is_the_part_in_quotation_marks() -> None:
    aad = 'American Academy of Dermatology, "How to safely exfoliate at home" (updated 2026-02-06)'
    assert main._short_title(aad) == "How to safely exfoliate at home"
    assert main._short_title("Commission Regulation (EU) 2023/1545") == (
        "Commission Regulation (EU) 2023/1545"
    )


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
    assert count_line(shown(answer)) == "2 names read · 0 recognised · 2 not found"


@pytest.mark.parametrize(
    ("seconds", "words"), [(0.0001, "1 ms"), (0.0123, "12 ms"), (0.9994, "999 ms"), (2.34, "2.3 s")]
)
def test_the_time_a_check_took_reads_well(seconds: float, words: str) -> None:
    assert main._took(seconds) == words


def test_the_count_leads_with_how_many_names_were_read(demo: TestClient) -> None:
    """So "7 to confirm" on a long label isn't taken for all that was read (D-074)."""
    assert count_line(shown(pasted(demo, "Aqua"))) == "1 name read · 1 recognised"


def test_a_narrow_screen_breaks_the_count_only_between_its_parts() -> None:
    no_break = "\u00a0"
    assert main._count_line(14, 11, 2).split(" · ") == [
        f"14{no_break}names{no_break}read",
        f"11{no_break}recognised",
        f"2{no_break}to{no_break}confirm",
        f"1{no_break}not{no_break}found",
    ]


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
    assert "Read from the photo by the label-reading model" in shown(answer)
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
    assert "Check the sample label" in shown(demo.get("/"))
    answer = demo.post("/check", data={"source": "sample"})
    assert answer.status_code == 200
    assert 'src="/static/sample-label.jpg"' in shown(answer)
    assert "recognised" in shown(answer)
    # Credited under the photo it shows, and again on the sample tab above it.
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
