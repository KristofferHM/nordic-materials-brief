"""Refresh the recorded test fixtures (network access, run manually).

TED fixtures are genuine recorded responses from ITERATION paging. The EUR-Lex
fixture is a genuine Cellar SPARQL response for one ISO week. The ECHA block body
is recorded too; if ECHA ever unblocks, the recorded body is left alone.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nmb.http import FetchError, fetch  # noqa: E402
from nmb.sources import eurlex, ted  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
WEEK_START, WEEK_END = "2026-11-23", "2026-11-29"
PAGE_SIZE = 5


def ted_search(token: str | None) -> dict:
    body = {
        "query": ted.build_query(WEEK_START, WEEK_END),
        "fields": list(ted.REQUEST_FIELDS),
        "limit": PAGE_SIZE,
        "scope": "ALL",
        "paginationMode": "ITERATION",
    }
    if token:
        body["iterationNextToken"] = token
    result = fetch(
        ted.API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        timeout=60,
        retries=2,
    )
    return json.loads(result.body.decode("utf-8"))


def eurlex_week() -> tuple[dict, dict]:
    """Record both Cellar queries for one week: the date scan and the title join."""
    def post(query: str) -> dict:
        body = urllib.parse.urlencode(
            {"query": query, "format": "application/sparql-results+json"}
        ).encode("utf-8")
        result = fetch(
            eurlex.API_URL,
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/sparql-results+json",
            },
            timeout=300,
        )
        return json.loads(result.body.decode("utf-8"))

    rows_payload = post(eurlex.build_date_query(WEEK_START, WEEK_END))
    works = [row["work"] for row in eurlex.parse_rows(rows_payload)]
    titles_payload = post(eurlex.build_title_query(works)) if works else {"results": {"bindings": []}}
    return rows_payload, titles_payload


def main() -> int:
    os.makedirs(FIXTURES, exist_ok=True)

    first = ted_search(None)
    with open(os.path.join(FIXTURES, "ted_response_2026w48.json"), "w", encoding="utf-8") as handle:
        json.dump(first, handle, ensure_ascii=False, indent=2, sort_keys=True)
    print(f"page 1: {len(first['notices'])} notices, total {first.get('totalNoticeCount')}")

    second = ted_search(first.get("iterationNextToken"))
    with open(os.path.join(FIXTURES, "ted_response_2026w48_page2.json"), "w", encoding="utf-8") as handle:
        json.dump(second, handle, ensure_ascii=False, indent=2, sort_keys=True)
    print(f"page 2: {len(second['notices'])} notices")

    overlap = {n["publication-number"] for n in first["notices"]} & {
        n["publication-number"] for n in second["notices"]
    }
    print(f"overlap between pages: {sorted(overlap) or 'none'}")

    rows_payload, titles_payload = eurlex_week()
    for name, payload in (
        ("eurlex_rows_2026w48.json", rows_payload),
        ("eurlex_titles_2026w48.json", titles_payload),
    ):
        with open(os.path.join(FIXTURES, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
    rows = eurlex.parse_rows(rows_payload)
    titles = eurlex.parse_titles(titles_payload)
    acts = eurlex.merge_acts(rows, titles)
    matches = [act["celex"] for act in acts if eurlex.is_materials_act(act["title"])]
    print(
        f"EUR-Lex: {len(rows)} acts in the week, {len(titles)} English titles, "
        f"{len(matches)} carry a materials signal: {', '.join(matches)}"
    )


    try:
        fetch("https://echa.europa.eu/newsroom",
              headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        print("ECHA: reachable - block fixture not refreshed")
    except FetchError as exc:
        with open(os.path.join(FIXTURES, "echa_403_body.txt"), "w", encoding="utf-8") as handle:
            handle.write(exc.detail)
        print(f"ECHA: HTTP {exc.status} recorded in echa_403_body.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
