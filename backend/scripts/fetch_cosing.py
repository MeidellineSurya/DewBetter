"""Download a snapshot of the EU CosIng cosmetic ingredient database (DECISION_LOG.md D-025).

Run from backend/:  .venv/bin/python scripts/fetch_cosing.py
Needs the dev dependencies (requirements-dev.txt) for its HTTP client, httpx2. It is a
maintenance script, run by hand to refresh the snapshot; the API itself never calls CosIng.

Writes two gzip files to data/cosing/, named with today's date:
  ingredients_<date>.csv.gz   every Active entry in the CosIng Inventory of Ingredients
  annex_iii_<date>.csv.gz     the official Annex III export (restricted substances,
                              including the fragrance allergens that labels must name)

Source: European Commission, CosIng, https://ec.europa.eu/growth/tools-databases/cosing/
Licence: CC BY 4.0 (European Commission legal notice). See data/cosing/README.md.

How the inventory is fetched: the CosIng website itself reads from the Commission's public
search API, with the API key published in its own config file
(cosing/assets/env-json-config.json). The website has no bulk export for the inventory, so
this script sends the same requests the website does. Two details:
- The API returns at most 10,000 results for one query, so results are sorted by substance
  ID and each request asks for IDs after the last one received ("keyset pagination").
- One request per second, so the ~150 requests take a few minutes.
- Each page is appended to a partial file as it arrives. If the network drops and the script
  gives up, running it again resumes after the last saved substance ID.
"""

import csv
import gzip
import io
import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx2 as httpx

SEARCH_URL = "https://webgate.ec.europa.eu/es/search-api/rest/search"
# Public key from https://ec.europa.eu/growth/tools-databases/cosing/assets/env-json-config.json
SEARCH_API_KEY = "285a77fd-1257-4271-8507-f0c6b2961203"
ANNEX_III_CSV_URL = "https://api.tech.ec.europa.eu/cosing20/1.0/api/annexes/III/export-csv"

PAGE_SIZE = 200  # the API's maximum
SECONDS_BETWEEN_REQUESTS = 1.0
MAX_ATTEMPTS = 8  # per request; waits 2, 4, ... capped at 60 s, about 4 minutes in all
USER_AGENT = "DewBetter-ingredient-import/0.1 (portfolio project; one-off snapshot)"
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "data" / "cosing"

# CosIng metadata field -> column in our snapshot. Every value arrives as a list.
FIELDS = {
    "substanceId": "cosing_id",
    "inciName": "inci_name",
    "inciUsaName": "inci_usa_name",
    "nameOfCommonIngredientsGlossary": "common_glossary_name",
    "innName": "inn_name",
    "phEurName": "ph_eur_name",
    "functionName": "functions",
    "casNo": "cas_no",
    "ecNo": "ec_no",
    "chemicalDescription": "description",
}


def _post_search(client: httpx.Client, after_id: int) -> dict:
    query = {
        "bool": {
            "must": [
                {"term": {"itemType": "ingredient"}},
                {"term": {"status": "Active"}},
                {"range": {"substanceId": {"gt": after_id}}},
            ]
        }
    }
    sort = [{"field": "substanceId", "order": "ASC"}]
    files = {
        "query": ("query.json", json.dumps(query), "application/json"),
        "sort": ("sort.json", json.dumps(sort), "application/json"),
    }
    params = {"apiKey": SEARCH_API_KEY, "text": "*", "pageSize": PAGE_SIZE, "pageNumber": 1}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.post(SEARCH_URL, params=params, files=files)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            wait = min(2**attempt, 60)
            print(f"  request failed ({error}); retrying in {wait} s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(
        f"Giving up after {MAX_ATTEMPTS} failures at substanceId > {after_id}. "
        "Run the script again to resume."
    )


def _row(metadata: dict) -> dict:
    row = {}
    for source, column in FIELDS.items():
        values = [v.strip() for v in metadata.get(source, []) if v and v.strip() not in ("", "-")]
        row[column] = "|".join(values)  # multi-valued fields, e.g. functions, joined by "|"
    return row


def _load_partial(partial_path: Path) -> list[dict]:
    """Rows saved by an earlier run that stopped part-way, one JSON object per line."""
    if not partial_path.exists():
        return []
    rows = [json.loads(line) for line in partial_path.read_text("utf-8").splitlines() if line]
    print(f"Resuming: {len(rows)} rows already saved in {partial_path.name}")
    return rows


def fetch_inventory(client: httpx.Client, partial_path: Path) -> list[dict]:
    rows = _load_partial(partial_path)
    after_id = int(rows[-1]["cosing_id"]) if rows else 0
    expected_total = None
    with partial_path.open("a", encoding="utf-8") as partial:
        while True:
            page = _post_search(client, after_id)
            if page.get("warnings"):
                raise RuntimeError(f"API warning: {page['warnings']}")
            if expected_total is None:
                # Reported for "after this ID", so add the rows already saved.
                expected_total = len(rows) + page["totalResults"]
                print(f"Active inventory entries reported by CosIng: {expected_total}")
            results = page.get("results", [])
            if not results:
                break
            for result in results:
                row = _row(result["metadata"])
                rows.append(row)
                partial.write(json.dumps(row) + "\n")
            partial.flush()
            after_id = int(rows[-1]["cosing_id"])
            print(f"  {len(rows):>6} / {expected_total}  (last substanceId {after_id})")
            time.sleep(SECONDS_BETWEEN_REQUESTS)

    if len(rows) != expected_total:
        raise RuntimeError(f"Fetched {len(rows)} rows but CosIng reported {expected_total}")
    return rows


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    partial_path = OUTPUT_DIR / f"ingredients_{today}.partial.jsonl"
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60) as client:
        rows = fetch_inventory(client, partial_path)

        inventory_path = OUTPUT_DIR / f"ingredients_{today}.csv.gz"
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(FIELDS.values()))
        writer.writeheader()
        writer.writerows(rows)
        inventory_path.write_bytes(gzip.compress(buffer.getvalue().encode("utf-8"), mtime=0))
        partial_path.unlink()
        print(f"Wrote {len(rows)} ingredients to {inventory_path}")

        time.sleep(SECONDS_BETWEEN_REQUESTS)
        annex = client.get(ANNEX_III_CSV_URL)
        annex.raise_for_status()
        annex_path = OUTPUT_DIR / f"annex_iii_{today}.csv.gz"
        annex_path.write_bytes(gzip.compress(annex.content, mtime=0))
        print(f"Wrote Annex III export ({len(annex.content):,} bytes) to {annex_path}")


if __name__ == "__main__":
    main()
