"""ECHA adapter: browser headers attempted, blocks routed to manual_review."""

import os
import tempfile
import unittest

from nmb import db
from nmb.http import BROWSER_HEADERS, FetchError, FetchResult
from nmb.sources import echa
from tests import support
from tests.support import WEEK


def fresh_conn(directory: str):
    conn = db.connect(os.path.join(directory, "nmb.sqlite"))
    db.init_db(conn)
    return conn


BLOCK_BODY = support.read_fixture("echa_403_body.txt").decode("utf-8", "replace")[:400]


class BlockedTests(unittest.TestCase):
    def test_blocked_targets_are_queued_with_canonical_urls(self):
        messages: list[str] = []
        fetcher = support.blocked_fetch(403, BLOCK_BODY)
        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            stats = echa.collect(
                conn, week=WEEK, fetch=fetcher, logger=messages.append,
                fetched_at="2026-11-30T00:00:00Z",
            )
            self.assertEqual(stats["status"], "blocked")
            self.assertEqual(stats["blocked"], len(echa.TARGETS))
            self.assertEqual(stats["inserted"], 0)
            self.assertEqual(db.count_rows(conn, "items"), 0)
            rows = conn.execute(
                "SELECT source_url, reason, detail FROM manual_review ORDER BY source_url"
            ).fetchall()
            self.assertEqual(len(rows), len(echa.TARGETS))
            self.assertEqual(
                sorted(row["source_url"] for row in rows), sorted(echa.TARGETS)
            )
            self.assertTrue(all(row["reason"] == "http_403" for row in rows))
            self.assertTrue(all("Azure" in row["detail"] for row in rows))
            self.assertTrue(any("manual_review" in message for message in messages))
            conn.close()

    def test_manual_review_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            echa.collect(
                conn, week=WEEK, fetch=support.blocked_fetch(403, BLOCK_BODY),
                logger=lambda message: None, fetched_at="2026-11-30T00:00:00Z",
            )
            stats = echa.collect(
                conn, week=WEEK, fetch=support.blocked_fetch(403, BLOCK_BODY),
                logger=lambda message: None, fetched_at="2026-11-30T01:00:00Z",
            )
            self.assertEqual(stats["manual_review_new"], 0)
            self.assertEqual(db.count_rows(conn, "manual_review"), len(echa.TARGETS))
            conn.close()

    def test_browser_headers_are_sent(self):
        fetcher = support.blocked_fetch(403, BLOCK_BODY)
        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            echa.collect(
                conn, week=WEEK, fetch=fetcher, logger=lambda message: None,
                fetched_at="2026-11-30T00:00:00Z",
            )
            conn.close()
        sent = fetcher.calls[0]["kwargs"]["headers"]
        self.assertEqual(sent["User-Agent"], BROWSER_HEADERS["User-Agent"])
        self.assertIn("Accept", sent)
        self.assertIn("Accept-Language", sent)
        self.assertEqual(fetcher.calls[0]["kwargs"]["retries"], 2)


class SuccessTests(unittest.TestCase):
    def test_page_that_loads_is_stored_as_a_regulation_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            stats = echa.collect(
                conn, week=WEEK, fetch=support.html_fetch(),
                targets=("https://echa.europa.eu/newsroom",),
                logger=lambda message: None,
                fetched_at="2026-11-30T00:00:00Z",
            )
            self.assertEqual(stats["inserted"], 1)
            row = conn.execute("SELECT * FROM items").fetchone()
            self.assertEqual(row["source"], "echa")
            self.assertEqual(row["category_hint"], "regulation")
            self.assertEqual(row["title"], "ECHA - Newsroom")
            self.assertEqual(
                row["summary_raw"],
                "Press releases, news and public consultations from the European "
                "Chemicals Agency.",
            )
            self.assertEqual(row["published_date"], "2026-11-25")
            self.assertEqual(row["source_url"], "https://echa.europa.eu/newsroom")
            conn.close()

    def test_partial_block_stores_the_page_and_queues_the_rest(self):
        good = support.html_fetch()

        def handler(url, kwargs):
            if url.endswith("newsroom"):
                return good.handler(url, kwargs)
            raise FetchError(url, 403, BLOCK_BODY)

        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            stats = echa.collect(
                conn, week=WEEK, fetch=support.StubFetch(handler),
                logger=lambda message: None, fetched_at="2026-11-30T00:00:00Z",
            )
            self.assertEqual(stats["status"], "ok")
            self.assertEqual(stats["inserted"], 1)
            self.assertEqual(stats["blocked"], len(echa.TARGETS) - 1)
            self.assertEqual(db.count_rows(conn, "manual_review"), len(echa.TARGETS) - 1)
            conn.close()

    def test_transport_failure_is_recorded_as_network_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            echa.collect(
                conn, week=WEEK,
                fetch=support.StubFetch(lambda url, kwargs: (_ for _ in ()).throw(
                    FetchError(url, 0, "connection reset")
                )),
                targets=("https://echa.europa.eu/newsroom",),
                logger=lambda message: None, fetched_at="2026-11-30T00:00:00Z",
            )
            row = conn.execute("SELECT reason FROM manual_review").fetchone()
            self.assertEqual(row["reason"], "network_error")
            conn.close()


class ParserTests(unittest.TestCase):
    def test_meta_extraction(self):
        page = echa.parse_page(support.read_fixture("echa_newsroom_ok.html").decode("utf-8"))
        self.assertEqual(page["title"], "ECHA - Newsroom")
        self.assertEqual(page["published_date"], "2026-11-25")

    def test_html_without_meta_degrades_to_empty_fields(self):
        page = echa.parse_page("<html><body><p>nothing</p></body></html>")
        self.assertEqual(page, {"title": "", "summary": "", "published_date": ""})

    def test_broken_html_does_not_raise(self):
        page = echa.parse_page("<html><title>Unclosed")
        self.assertIn("Unclosed", page["title"])


if __name__ == "__main__":
    unittest.main()
