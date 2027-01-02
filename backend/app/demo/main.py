"""The public demo of DewBetter's ingredient check (DECISION_LOG.md D-071).

One page: a label photo or a pasted list in, the flags and their sources out. No accounts, no
saved products, and none of the full API's routes. Run from backend/, behind Caddy:

    APP_ENV=demo uvicorn app.demo.main:app --no-access-log \\
        --proxy-headers --forwarded-allow-ips=<Caddy's address>

Routes:
    GET  /         the page
    POST /check    a photo, the sample photo or a pasted list in; the page with the answer out
    GET  /health   a real check through the database, for the uptime monitor
    GET  /static/  the page's CSS, script and sample photo

Nothing a visitor sends is stored or logged. The photo and the text stay in memory for one
request (Starlette spools an upload over 1 MB to /tmp, which in the container is a tmpfs, held
in memory), the profile is used for one answer, and uvicorn's access log is off.
"""

import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

import jinja2
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.types import Scope

from app.config import get_settings
from app.db import get_db
from app.demo import limits
from app.demo.check import (
    Answer,
    NoIngredientsFound,
    NoTextFound,
    Profile,
    check_photo,
    check_text,
)
from app.ingredients.rules import get_rules
from app.mcp_server.checks import check_ingredients
from app.models.choices import SkinConcern, SkinType
from app.ocr.image import ImageTooLargeError, InvalidImageError
from app.ocr.tesseract import OcrTimeoutError, OcrUnavailableError
from app.schemas.scan import MAX_TYPED_TEXT
from app.security.middleware import MULTIPART_OVERHEAD, BodySizeLimit
from app.security.rate_limit import address

logger = logging.getLogger(__name__)

HERE = Path(__file__).parent
SAMPLE_PHOTO = HERE / "static" / "sample-label.jpg"
# A small copy of the sample photo, for its tab, so the page doesn't load 600 KB up front.
SAMPLE_THUMBNAIL = HERE / "static" / "sample-label-small.jpg"
# The checker's tabs, named like the source each one's button sends.
TABS = ("sample", "photo", "text")

# The health check's list: three names in CosIng and one never-together pair between them, so
# the answer is known and it goes through the matcher, the rules and the database.
HEALTH_LIST = "AQUA, RETINOL, GLYCOLIC ACID"

# Every response carries these. The page loads nothing from other sites, runs only its own
# script, and posts only to itself. media-src is for the app's video, served from here.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; "
        "media-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

# Words for the page.
# The skin choices in the app's words (mobile/src/lib/labels.ts), in the app's order.
SKIN_TYPES = [(skin_type.value, skin_type.value.capitalize()) for skin_type in SkinType]
CONCERN_WORDS = {SkinConcern.HYPERPIGMENTATION: "Dark spots"}
CONCERNS = [
    (concern.value, CONCERN_WORDS.get(concern, concern.value.capitalize()))
    for concern in SkinConcern
]
# The app's words for each severity (severityLabel in mobile/src/lib/labels.ts).
SEVERITY = {"warning": "Avoid", "caution": "Caution", "info": "Good to know"}
# Each severity's colours and icon on the page: Avoid, Caution and Good to know, as in the app.
LEVEL = {"warning": "avoid", "caution": "caution", "info": "know"}
# The summary strip's words for a count of flags: one, then more than one.
COUNTED = {
    "warning": ("to avoid", "to avoid"),
    "caution": ("caution", "cautions"),
    "info": ("good to know", "good to know"),
}
# A source's chip, by the site it links to: the app's chips (mobile/src/lib/sources.ts).
SOURCE_CHIPS = {
    "aad.org": "AAD",
    "fda.gov": "FDA",
    "eur-lex.europa.eu": "EU",
    "doi.org": "Study",
    "pubchem.ncbi.nlm.nih.gov": "PubChem",
    "ec.europa.eu": "CosIng",
}
KIND = {
    "avoid_same_day": "Not on the same day",
    "avoid_same_session": "Not in the same routine (one in the morning, one at night is fine)",
    "use_with_caution": "Together with care",
}

# What went wrong with a photo, in words for the visitor, and the status code.
PHOTO_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    InvalidImageError: (415, "That file isn't a JPEG, PNG or WebP photo."),
    ImageTooLargeError: (413, "That photo has too many pixels. Try a smaller one."),
    NoTextFound: (
        422,
        "No text was found in the photo. Try a closer, sharper photo of the ingredient list, "
        "flat and in good light.",
    ),
    NoIngredientsFound: (
        422,
        "No ingredient list was found in the photo. Try a photo of just the ingredient list.",
    ),
    OcrUnavailableError: (503, "Reading photos isn't working right now. You can paste the list."),
    OcrTimeoutError: (504, "Reading the photo took too long. Try a smaller or clearer photo."),
}
NO_PASTED_INGREDIENTS = (
    "No ingredients were found. Paste the list as printed on the label, separated by commas."
)


class Problem(Exception):
    """Something the visitor can fix, shown on the page above the form."""

    def __init__(self, status_code: int, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.headers = headers


@dataclass(frozen=True)
class Filled:
    """What the visitor filled in, to fill the form in again under the answer."""

    ingredients: str = ""
    sensitive: bool = False
    skin_type: str = ""
    concerns: tuple[str, ...] = ()


class CheckBodySizeLimit(BodySizeLimit):
    """The API's body size limit (D-058), with the demo's one upload route: POST /check."""

    def limit_for(self, scope: Scope) -> int:
        settings = get_settings()
        if scope["method"] == "POST" and scope["path"] == "/check":
            return settings.max_upload_bytes + MULTIPART_OVERHEAD
        return settings.max_json_body_bytes


class RevalidatedStaticFiles(StaticFiles):
    """The page's CSS, script and photos, which a browser checks again on every visit: an
    unchanged file costs a 304 and no body. Without a Cache-Control header browsers guess how
    long to keep them, so after a deploy a visitor could get the new page with the old script."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


templates = Jinja2Templates(
    env=jinja2.Environment(
        loader=jinja2.FileSystemLoader(HERE / "templates"),
        autoescape=True,  # everything shown is escaped, including text read from a photo
    )
)


def create_app() -> FastAPI:
    # No interactive docs or schema: there is nothing here for a visitor but the page.
    app = FastAPI(title="DewBetter demo", docs_url=None, redoc_url=None, openapi_url=None)
    # Middleware added last runs first: the headers go on every response, the per-visitor
    # limit refuses before anything is read, then the body size limit, then the route.
    app.add_middleware(CheckBodySizeLimit)
    app.middleware("http")(limit_visitors)
    app.middleware("http")(security_headers)
    app.mount("/static", RevalidatedStaticFiles(directory=HERE / "static"), name="static")
    app.add_api_route("/", page, methods=["GET"])
    app.add_api_route("/check", check, methods=["POST"])
    app.add_api_route("/health", health, methods=["GET"])
    return app


async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    return response


async def limit_visitors(request: Request, call_next) -> Response:
    try:
        limits.allow_request(address(request))
    except HTTPException as refused:
        return PlainTextResponse(refused.detail, status_code=429, headers=refused.headers)
    return await call_next(request)


def page(request: Request) -> Response:
    return _page(request)


def check(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    source: Annotated[str, Form()] = "text",
    photo: Annotated[UploadFile | None, File()] = None,
    ingredients: Annotated[str, Form()] = "",
    sensitive: Annotated[bool, Form()] = False,
    skin_type: Annotated[str, Form()] = "",
    concerns: Annotated[list[str] | None, Form()] = None,
) -> Response:
    """The button pressed says what to check: "photo", "sample" or "text"."""
    filled = Filled(ingredients[:MAX_TYPED_TEXT], sensitive, skin_type, tuple(concerns or ()))
    try:
        profile = _profile(filled)
        answer = _answer(db, address(request), source, photo, ingredients, profile)
    except Problem as problem:
        return _page(
            request,
            source=source,
            filled=filled,
            error=problem.message,
            status_code=problem.status_code,
            headers=problem.headers,
        )
    return _page(request, source=source, filled=filled, answer=answer)


def health(db: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    """For the uptime monitor: a known list through the matcher, the rules and the database.
    503 when the database can't be reached or the answer isn't the known one."""
    try:
        found = check_ingredients(db, HEALTH_LIST)
    except SQLAlchemyError:
        logger.exception("Health check: the database can't be reached")
        return JSONResponse({"status": "down", "problem": "database"}, status_code=503)
    if len(found["recognised"]) != 3 or len(found["never_together"]) != 1:
        logger.error("Health check: the known list didn't get the known answer")
        return JSONResponse({"status": "down", "problem": "wrong answer"}, status_code=503)
    return JSONResponse({"status": "ok"})


# --- the check ---------------------------------------------------------------------------------


def _answer(
    db: Session,
    visitor: str,
    source: str,
    photo: UploadFile | None,
    ingredients: str,
    profile: Profile,
) -> Answer:
    """Checks the input before counting it against the limits, so a mistake costs nothing."""
    if source == "text":
        if len(ingredients) > MAX_TYPED_TEXT:
            raise Problem(413, f"That list is longer than {MAX_TYPED_TEXT:,} characters.")
        _allow(visitor, photo=False)
        try:
            return check_text(db, ingredients, profile)
        except NoIngredientsFound:
            raise Problem(422, NO_PASTED_INGREDIENTS) from None

    if source == "sample":
        if not SAMPLE_PHOTO.is_file():
            raise Problem(404, "There's no sample photo on this server.")
        data = SAMPLE_PHOTO.read_bytes()
    elif source == "photo":
        data = _read_photo(photo)
    else:
        raise Problem(400, "Choose a photo or paste a list, then press its button.")
    _allow(visitor, photo=True)
    try:
        return check_photo(db, data, profile)
    except tuple(PHOTO_PROBLEMS) as error:
        if isinstance(error, OcrUnavailableError):
            logger.error("Tesseract isn't available: %s", error)
        status_code, message = PHOTO_PROBLEMS[type(error)]
        raise Problem(status_code, message) from None


def _read_photo(photo: UploadFile | None) -> bytes:
    if photo is None:
        raise Problem(400, "Choose a photo first, or try the sample photo.")
    max_bytes = get_settings().max_upload_bytes
    # Read one byte past the limit: if it arrives, the photo is too big.
    data = photo.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise Problem(413, f"That photo is larger than {max_bytes // (1024 * 1024)} MB.")
    return data


def _allow(visitor: str, *, photo: bool) -> None:
    try:
        limits.allow_check(visitor, photo=photo)
    except HTTPException as refused:
        raise Problem(429, str(refused.detail), refused.headers) from None


def _profile(filled: Filled) -> Profile:
    try:
        skin_type = SkinType(filled.skin_type) if filled.skin_type else None
        concerns = tuple(SkinConcern(concern) for concern in filled.concerns)
    except ValueError:
        raise Problem(422, "That skin type or concern isn't one of the choices.") from None
    return Profile(sensitive=filled.sensitive, skin_type=skin_type, concerns=concerns)


# --- the page ----------------------------------------------------------------------------------


def _page(
    request: Request,
    *,
    source: str | None = None,
    filled: Filled | None = None,
    answer: Answer | None = None,
    error: str | None = None,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> Response:
    """The page. `source` is the button the visitor pressed, if any: its tab stays open."""
    filled = filled or Filled()
    sample_available = SAMPLE_PHOTO.is_file()
    context = {
        "filled": filled,
        "lens": _lens(filled),
        "tab": _tab(source, sample_available),
        "checked": source if answer else None,  # what the answer is for: a tab's name
        "result": _result(answer) if answer else None,
        "error": error,
        "sample_available": sample_available,
        "sample_thumbnail": SAMPLE_THUMBNAIL.is_file(),
        "skin_types": SKIN_TYPES,
        "concerns": CONCERNS,
        "rule_count": len(get_rules().flags) + len(get_rules().interactions),
        "max_upload_mb": get_settings().max_upload_bytes // (1024 * 1024),
        # False on the free 1 GB server, which has no room for the model: the page says so.
        "model_on": get_settings().ocr_cleanup == "model",
        "max_text": MAX_TYPED_TEXT,
    }
    return templates.TemplateResponse(
        request, "index.html", context, status_code=status_code, headers=headers
    )


def _tab(source: str | None, sample_available: bool) -> str:
    """The open tab: the one whose button was pressed, else the sample, so a visitor with no
    label to hand can try it at once."""
    if source in TABS and (source != "sample" or sample_available):
        return source
    return "sample" if sample_available else "photo"


def _lens(filled: Filled) -> str:
    """The skin answers in one line, as the app writes them: "Dry · Sensitive · Acne"."""
    skin_types, concerns = dict(SKIN_TYPES), dict(CONCERNS)
    words = [skin_types[filled.skin_type]] if filled.skin_type in skin_types else []
    if filled.sensitive:
        words.append("Sensitive")
    words += [concerns[concern] for concern in filled.concerns if concern in concerns]
    return " · ".join(words)


def _result(answer: Answer) -> dict[str, Any]:
    """The answer, with words in place of the check's keys."""
    found = answer.check
    counts = {severity: 0 for severity in SEVERITY}
    for flag in found["flags"]:
        counts[flag["severity"]] += 1
    # Counted from the names as listed, so the strip agrees with the rows under it.
    guesses = sum(name.guess for name in answer.label)
    matched = sum(name.inci_name is not None for name in answer.label)
    return {
        "read_by": answer.read_by,
        "why_splitter": answer.why_splitter,
        "took": _took(answer.seconds),
        "strip": [
            {
                "severity": severity,
                "level": LEVEL[severity],
                "words": f"{count} {COUNTED[severity][count != 1]}",
            }
            for severity, count in counts.items()
            if count
        ],
        "flags": [
            {
                **flag,
                "severity_words": SEVERITY[flag["severity"]],
                "level": LEVEL[flag["severity"]],
                # The first flag of each level, for its count in the strip to link to.
                "anchor": _first_of_level(found["flags"], index),
                "because": _because(flag["shown_because"]),
                "sources": [_source(s["title"], s["url"]) for s in flag["sources"]],
            }
            for index, flag in enumerate(found["flags"])
        ],
        "never_together": [
            {**pair, "kind_words": KIND[pair["kind"]], "source": _cited(pair["source"])}
            for pair in found["never_together"]
        ],
        "recognised": found["recognised"],
        "unrecognised": found["unrecognised"],
        "label": [asdict(name) for name in answer.label],
        # As the app counts them: a guess is recognised once the visitor says yes to it.
        "sure": matched - guesses,
        "guesses": guesses,
        "count_line": _count_line(len(answer.label), matched - guesses, guesses),
    }


# A space a line never breaks at, so on a phone the count wraps between its parts only.
NO_BREAK = "\u00a0"


def _count_line(total: int, sure: int, guesses: int) -> str:
    """The count at the end of the strip: "14 names read · 11 recognised · 2 to confirm · 1 not
    found". It leads with how many names were read, so "7 to confirm" isn't taken for all of
    them (D-074). demo.js writes the same words after a Yes."""
    parts = [f"{total} {'name' if total == 1 else 'names'} read", f"{sure} recognised"]
    if guesses:
        parts.append(f"{guesses} to confirm")
    not_found = total - sure - guesses
    if not_found:
        parts.append(f"{not_found} not found")
    return " · ".join(part.replace(" ", NO_BREAK) for part in parts)


def _first_of_level(flags: list[dict[str, Any]], index: int) -> str | None:
    """'flag-caution' for the first caution, None for the ones after it."""
    severity = flags[index]["severity"]
    if any(flag["severity"] == severity for flag in flags[:index]):
        return None
    return f"flag-{LEVEL[severity]}"


def _because(shown: dict[str, Any]) -> str:
    """Why a flag is shown, as the app says it: "Shown because: dry · sensitive · acne"."""
    if shown["avoid_list"]:
        return "Shown because: your avoid list"  # not in the demo, which has no avoid list
    if shown["everyone"]:
        return "Shown to everyone with this on the label."
    skin_types = dict(SKIN_TYPES)
    words = [skin_types[shown["skin_type"]].lower()] if shown["skin_type"] else []
    if shown["sensitive"]:
        words.append("sensitive")
    words += [words_for.lower() for value, words_for in CONCERNS if value in shown["concerns"]]
    return "Shown because: " + " · ".join(words)


def _source(title: str, url: str) -> dict[str, str]:
    """A source as the page shows it: a short chip, the short title, and the full title."""
    return {"title": title, "short": _short_title(title), "chip": _chip(url), "url": url}


def _chip(url: str) -> str:
    """'AAD', 'FDA', 'EU'...: the source's chip, by its site. Other sites show their name."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    for site, chip in SOURCE_CHIPS.items():
        if host == site or host.endswith("." + site):
            return chip
    return host


def _short_title(title: str) -> str:
    """The part of a source's title in quotation marks: 'How to safely exfoliate at home'."""
    quoted = re.search(r"[\"“]([^\"”]+)[\"”]", title)
    return quoted.group(1).removesuffix(".") if quoted else title


def _took(seconds: float) -> str:
    """'12 ms' for a pasted list, '2.3 s' for a photo."""
    if seconds < 1:
        return f"{max(1, round(seconds * 1000))} ms"
    return f"{seconds:.1f} s"


def _cited(source: str) -> dict[str, str | None]:
    """A rule's source, as rules.toml writes it, with its link apart: 'Title. https://...'"""
    text, _, last = source.rpartition(" ")
    if text and last.startswith("https://"):
        return {**_source(text.removesuffix("."), last), "text": text.removesuffix(".")}
    return {"text": source, "url": None}


app = create_app()
