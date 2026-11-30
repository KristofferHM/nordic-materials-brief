"""Shared Test plumbing: fixture loading and fetch stubs (no live network)."""

from __future__ import annotations

import json
import os
import urllib.parse

from nmb.http import FetchError, FetchResult

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

WEEK = "2026-W48"
START = "2026-11-23"
END = "2026-11-29"


def read_fixture(name: str) -> bytes:
    with open(os.path.join(FIXTURES, name), "rb") as handle:
        return handle.read()


def load_json(name: str):
    return json.loads(read_fixture(name).decode("utf-8"))


class StubFetch:
    """A ``fetch`` replacement that answers from a handler and records calls.

    ``handler(url, kwargs)`` returns a ``FetchResult`` or raises ``FetchError``.
    """

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict] = []

    def __call__(self, url, **kwargs):
        self.calls.append({"url": url, "kwargs": kwargs})
        return self.handler(url, kwargs)


def json_result(payload, status: int = 200, url: str = "") -> FetchResult:
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    return FetchResult(status=status, body=body, headers={}, url=url)


def ted_page_fetch(pages: list[dict], total: int = 367):
    """Serve TED ITERATION pages in order, then an empty final page."""
    served = {"count": 0}

    def handler(url, kwargs):
        body = json.loads(kwargs["data"].decode("utf-8"))
        assert body.get("paginationMode") == "ITERATION"
        index = served["count"]
        served["count"] += 1
        if index < len(pages):
            return json_result(pages[index], url=url)
        return json_result({"notices": [], "totalNoticeCount": total, "timedOut": False}, url=url)

    return StubFetch(handler)


def blocked_fetch(status: int = 403, detail: str = "") -> StubFetch:
    def handler(url, kwargs):
        raise FetchError(url, status, detail)

    return StubFetch(handler)


def eurlex_fetch(rows_payload=None, titles_payload=None) -> StubFetch:
    """Serve the two Cellar queries (date scan, then English titles).

    Defaults to an empty week so a CLI test that does not care about EUR-Lex
    never wanders onto the network.
    """
    empty = {"results": {"bindings": []}}
    rows = rows_payload if rows_payload is not None else empty
    titles = titles_payload if titles_payload is not None else empty

    def handler(url, kwargs):
        query = urllib.parse.parse_qs(kwargs["data"].decode("utf-8"))["query"][0]
        payload = titles if "VALUES ?work" in query else rows
        return json_result(payload, url=url)

    return StubFetch(handler)


def eurlex_fixture_fetch() -> StubFetch:
    return eurlex_fetch(
        load_json("eurlex_rows_2026w48.json"), load_json("eurlex_titles_2026w48.json")
    )


def html_fetch(name: str = "echa_newsroom_ok.html") -> StubFetch:
    body = read_fixture(name)

    def handler(url, kwargs):
        return FetchResult(status=200, body=body, headers={}, url=url)

    return StubFetch(handler)
