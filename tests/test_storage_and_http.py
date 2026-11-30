"""Storage + HTTP primitive tests: dedupe semantics and bounded retries."""

import os
import sqlite3
import tempfile
import unittest
import urllib.error
from unittest import mock

from nmb import db
from nmb.http import FetchError, fetch


def fresh_conn(directory: str):
    conn = db.connect(os.path.join(directory, "nmb.sqlite"))
    db.init_db(conn)
    return conn


def make_item(conn, *, source="ted", source_id="1-2026", title="Steel supply", date="2026-11-24"):
    return db.insert_item(
        conn,
        source=source,
        source_id=source_id,
        title=title,
        summary_raw="summary",
        source_url=f"https://example.org/{source}/{source_id}",
        published_date=date,
        country="SE",
        category_hint="procurement",
        retrieved_at="2026-11-30T00:00:00Z",
        week="2026-W48",
    )


class IdTests(unittest.TestCase):
    def test_ids_are_deterministic(self):
        self.assertEqual(db.item_id("ted", "824887-2026"), db.item_id("ted", "824887-2026"))

    def test_ids_differ_per_source(self):
        self.assertNotEqual(db.item_id("ted", "1-2026"), db.item_id("doffin", "1-2026"))

    def test_content_hash_ignores_case_and_spacing(self):
        first = db.content_hash("Supply of  Steel", "2026-11-24")
        second = db.content_hash("supply of steel", "2026-11-24")
        self.assertEqual(first, second)

    def test_content_hash_changes_with_date(self):
        self.assertNotEqual(
            db.content_hash("Steel", "2026-11-24"), db.content_hash("Steel", "2026-11-25")
        )


class InsertTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = fresh_conn(self.tmp.name)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_duplicate_source_id_is_ignored(self):
        self.assertEqual(make_item(self.conn), "inserted")
        self.assertEqual(make_item(self.conn), "duplicate_source")
        self.assertEqual(db.count_rows(self.conn, "items"), 1)

    def test_same_content_from_another_source_is_ignored(self):
        self.assertEqual(make_item(self.conn, source="ted", source_id="1-2026"), "inserted")
        outcome = make_item(self.conn, source="doffin", source_id="9-2026")
        self.assertEqual(outcome, "duplicate_content")
        self.assertEqual(db.count_rows(self.conn, "items"), 1)

    def test_different_content_is_kept(self):
        make_item(self.conn, source_id="1-2026", title="Steel supply")
        self.assertEqual(make_item(self.conn, source_id="2-2026", title="Copper supply"), "inserted")
        self.assertEqual(db.count_rows(self.conn, "items"), 2)

    def test_retrieved_at_of_first_insert_wins(self):
        make_item(self.conn, source_id="1-2026")
        self.conn.execute(
            "UPDATE items SET retrieved_at = '2026-11-30T00:00:00Z' WHERE source_id = '1-2026'"
        )
        make_item(self.conn, source_id="1-2026")
        value = self.conn.execute("SELECT retrieved_at FROM items").fetchone()[0]
        self.assertEqual(value, "2026-11-30T00:00:00Z")

    def test_raw_payload_is_stored_once(self):
        payload = {"publication-number": "1-2026", "notice-title": {"eng": "Steel"}}
        self.assertTrue(
            db.insert_raw(self.conn, source="ted", source_id="1-2026", payload=payload,
                          fetched_at="2026-11-30T00:00:00Z", week="2026-W48")
        )
        self.assertFalse(
            db.insert_raw(self.conn, source="ted", source_id="1-2026", payload=payload,
                          fetched_at="2026-11-30T01:00:00Z", week="2026-W48")
        )
        self.assertEqual(db.count_rows(self.conn, "raw_items"), 1)

    def test_manual_review_is_idempotent(self):
        def add():
            return db.add_manual_review(
                self.conn, source="echa", source_url="https://echa.europa.eu/newsroom",
                reason="http_403", detail="blocked", week="2026-W48",
                created_at="2026-11-30T00:00:00Z",
            )

        self.assertTrue(add())
        self.assertFalse(add())
        self.assertEqual(db.count_rows(self.conn, "manual_review"), 1)

    def test_week_selection_is_ordered_and_bounded(self):
        make_item(self.conn, source_id="a", title="A", date="2026-11-24")
        make_item(self.conn, source_id="b", title="B", date="2026-11-26")
        make_item(self.conn, source_id="c", title="C", date="2026-12-01")
        rows = db.week_items(self.conn, "2026-11-23", "2026-11-29")
        self.assertEqual([row["source_id"] for row in rows], ["b", "a"])

    def test_candidate_payload_has_exactly_the_contract_fields(self):
        make_item(self.conn)
        rows = db.week_items(self.conn, "2026-11-23", "2026-11-29")
        candidate = db.candidate_payload(rows)[0]
        self.assertEqual(tuple(candidate), db.CANDIDATE_FIELDS)
        self.assertEqual(
            db.CANDIDATE_FIELDS,
            ("id", "source", "source_url", "published_date", "title",
             "summary_raw", "country", "category_hint", "retrieved_at"),
        )


class HttpTests(unittest.TestCase):
    def _response(self, status=200, body=b"ok"):
        response = mock.MagicMock()
        response.status = status
        response.read.return_value = body
        response.headers = {"Content-Type": "text/plain"}
        response.__enter__ = lambda self_: self_
        response.__exit__ = lambda *args: False
        return response

    def test_client_error_is_not_retried(self):
        error = urllib.error.HTTPError("https://x", 403, "Forbidden", {}, None)
        error.read = lambda *args, **kwargs: b"blocked"
        with mock.patch("nmb.http.urllib.request.urlopen", side_effect=error) as opener:
            with self.assertRaises(FetchError) as caught:
                fetch("https://x", retries=2)
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(opener.call_count, 1)

    def test_server_error_is_retried_then_succeeds(self):
        error = urllib.error.HTTPError("https://x", 503, "Unavailable", {}, None)
        error.read = lambda *args, **kwargs: b"later"
        with mock.patch(
            "nmb.http.urllib.request.urlopen",
            side_effect=[error, self._response(200, b"payload")],
        ) as opener:
            result = fetch("https://x", retries=2, backoff=0, sleep=lambda _: None)
        self.assertEqual(result.status, 200)
        self.assertEqual(result.body, b"payload")
        self.assertEqual(opener.call_count, 2)

    def test_retries_exhaust_into_fetch_error(self):
        with mock.patch(
            "nmb.http.urllib.request.urlopen",
            side_effect=urllib.error.URLError("no route"),
        ) as opener:
            with self.assertRaises(FetchError) as caught:
                fetch("https://x", retries=2, backoff=0, sleep=lambda _: None)
        self.assertEqual(caught.exception.status, 0)
        self.assertEqual(opener.call_count, 3)

    def test_post_body_and_headers_are_passed(self):
        with mock.patch(
            "nmb.http.urllib.request.urlopen", return_value=self._response()
        ) as opener:
            fetch("https://x", data=b"{}", headers={"Content-Type": "application/json"})
        request = opener.call_args[0][0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.data, b"{}")
        self.assertEqual(request.get_header("Content-type"), "application/json")


if __name__ == "__main__":
    unittest.main()
