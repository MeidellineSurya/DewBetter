"""A pretend Google on localhost, for trying the app's calendar screens without a Google account.

It is the same stand-in the tests use (tests/google.py), behind a small web server, with a
plain consent page. Nothing here talks to Google, and it isn't styled to look like Google.

    .venv/bin/python scripts/fake_google.py            # http://localhost:9009
    make backend-fake-google                           # the API, pointed at it
"""

import sys
from html import escape
from pathlib import Path

import httpx2 as httpx
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.google import FakeGoogle  # noqa: E402

PORT = 9009
fake = FakeGoogle()
fake.expires_in = 1  # so ending access is noticed at once, not an hour later
app = FastAPI()


@app.get("/auth")
def consent_page(request: Request) -> HTMLResponse:
    query = escape(request.url.query)
    return HTMLResponse(f"""<!doctype html><meta name="viewport" content="width=device-width">
<title>Pretend Google</title><body style="font:18px sans-serif;padding:24px">
<h1>Pretend Google</h1><p>A local test page. This is not Google.</p>
<p><a href="/allow?{query}">Allow both</a></p>
<p><a href="/allow-one?{query}">Allow one only</a></p>
<p><a href="/deny?{query}">Say no</a></p></body>""")


@app.get("/allow")
def allow(request: Request) -> RedirectResponse:
    return RedirectResponse(fake.consent(str(request.url)))


@app.get("/allow-one")
def allow_one(request: Request) -> RedirectResponse:
    only = {"https://www.googleapis.com/auth/calendar.freebusy"}
    return RedirectResponse(fake.consent(str(request.url), granted=only))


@app.get("/deny")
def deny(request: Request) -> RedirectResponse:
    return RedirectResponse(fake.deny(str(request.url)))


@app.post("/control/end-access")
def end_access() -> dict:
    """As if the person had removed DewBetter in their Google Account."""
    fake.end_access()
    return {"ok": True}


@app.get("/control/state")
def state() -> dict:
    return {
        "connected_accounts": len(fake.refresh_tokens),
        "calendars": {fake.calendar_names[c]: len(e) for c, e in fake.calendars.items()},
    }


@app.api_route("/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"])
async def google_call(path: str, request: Request) -> Response:
    reply = fake.handle(
        httpx.Request(
            request.method,
            f"http://localhost:{PORT}/{path}",
            headers={"Authorization": request.headers.get("authorization", "")},
            content=await request.body(),
        )
    )
    return Response(reply.content, reply.status_code, media_type="application/json")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT)
