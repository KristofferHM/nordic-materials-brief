"""Doffin adapter: clean skip without a key, parsing with one, error handling."""

import os
import tempfile
import unittest
from unittest import mock

from nmb import db
from nmb.sources import doffin
from tests import support
from tests.support import END, START, WEEK


def fresh_conn(directory: str):
    conn = db.connect(os.path.join(directory, "nmb.sqlite"))
    db.init_db(conn)
    return conn


class SkipWithoutKeyTests(unittest.TestCase):
    def test_missing_key_skips_cleanly_and_warns(self):
        messages: list[str] = []
        fetcher = support.blocked_fetch(401, "no key")
        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DOFFIN_AZURE_KEY", None)
                stats = doffin.collect(
                    conn, week=WEEK, start_date=START, end_date=END,
                    fetch=fetcher, logger=messages.append,
                )
            self.assertEqual(stats["status"], "skipped_no_key")
            self.assertEqual(stats["fetched"], 0)
            self.assertEqual(db.count_rows(conn, "items"), 0)
            self.assertEqual(fetcher.calls, [])
            self.assertTrue(any("DOFFIN_AZURE_KEY" in message for message in messages))
            self.assertTrue(any("skipping the Doffin source" in message for message in messages))
            conn.close()

    def test_key_from_environment_is_used(self):
        fetcher = support.StubFetch(
            lambda url, kwargs: support.json_result(support.load_json("doffin_response_2026w48.json"), url=url)
        )
        with tempfile.TemporaryDirectory() as tmp:
            conn = fresh_conn(tmp)
            with mock.patch.dict(os.environ, {"DOFFIN_AZURE_KEY": "env-key"}):
                doffin.collect(
                    conn, week=WEEK, start_date=START, end_date=END,
                    fetch=fetcher, logger=lambda message: None,
                )
            self.assertEqual(
                fetcher.calls[0]["kwargs"]["headers"]["Ocp-Apim-Subscription-Key"],
                "env-key",
            )
            conn.close()


class CollectWithKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = fresh_conn(self.tmp.name)
        self.payload = support.load_json("doffin_response_2026w48.json")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_fixture_notices_are_normalized(self):
        fetcher = support.StubFetch(lambda url, kwargs: support.json_result(self.payload, url=url))
        stats = doffin.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, key="test-key", logger=lambda message: None,
            fetched_at="2026-11-30T00:00:00Z",
        )
        self.assertEqual(stats["status"], "ok")
        self.assertEqual(stats["inserted"], 3)
        rows = db.week_items(self.conn, START, END)
        self.assertEqual(len(rows), 3)
        self.assertEqual({row["source"] for row in rows}, {"doffin"})
        self.assertEqual({row["country"] for row in rows}, {"NO"})
        self.assertTrue(all(row["source_url"].startswith("https://") for row in rows))
        self.assertTrue(all(row["published_date"].count("-") == 2 for row in rows))
        self.assertTrue(all(doffin_max_bucket(row) for row in rows))
        # An item without an explicit url must still get the canonical Doffin page.
        urls = {row["source_id"]: row["source_url"] for row in rows}
        self.assertEqual(
            urls["2026-104902"], "https://www.doffin.no/notices/2026-104902"
        )

    def test_rerun_is_idempotent(self):
        fetcher = support.StubFetch(lambda url, kwargs: support.json_result(self.payload, url=url))
        doffin.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, key="test-key", logger=lambda message: None,
            fetched_at="2026-11-30T00:00:00Z",
        )
        stats = doffin.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.StubFetch(lambda url, kwargs: support.json_result(self.payload, url=url)),
            key="test-key", logger=lambda message: None,
            fetched_at="2026-11-30T01:00:00Z",
        )
        self.assertEqual(stats["inserted"], 0)
        self.assertEqual(db.count_rows(self.conn, "items"), 3)

    def test_401_after_key_is_an_error_not_a_crash(self):
        stats = doffin.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.blocked_fetch(401, "Access denied"),
            key="bad-key", logger=lambda message: None,
            fetched_at="2026-11-30T00:00:00Z",
        )
        self.assertEqual(stats["status"], "error")
        self.assertIn("401", stats["error"])


class DatedParameterTests(unittest.TestCase):
    """A dated query the API ignores must not page the whole register silently."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = fresh_conn(self.tmp.name)
        self.payload = support.load_json("doffin_response_2026w48.json")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_dated_request_is_used_when_it_returns_the_week(self):
        fetcher = support.StubFetch(
            lambda url, kwargs: support.json_result(self.payload, url=url)
        )
        doffin.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, key="test-key", logger=lambda message: None,
            fetched_at="2026-11-30T00:00:00Z",
        )
        self.assertIn("publishedFrom=2026-11-23", fetcher.calls[0]["url"])
        self.assertIn("publishedTo=2026-11-29", fetcher.calls[0]["url"])

    def test_ignored_date_parameters_fall_back_to_local_filtering(self):
        stale = {
            "totalCount": 1,
            "hits": [
                {
                    "id": "2025-900001",
                    "heading": "Eldre kunngjøring om stål",
                    "publicationDate": "2025-03-04T09:00:00Z",
                    "cpvCodes": ["14622000"],
                }
            ],
        }
        messages: list[str] = []

        def handler(url, kwargs):
            payload = stale if "publishedFrom" in url else self.payload
            return support.json_result(payload, url=url)

        fetcher = support.StubFetch(handler)
        stats = doffin.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, key="test-key", logger=messages.append,
            fetched_at="2026-11-30T00:00:00Z",
        )
        self.assertIn("publishedFrom", fetcher.calls[0]["url"])
        self.assertNotIn("publishedFrom", fetcher.calls[1]["url"])
        self.assertEqual(stats["inserted"], 3)
        self.assertTrue(any("appear to be ignored" in message for message in messages))
        dates = {row["published_date"] for row in db.week_items(self.conn, START, END)}
        self.assertTrue(all(START <= value <= END for value in dates))

    def test_empty_page_is_not_mistaken_for_ignored_parameters(self):
        messages: list[str] = []
        fetcher = support.StubFetch(
            lambda url, kwargs: support.json_result({"totalCount": 0, "hits": []}, url=url)
        )
        stats = doffin.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, key="test-key", logger=messages.append,
            fetched_at="2026-11-30T00:00:00Z",
        )
        self.assertEqual(stats["inserted"], 0)
        self.assertFalse(any("appear to be ignored" in message for message in messages))


class DateTests(unittest.TestCase):
    def test_iso_timestamps(self):
        self.assertEqual(doffin.normalize_date("2026-11-24T08:12:00Z"), "2026-11-24")
        self.assertEqual(doffin.normalize_date("2026-11-26T11:45:00+01:00"), "2026-11-26")

    def test_dotted_dates(self):
        self.assertEqual(doffin.normalize_date("24.11.2026"), "2026-11-24")

    def test_missing_dates(self):
        self.assertEqual(doffin.normalize_date(""), "")
        self.assertEqual(doffin.normalize_date("not a date"), "")


def doffin_max_bucket(row):
    from nmb import taxonomy

    return taxonomy.is_valid_bucket(row["category_hint"])


if __name__ == "__main__":
    unittest.main()
