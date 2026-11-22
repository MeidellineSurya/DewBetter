"""A local page for checking the real-photo labels (ml/README.md step 5).

Run from ml/:  .venv/bin/python label_tool.py     then open http://127.0.0.1:8765

Shows each photo beside its OCR text and an editable ingredient list, one per line,
started from the draft. Saving writes the list into the label file and marks it checked:
the same edit you could make by hand in data/real/labels/<id>.json.

Only listens on this computer (127.0.0.1). Only the label files and photos named in them
can be read or written.
"""

import json
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from real_photos import LABELS_DIR, REAL_DIR

from app.ingredients.splitter import split_ingredient_list

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")
# The page itself: plain HTML, CSS and JavaScript, with no build step or libraries.
PAGE = Path(__file__).with_name("label_tool.html").read_text(encoding="utf-8")


class LabelUpdate(BaseModel):
    ingredients: list[str] = Field(max_length=150)
    notes: str = Field(default="", max_length=1000)


class SplitRequest(BaseModel):
    text: str = Field(max_length=10_000)


def create_app(labels_dir: Path = LABELS_DIR, real_dir: Path = REAL_DIR) -> FastAPI:
    app = FastAPI(title="DewBetter label checker", docs_url=None, redoc_url=None)

    def label_path(label_id: str) -> Path:
        path = labels_dir / f"{label_id}.json"
        if not _SAFE_ID.match(label_id) or not path.is_file():
            raise HTTPException(404, "No such label")
        return path

    def read(label_id: str) -> dict:
        return json.loads(label_path(label_id).read_text(encoding="utf-8"))

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return PAGE

    @app.get("/api/labels")
    def list_labels() -> list[dict]:
        return [
            {"id": record["id"], "checked": bool(record.get("checked"))}
            for record in (
                json.loads(p.read_text(encoding="utf-8")) for p in sorted(labels_dir.glob("*.json"))
            )
        ]

    @app.get("/api/labels/{label_id}")
    def get_label(label_id: str) -> dict:
        return read(label_id)

    @app.put("/api/labels/{label_id}")
    def save_label(label_id: str, update: LabelUpdate) -> dict:
        record = read(label_id)
        record["ingredients"] = [line.strip() for line in update.ingredients if line.strip()]
        record["notes"] = update.notes.strip()
        record["checked"] = True
        label_path(label_id).write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return record

    @app.post("/api/split")
    def split(request: SplitRequest) -> list[str]:
        """Pasted label text, cut into entries by the API's own splitter."""
        return split_ingredient_list(request.text)

    @app.get("/photo/{label_id}")
    def photo(label_id: str) -> FileResponse:
        path = (real_dir / read(label_id)["photo"]).resolve()
        if not path.is_relative_to(real_dir.resolve()) or not path.is_file():
            raise HTTPException(404, "Photo not found; run real_photos.py fetch")
        return FileResponse(path)

    return app


if __name__ == "__main__":
    import uvicorn

    print("Label checker: http://127.0.0.1:8765  (Ctrl+C to stop)")
    uvicorn.run(create_app(), host="127.0.0.1", port=8765, log_level="warning")
