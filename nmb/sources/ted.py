"""TED — EU Publications Office Open Data search API (unauthenticated).

Endpoint: ``POST https://api.ted.europa.eu/v3/notices/search``

Notes from live probing (2026-11-30, HTTP 200):

* Auth: none. A JSON body carries the expert query plus the fields to return.
* Country filter uses ISO-3 buyer-country codes: ``buyer-country IN (SWE NOR DNK FIN)``.
* CPV filtering is by prefix with a wildcard: ``classification-cpv IN (24* 25*)``.
* Date filtering: ``publication-date>=20261123``.
* Sorting lives *in the query*, not the body: append
  ``SORT BY publication-date DESC``. Without it the API returns oldest first,
  which silently returns the wrong slice of a week.
* ``notice-title`` / ``description-lot`` are dicts keyed by ISO-3 language code.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from .. import db, taxonomy
from ..http import FetchError, FetchResult, fetch as default_fetch

API_URL = "https://api.ted.europa.eu/v3/notices/search"
NOTICE_URL = "https://ted.europa.eu/en/notice/-/detail/{publication_number}"

#: Buyer countries of the Nordic brief (TED uses ISO-3).
COUNTRIES = ("SWE", "NOR", "DNK", "FIN")
COUNTRY_CODES = {"SWE": "SE", "NOR": "NO", "DNK": "DK", "FIN": "FI"}
COUNTRY_LANGS = {"SWE": ("swe",), "NOR": ("nor",), "DNK": ("dan",), "FIN": ("fin",)}

#: CPV divisions that carry materials / manufacturing signal. 45* (construction
#: works) and 71* (architecture services) are deliberately excluded: they flood
#: the week with works contracts, not material or manufacturing decisions.
DEFAULT_CPV_PREFIXES = (
    "09",  # petroleum products, fuel, electricity
    "14",  # mining, basic metals
    "24",  # chemical products
    "25",  # rubber and plastic products
    "26",  # non-metallic mineral products (glass, cement, ceramics)
    "31",  # electrical machinery and apparatus
    "34",  # transport equipment
    "38",  # laboratory, optical and precision equipment
    "42",  # industrial machinery
    "43",  # machinery for mining, quarrying, construction
    "44",  # construction structures and materials
    "73",  # research and development services
    "90",  # sewage, refuse, cleaning and environmental services
)

REQUEST_FIELDS = (
    "publication-number",
    "notice-title",
    "description-lot",
    "publication-date",
    "buyer-country",
    "classification-cpv",
    "notice-type",
    "buyer-name",
)

MAX_TITLE = 300
MAX_SUMMARY = 1200


def cpv_prefixes() -> tuple[str, ...]:
    """CPV prefixes, overridable with ``NMB_CPV_PREFIXES="24,25,31"``."""
    raw = os.environ.get("NMB_CPV_PREFIXES", "").strip()
    if not raw:
        return DEFAULT_CPV_PREFIXES
    parsed = tuple(part.strip() for part in raw.split(",") if part.strip())
    return parsed or DEFAULT_CPV_PREFIXES


def build_query(
    start_date: str,
    end_date: str,
    *,
    countries=COUNTRIES,
    prefixes=None,
) -> str:
    """Expert query for one ISO week. ``start_date``/``end_date`` are ISO dates."""
    cpv = prefixes if prefixes is not None else cpv_prefixes()
    cpv_clause = " ".join(f"{prefix}*" for prefix in cpv)
    country_clause = " ".join(countries)
    return (
        f"(buyer-country IN ({country_clause})) AND "
        f"(classification-cpv IN ({cpv_clause})) AND "
        f"publication-date>={start_date.replace('-', '')} AND "
        f"publication-date<={end_date.replace('-', '')} "
        "SORT BY publication-date DESC"
    )


def _first_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        for entry in value:
            if isinstance(entry, str) and entry.strip():
                return entry
        return ""
    return ""


def pick_language(mapping, country: str = "eng") -> str:
    """Prefer English, then the buyer country's language, then anything."""
    if isinstance(mapping, str):
        return mapping
    if not isinstance(mapping, dict) or not mapping:
        return ""
    preferred = ["eng", *COUNTRY_LANGS.get(country, ()), "mul"]
    for lang in preferred:
        text = _first_text(mapping.get(lang))
        if text.strip():
            return text
    for key in sorted(mapping):
        text = _first_text(mapping[key])
        if text.strip():
            return text
    return ""


def _clean(text: str, limit: int) -> str:
    return " ".join((text or "").split())[:limit].strip()


def notice_to_item(notice: dict, *, week: str | None = None, retrieved_at: str = "") -> dict | None:
    """Normalize one TED notice dict. Returns None when it is not usable."""
    publication_number = _first_text(notice.get("publication-number")).strip()
    if not publication_number:
        return None

    countries = notice.get("buyer-country") or []
    if isinstance(countries, str):
        countries = [countries]
    country3 = next((code for code in countries if code in COUNTRY_CODES), "")

    title = _clean(pick_language(notice.get("notice-title"), country3 or "eng"), MAX_TITLE)
    summary = _clean(pick_language(notice.get("description-lot"), country3 or "eng"), MAX_SUMMARY)
    if not title:
        # Never invent a headline: fall back to the notice's own description,
        # and only then to its identifier.
        title = _clean(summary, MAX_TITLE) or f"TED notice {publication_number}"

    published_date = _first_text(notice.get("publication-date"))[:10]

    return {
        "source": "ted",
        "source_id": publication_number,
        "title": title,
        "summary_raw": summary,
        "source_url": NOTICE_URL.format(publication_number=publication_number),
        "published_date": published_date,
        "country": COUNTRY_CODES.get(country3, ""),
        "category_hint": taxonomy.classify(f"{title} {summary}", source="ted"),
        "retrieved_at": retrieved_at,
        "week": week,
    }


def _matches_cpv(notice: dict, prefixes) -> bool:
    """True when any of the notice's CPVs falls under a configured division."""
    codes = notice.get("classification-cpv") or []
    if isinstance(codes, str):
        codes = [codes]
    return any(
        isinstance(code, str) and code.startswith(tuple(prefixes)) for code in codes
    )


def parse_response(payload: dict) -> tuple[list[dict], int]:
    """Return (notices, total_notice_count) from a search response."""
    notices = payload.get("notices") or []
    total = payload.get("totalNoticeCount")
    return list(notices), int(total) if isinstance(total, int) else len(notices)


def collect(
    conn,
    *,
    week: str,
    start_date: str,
    end_date: str,
    fetch=None,
    page_size: int = 250,
    max_pages: int = 5,
    fetched_at: str | None = None,
    logger=print,
) -> dict:
    """Fetch one week of TED notices into SQLite. Idempotent by design."""
    fetch = fetch or default_fetch
    fetched_at = fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = build_query(start_date, end_date)
    body_template = {
        "query": query,
        "fields": list(REQUEST_FIELDS),
        "limit": page_size,
        "scope": "ALL",
        # ITERATION mode pages by an opaque token instead of a page number.
        # PAGE_NUMBER mode has an unstable sort inside a day, so consecutive
        # runs can return different slices of the same week - which breaks the
        # "re-running a week adds zero rows" guarantee. ITERATION returns a
        # complete, non-overlapping snapshot of the query.
        "paginationMode": "ITERATION",
    }

    stats = {
        "source": "ted",
        "status": "ok",
        "pages": 0,
        "fetched": 0,
        "inserted": 0,
        "duplicates": 0,
        "skipped": 0,
        "total_reported": 0,
        "error": "",
    }

    seen: set[str] = set()
    token: str | None = None
    page = 1
    wanted_prefixes = tuple(cpv_prefixes())
    while page <= max_pages:
        body = dict(body_template)
        if token:
            body["iterationNextToken"] = token
        payload_bytes = json.dumps(body).encode("utf-8")
        try:
            result: FetchResult = fetch(
                API_URL,
                data=payload_bytes,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                timeout=60,
                retries=2,
            )
        except FetchError as exc:
            stats["status"] = "error"
            stats["error"] = f"HTTP {exc.status}: {exc.detail[:200]}"
            logger(f"ERROR: TED page {page} failed: {stats['error']}")
            break

        try:
            payload = json.loads(result.body.decode("utf-8", "replace"))
        except json.JSONDecodeError as exc:
            stats["status"] = "error"
            stats["error"] = f"invalid JSON: {exc}"
            logger(f"ERROR: TED page {page} returned invalid JSON: {exc}")
            break

        notices, total = parse_response(payload)
        stats["pages"] += 1
        stats["total_reported"] = total or stats["total_reported"]
        fetched_before = stats["fetched"]

        for notice in notices:
            publication_number = _first_text(notice.get("publication-number"))
            if not publication_number or publication_number in seen:
                continue
            seen.add(publication_number)
            stats["fetched"] += 1
            db.insert_raw(
                conn,
                source="ted",
                source_id=publication_number,
                payload=notice,
                fetched_at=fetched_at,
                week=week,
            )
            item = notice_to_item(notice, week=week, retrieved_at=fetched_at)
            if item is None:
                stats["skipped"] += 1
                continue
            if not _matches_cpv(notice, wanted_prefixes):
                # Integrity guard: the query filters on CPV, but a notice carries
                # several codes. Keep only notices that really touch materials.
                stats["skipped"] += 1
                continue
            if not (start_date <= item["published_date"] <= end_date):
                stats["skipped"] += 1
                continue
            outcome = db.insert_item(conn, **item)
            if outcome == "inserted":
                stats["inserted"] += 1
            else:
                stats["duplicates"] += 1
                if outcome == "duplicate_content" and stats["duplicates"] <= 3:
                    logger(
                        f"NOTE: TED {publication_number} dropped as duplicate content "
                        f"(same normalized title+date already stored)"
                    )

        conn.commit()
        next_token = None
        if isinstance(payload, dict):
            next_token = payload.get("iterationNextToken") or None
        if not notices:
            break
        if stats["fetched"] == fetched_before:
            break  # the token cycled: nothing new on this page
        if next_token == token:
            break
        if not next_token:
            break
        if stats["total_reported"] and stats["fetched"] >= stats["total_reported"]:
            break
        token = next_token
        page += 1

    return stats
