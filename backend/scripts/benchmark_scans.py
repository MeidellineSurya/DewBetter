"""Benchmark the photo scan pipeline on this machine, stage by stage (DECISION_LOG.md D-038).

Run from backend/, with Postgres and Ollama running and the cleanup model exported:
    .venv/bin/python scripts/benchmark_scans.py [--repeats 3] [--photos ../ml/data/real/photos]

What it does, in one process, through the real API (FastAPI's TestClient: no network hop):
1. Creates a throwaway user with a skin profile and a few products, so matching does its full
   work: flags and never-together checks against saved products.
2. Cold start: unloads the cleanup model from Ollama, then scans one photo. This shows what the
   first scan after a restart or an idle spell costs.
3. Warm: scans every photo --repeats times, one after another, and reads p50/p95 per stage from
   the same rolling window /metrics/latency serves.
4. For comparison, scans every photo once with the model switched off (rule-based splitter).
5. Deletes the throwaway user and everything it created, and writes a JSON report to
   ../docs/benchmarks/.

Requests run one at a time: this measures latency for one user, not throughput under load.
"""

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
import uuid
from datetime import date
from pathlib import Path

import httpx2 as httpx
from fastapi.testclient import TestClient
from sqlalchemy import delete

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import User  # noqa: E402
from app.observability.timing import STAGES, latency_window  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DEFAULT_PHOTOS = REPO / "ml" / "data" / "real" / "photos"
REPORT_DIR = REPO / "docs" / "benchmarks"
PRODUCTS = {
    "Retinol serum": ["Aqua", "Retinol", "Squalane"],
    "BHA toner": ["Aqua", "Salicylic Acid", "Glycerin"],
    "Body lotion": ["Aqua", "Glycerin", "Parfum", "Linalool"],
}


def _command(*args: str) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def machine() -> dict:
    settings = get_settings()
    ollama = httpx.get(f"{settings.ollama_url}/api/version", timeout=5).json()["version"]
    return {
        "chip": _command("sysctl", "-n", "machdep.cpu.brand_string"),
        "memory_gb": round(int(_command("sysctl", "-n", "hw.memsize") or 0) / 2**30),
        "macos": _command("sw_vers", "-productVersion"),
        "python": platform.python_version(),
        "tesseract": _command(settings.tesseract_cmd, "--version").splitlines()[0],
        "ollama": ollama,
        "cleanup_model": settings.cleanup_model,
    }


def unload_model() -> None:
    """Ask Ollama to drop the model from memory, and wait until it has."""
    settings = get_settings()
    base = settings.ollama_url
    httpx.post(
        f"{base}/api/generate", json={"model": settings.cleanup_model, "keep_alive": 0}, timeout=30
    )
    for _ in range(50):
        loaded = httpx.get(f"{base}/api/ps", timeout=5).json().get("models", [])
        if not any(m["name"] == settings.cleanup_model for m in loaded):
            return
        time.sleep(0.2)
    raise SystemExit("Ollama did not unload the model")


def percentile(values: list[float], q: int) -> float:
    """Nearest-rank percentile, as /metrics/latency uses."""
    ordered = sorted(values)
    return ordered[max(0, -(-q * len(ordered) // 100) - 1)]


def scan(client: TestClient, headers: dict, photo: Path) -> tuple[float, dict]:
    started = time.perf_counter()
    response = client.post(
        "/scans", files={"image": (photo.name, photo.read_bytes(), "image/jpeg")}, headers=headers
    )
    seconds = time.perf_counter() - started
    if response.status_code not in (201, 422):  # 422: OCR found no text
        raise SystemExit(f"{photo.name}: HTTP {response.status_code} {response.text[:200]}")
    return seconds, response.json()


def run(client: TestClient, headers: dict, photos: list[Path], repeats: int) -> dict:
    latency_window.clear()
    request_seconds, methods = [], {}
    for _ in range(repeats):
        for photo in photos:
            seconds, body = scan(client, headers, photo)
            request_seconds.append(seconds)
            method = body.get("cleanup_method") or "no text found"
            methods[method] = methods.get(method, 0) + 1
    stages = {s: v for s, v in latency_window.summary().items() if v["count"]}
    return {
        "scans": len(request_seconds),
        "cleanup_methods": methods,
        "request_p50_ms": round(percentile(request_seconds, 50) * 1000, 1),
        "request_p95_ms": round(percentile(request_seconds, 95) * 1000, 1),
        "request_mean_ms": round(statistics.mean(request_seconds) * 1000, 1),
        "stages": stages,
    }


def table(title: str, result: dict) -> str:
    lines = [
        f"\n{title}: {result['scans']} scans, cleanup {result['cleanup_methods']}",
        "| stage | count | p50 ms | p95 ms |",
        "|---|---|---|---|",
    ]
    for stage in STAGES:
        if stage in result["stages"]:
            values = result["stages"][stage]
            lines.append(
                f"| {stage} | {values['count']} | {values['p50_ms']} | {values['p95_ms']} |"
            )
    lines.append(
        f"| whole request | {result['scans']} | {result['request_p50_ms']} "
        f"| {result['request_p95_ms']} |"
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--photos", type=Path, default=DEFAULT_PHOTOS)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    photos = sorted(args.photos.glob("*.jpg"))
    if not photos:
        raise SystemExit(f"No photos in {args.photos}; run ml/real_photos.py fetch")

    settings = get_settings()
    settings.ocr_cleanup = "model"
    email = f"benchmark-{uuid.uuid4().hex[:8]}@example.com"
    report = {"date": date.today().isoformat(), "machine": machine(), "photos": len(photos)}
    try:
        with TestClient(create_app()) as client:
            password = "benchmark password " + uuid.uuid4().hex
            tokens = client.post(
                "/auth/register", json={"email": email, "password": password}
            ).json()
            headers = {"Authorization": f"Bearer {tokens['access_token']}"}
            client.put("/profile", json={"is_sensitive": True, "skin_type": "dry"}, headers=headers)
            for name, ingredients in PRODUCTS.items():
                client.post(
                    "/products", json={"name": name, "ingredients": ingredients}, headers=headers
                )

            unload_model()
            report["cold"] = run(client, headers, photos[:1], repeats=1)
            print(table("Cold start (model not in memory)", report["cold"]))

            report["warm"] = run(client, headers, photos, repeats=args.repeats)
            print(table(f"Warm, {args.repeats} passes over {len(photos)} photos", report["warm"]))

            settings.ocr_cleanup = "splitter"
            report["splitter_only"] = run(client, headers, photos, repeats=1)
            print(table("For comparison: rule-based splitter, no model", report["splitter_only"]))
    finally:
        with SessionLocal() as db:
            db.execute(delete(User).where(User.email == email))
            db.commit()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"scan-latency-{report['date']}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nMachine: {report['machine']}\nReport: {path}")


if __name__ == "__main__":
    main()
