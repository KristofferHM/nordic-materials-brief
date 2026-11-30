"""Doffin — Norway's national procurement database (official public API).

Endpoint (verified live: HTTP 401 without a key, i.e. reachable and gated):

    GET https://api.doffin.no/public/v2/search
    Header: Ocp-Apim-Subscription-Key: <key>

The key is free: register at https://dof-notices-prod-api.developer.azure-api.net/
(see README). It is read from the ``DOFFIN_AZURE_KEY`` environment variable.

Without a key the source is skipped cleanly — one explicit warning, no crash, no
rows. With a key, query parameter names are configurable because the public v2
summary shape is documented by third parties rather than published as a contract;
if the dated request is rejected we fall back to paging and filter by date here.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
from datetime import datetime, timezone

from .. import db, taxonomy
from ..http import FetchError, fetch as default_fetch

DEFAULT_BASE_URL = "https://api.doffin.no/public/v2"
SEARCH_PATH = "/search"
NOTICE_URL = "https://www.doffin.no/notices/{notice_id}"

ENV_KEY = "DOFFIN_AZURE_KEY"
MAX_TITLE = 300
MAX_SUMMARY = 1200

_DATE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_DATE_DOTTED = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")

_NOTICE_LISTS = ("hits", "notices", "results", "items", "content")
_ID_KEYS = ("id", "doffinId", "noticeId", "notice_id", "reference")
_TITLE_KEYS = ("heading", "title", "name", "noticeTitle")
_SUMMARY_KEYS = ("summary", "description", "ingress", "shortDescription")
_DATE_KEYS = (
    "publicationDate",
    "publishedDate",
    "published",
    "issueDate",
    "publication_date",
)
_URL_KEYS = ("url", "link", "noticeUrl", "detailUrl")
_CPV_KEYS = ("cpvCodes", "cpv", "cpvCode")


def api_key(explicit: str | None = None) -> str:
    if explicit is not None:
        return explicit.strip()
    return os.environ.get(ENV_KEY, "").strip()


def base_url() -> str:
    return os.environ.get("DOFFIN_BASE_URL", DEFAULT_BASE_URL).rstrip("/")


def _first(mapping: dict, keys) -> str:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, str) and entry.strip():
                    return entry.strip()
    return ""


def normalize_date(value: str) -> str:
    """Return an ISO date (YYYY-MM-DD) or ``""`` when no date is present."""
    if not value:
        return ""
    text = str(value)
    match = _DATE_ISO.search(text)
    if match:
        return "-".join(match.groups())
    match = _DATE_DOTTED.search(text)
    if match:
        day, month, year = match.groups()
        return f"{year}-{month}-{day}"
    return ""


def notices_in_window(notices: list[dict], start_date: str, end_date: str) -> bool:
    """True when at least one notice of the page is dated inside the week.

    Used to detect a dated query the API ignored. An empty page, or a page whose
    notices carry no parseable date, returns True: there is nothing to judge by,
    and the local date filter gets the last word.
    """
    dates = [
        normalize_date(_first(notice, _DATE_KEYS))
        for notice in notices
        if isinstance(notice, dict)
    ]
    dates = [value for value in dates if value]
    if not dates:
        return True
    return any(start_date <= value <= end_date for value in dates)


def extract_notices(payload) -> list[dict]:
    """Pull the notice list out of whichever envelope the API returned."""
    if isinstance(payload, list):
        return [entry for entry in payload if isinstance(entry, dict)]
    if not isinstance(payload, dict):
        return []
    for key in _NOTICE_LISTS:
        value = payload.get(key)
        if isinstance(value, list):
            return [entry for entry in value if isinstance(entry, dict)]
    return []


def notice_to_item(
    notice: dict, *, week: str | None = None, retrieved_at: str = ""
) -> dict | None:
    notice_id = _first(notice, _ID_KEYS)
    if not notice_id:
        return None
    title = " ".join(_first(notice, _TITLE_KEYS).split())[:MAX_TITLE]
    summary = " ".join(_first(notice, _SUMMARY_KEYS).split())[:MAX_SUMMARY]
    if not title:
        title = summary[:MAX_TITLE] or f"Doffin notice {notice_id}"
    published_date = normalize_date(_first(notice, _DATE_KEYS))
    url = _first(notice, _URL_KEYS) or NOTICE_URL.format(notice_id=notice_id)
    cpv = _first(notice, _CPV_KEYS)
    return {
        "source": "doffin",
        "source_id": notice_id,
        "title": title,
        "summary_raw": summary,
        "source_url": url,
        "published_date": published_date,
        "country": "NO",
        "category_hint": taxonomy.classify(f"{title} {summary} {cpv}", source="doffin"),
        "retrieved_at": retrieved_at,
        "week": week,
    }


def _search_url(page: int, size: int, start_date: str | None, end_date: str | None) -> str:
    params = {"page": page, "size": size}
    if start_date:
        params["publishedFrom"] = start_date
    if end_date:
        params["publishedTo"] = end_date
    return f"{base_url()}{SEARCH_PATH}?{urllib.parse.urlencode(params)}"


def collect(
    conn,
    *,
    week: str,
    start_date: str,
    end_date: str,
    fetch=None,
    key: str | None = None,
    page_size: int = 100,
    max_pages: int = 5,
    fetched_at: str | None = None,
    logger=print,
) -> dict:
    """Fetch one week of Doffin notices, or skip cleanly without a key."""
    fetch = fetch or default_fetch
    fetched_at = fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stats = {
        "source": "doffin",
        "status": "ok",
        "pages": 0,
        "fetched": 0,
        "inserted": 0,
        "duplicates": 0,
        "skipped": 0,
        "total_reported": 0,
        "error": "",
    }

    subscription_key = api_key(key)
    if not subscription_key:
        stats["status"] = "skipped_no_key"
        logger(
            "WARNING: DOFFIN_AZURE_KEY is not set - skipping the Doffin source. "
            "TED and ECHA results are unaffected. See README.md for the free key."
        )
        return stats

    headers = {
        "Ocp-Apim-Subscription-Key": subscription_key,
        "Accept": "application/json",
    }
    dated = True
    seen: set[str] = set()
    page = 1

    while page <= max_pages:
        url = _search_url(page, page_size, start_date if dated else None, end_date if dated else None)
        try:
            result = fetch(url, headers=headers, timeout=60, retries=2)
        except FetchError as exc:
            if dated and exc.status in (400, 422):
                logger(
                    "WARNING: Doffin rejected the dated query (HTTP "
                    f"{exc.status}); falling back to paging + local date filter."
                )
                dated = False
                page = 1
                seen.clear()
                continue
            stats["status"] = "error"
            stats["error"] = f"HTTP {exc.status}: {exc.detail[:200]}"
            logger(f"ERROR: Doffin page {page} failed: {stats['error']}")
            break

        try:
            payload = json.loads(result.body.decode("utf-8", "replace"))
        except json.JSONDecodeError as exc:
            stats["status"] = "error"
            stats["error"] = f"invalid JSON: {exc}"
            logger(f"ERROR: Doffin page {page} returned invalid JSON: {exc}")
            break

        notices = extract_notices(payload)

        # The dated request is only trusted if the page it returns actually falls
        # inside the week. An API that silently ignores unknown query parameters
        # would otherwise return the newest notices of the whole register, and the
        # collector would page through years of notices looking for this week.
        if dated and not notices_in_window(notices, start_date, end_date):
            logger(
                "WARNING: Doffin returned a page with no notice inside "
                f"{start_date}..{end_date} - the publishedFrom/publishedTo parameters "
                "appear to be ignored; falling back to paging + local date filter."
            )
            dated = False
            page = 1
            seen.clear()
            continue

        stats["pages"] += 1
        total = payload.get("totalCount") if isinstance(payload, dict) else None
        if isinstance(total, int):
            stats["total_reported"] = total

        for notice in notices:
            item = notice_to_item(notice, week=week, retrieved_at=fetched_at)
            if item is None or item["source_id"] in seen:
                stats["skipped"] += 1
                continue
            seen.add(item["source_id"])
            stats["fetched"] += 1
            db.insert_raw(
                conn,
                source="doffin",
                source_id=item["source_id"],
                payload=notice,
                fetched_at=fetched_at,
                week=week,
            )
            if not (start_date <= item["published_date"] <= end_date):
                stats["skipped"] += 1
                continue
            outcome = db.insert_item(conn, **item)
            if outcome == "inserted":
                stats["inserted"] += 1
            else:
                stats["duplicates"] += 1

        conn.commit()
        if len(notices) < page_size:
            break
        if isinstance(total, int) and page * page_size >= total:
            break
        page += 1

    return stats
