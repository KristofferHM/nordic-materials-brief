"""ECHA — European Chemicals Agency public newsroom and REACH pages.

``echa.europa.eu`` answers plain curl with HTTP 403 (verified 2026-11-30, with
and without a browser user agent), so this adapter:

1. attempts ``urllib.request`` with a realistic browser header set and a bounded
   retry/backoff;
2. on success, stores the page itself as a ``regulation`` item (title, meta
   description, publication date when the page exposes one);
3. on block, routes the URL into ``manual_review`` with the canonical source URL
   and the HTTP status — nothing is dropped, nothing is invented.

A human opening the URLs listed in ``manual_review`` is the only honest path
when an origin refuses automated access.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from html.parser import HTMLParser

from .. import db, taxonomy
from ..http import BROWSER_HEADERS, FetchError, fetch as default_fetch

#: Canonical watch pages. Add to this list to widen regulatory coverage.
TARGETS = (
    "https://echa.europa.eu/newsroom",
    "https://echa.europa.eu/regulations/reach/authorisation/the-candidate-list",
    "https://echa.europa.eu/regulations/reach/restrictions",
)

MAX_TITLE = 300
MAX_SUMMARY = 1200
_DATE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


class _MetaParser(HTMLParser):
    """Extract <title>, description meta and a publication date from HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self.published = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = {key.lower(): (value or "") for key, value in attrs}
        if tag.lower() == "title":
            self._in_title = True
        elif tag.lower() == "meta":
            name = (attrs.get("name") or attrs.get("property") or "").lower()
            content = attrs.get("content", "")
            if name in ("description", "og:description") and not self.description:
                self.description = content
            if name in ("article:published_time", "og:published_time", "date") and not self.published:
                self.published = content

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def parse_page(html: str) -> dict:
    parser = _MetaParser()
    try:
        parser.feed(html or "")
        # close() flushes character data still buffered: without it, text inside an
        # unclosed <title> is silently dropped on newer CPython releases.
        parser.close()
    except Exception:  # pragma: no cover - html.parser is lenient
        pass
    title = " ".join(parser.title.split())[:MAX_TITLE]
    description = " ".join(parser.description.split())[:MAX_SUMMARY]
    match = _DATE_ISO.search(parser.published or "")
    published = "-".join(match.groups()) if match else ""
    return {"title": title, "summary": description, "published_date": published}


def collect(
    conn,
    *,
    week: str,
    start_date: str | None = None,
    end_date: str | None = None,
    fetch=None,
    targets=TARGETS,
    retries: int = 2,
    fetched_at: str | None = None,
    logger=print,
) -> dict:
    """Probe ECHA pages; store what loads, queue what is blocked."""
    fetch = fetch or default_fetch
    fetched_at = fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stats = {
        "source": "echa",
        "status": "ok",
        "fetched": 0,
        "inserted": 0,
        "duplicates": 0,
        "skipped": 0,
        "blocked": 0,
        "manual_review_new": 0,
        "error": "",
    }

    for url in targets:
        try:
            result = fetch(
                url,
                headers=BROWSER_HEADERS,
                timeout=45,
                retries=retries,
                backoff=1.5,
            )
        except FetchError as exc:
            stats["blocked"] += 1
            reason = f"http_{exc.status}" if exc.status else "network_error"
            is_new = db.add_manual_review(
                conn,
                source="echa",
                source_url=url,
                reason=reason,
                detail=exc.detail,
                week=week,
                created_at=fetched_at,
            )
            stats["manual_review_new"] += 1 if is_new else 0
            logger(
                f"WARNING: ECHA blocked {url} (HTTP {exc.status or 'n/a'}) - "
                f"queued in manual_review as '{reason}'"
            )
            continue

        page = parse_page(result.text())
        stats["fetched"] += 1
        if not page["title"]:
            stats["skipped"] += 1
            continue
        source_id = url
        db.insert_raw(
            conn,
            source="echa",
            source_id=source_id,
            payload={"url": url, "status": result.status, "page": page},
            fetched_at=fetched_at,
            week=week,
        )
        outcome = db.insert_item(
            conn,
            source="echa",
            source_id=source_id,
            title=page["title"],
            summary_raw=page["summary"],
            source_url=url,
            published_date=page["published_date"],
            country="EU",
            category_hint=taxonomy.DEFAULT_REGULATION,
            retrieved_at=fetched_at,
            week=week,
        )
        if outcome == "inserted":
            stats["inserted"] += 1
        else:
            stats["duplicates"] += 1

    conn.commit()
    if stats["blocked"] and not stats["fetched"]:
        stats["status"] = "blocked"
        stats["error"] = (
            f"{stats['blocked']} of {len(targets)} ECHA pages blocked; "
            "queued in manual_review"
        )
    return stats
