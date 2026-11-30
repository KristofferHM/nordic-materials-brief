"""TED adapter: query shape, normalization, fixture parsing, idempotency."""

import json
import os
import tempfile
import unittest

from nmb import db
from nmb.sources import ted
from tests import support
from tests.support import END, START, WEEK


def fresh_conn(directory: str):
    conn = db.connect(os.path.join(directory, "nmb.sqlite"))
    db.init_db(conn)
    return conn


class QueryTests(unittest.TestCase):
    def test_query_has_nordic_countries_cpv_dates_and_sort(self):
        query = ted.build_query(START, END)
        self.assertIn("buyer-country IN (SWE NOR DNK FIN)", query)
        self.assertIn("classification-cpv IN (", query)
        self.assertIn("24*", query)
        self.assertIn("publication-date>=20261123", query)
        self.assertIn("publication-date<=20261129", query)
        # Sorting must be in the query; the body has no sort parameter.
        self.assertTrue(query.endswith("SORT BY publication-date DESC"))

    def test_query_honours_custom_prefixes(self):
        query = ted.build_query(START, END, prefixes=("24", "25"))
        self.assertIn("classification-cpv IN (24* 25*)", query)

    def test_environment_can_narrow_cpv(self):
        previous = os.environ.get("NMB_CPV_PREFIXES")
        os.environ["NMB_CPV_PREFIXES"] = "24,31"
        try:
            self.assertEqual(ted.cpv_prefixes(), ("24", "31"))
        finally:
            if previous is None:
                os.environ.pop("NMB_CPV_PREFIXES", None)
            else:
                os.environ["NMB_CPV_PREFIXES"] = previous


class LanguageTests(unittest.TestCase):
    def test_prefers_english(self):
        title = {"swe": "Svensk titel", "eng": "English title"}
        self.assertEqual(ted.pick_language(title, "SWE"), "English title")

    def test_falls_back_to_buyer_country_language(self):
        title = {"swe": "Svensk titel", "fin": "Suomi otsikko"}
        self.assertEqual(ted.pick_language(title, "SWE"), "Svensk titel")
        self.assertEqual(ted.pick_language(title, "FIN"), "Suomi otsikko")

    def test_list_values_are_unwrapped(self):
        self.assertEqual(ted.pick_language({"eng": ["First", "Second"]}, "NOR"), "First")


class NormalizationTests(unittest.TestCase):
    def test_notice_without_title_uses_its_own_description(self):
        notice = {
            "publication-number": "123456-2026",
            "publication-date": "2026-11-24+01:00",
            "buyer-country": ["SWE"],
            "description-lot": {"eng": ["Supply of copper wire for  substation   work"]},
        }
        item = ted.notice_to_item(notice, week=WEEK, retrieved_at="2026-11-30T00:00:00Z")
        self.assertEqual(item["title"], "Supply of copper wire for substation work")
        self.assertEqual(item["country"], "SE")
        self.assertEqual(item["published_date"], "2026-11-24")
        self.assertEqual(
            item["source_url"], "https://ted.europa.eu/en/notice/-/detail/123456-2026"
        )

    def test_notice_without_identifier_is_skipped(self):
        self.assertIsNone(ted.notice_to_item({"publication-date": "2026-11-24"}))

    def test_cpv_guard_accepts_any_configured_division(self):
        prefixes = ("24", "25")
        self.assertTrue(ted._matches_cpv({"classification-cpv": ["24310000"]}, prefixes))
        self.assertTrue(ted._matches_cpv({"classification-cpv": ["48000000", "25120000"]}, prefixes))
        self.assertFalse(ted._matches_cpv({"classification-cpv": ["48000000"]}, prefixes))
        self.assertFalse(ted._matches_cpv({"classification-cpv": []}, prefixes))


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = fresh_conn(self.tmp.name)
        self.page1 = support.load_json("ted_response_2026w48.json")
        self.page2 = support.load_json("ted_response_2026w48_page2.json")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_fixture_collect_inserts_normalized_items(self):
        fetcher = support.ted_page_fetch([self.page1], total=367)
        stats = ted.collect(
            self.conn,
            week=WEEK,
            start_date=START,
            end_date=END,
            fetch=fetcher,
            page_size=100,
            fetched_at="2026-11-30T00:00:00Z",
        )
        expected = len(self.page1["notices"])
        self.assertEqual(stats["status"], "ok")
        self.assertEqual(stats["inserted"], expected)
        self.assertEqual(db.count_rows(self.conn, "raw_items"), expected)

        rows = db.week_items(self.conn, START, END)
        self.assertEqual(len(rows), expected)
        for row in rows:
            self.assertTrue(row["id"].startswith("nmb-"))
            self.assertEqual(row["source"], "ted")
            self.assertIn(row["country"], {"SE", "NO", "DK", "FI", ""})
            self.assertTrue(row["source_url"].startswith("https://ted.europa.eu/"))
            self.assertTrue(START <= row["published_date"] <= END)
            self.assertTrue(row["title"])
            self.assertEqual(row["category_hint"], ted.taxonomy.classify(
                f"{row['title']} {row['summary_raw']}", source="ted"
            ))
            self.assertTrue(ted.taxonomy.is_valid_bucket(row["category_hint"]))

    def test_second_run_adds_zero_rows_and_keeps_ids(self):
        fetcher = support.ted_page_fetch([self.page1], total=367)
        ted.collect(
            self.conn, week=WEEK, start_date=START, end_date=END, fetch=fetcher,
            fetched_at="2026-11-30T00:00:00Z",
        )
        first = [(row["id"], row["source_id"]) for row in db.week_items(self.conn, START, END)]
        items_before = db.count_rows(self.conn, "items")
        raw_before = db.count_rows(self.conn, "raw_items")

        stats = ted.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.ted_page_fetch([self.page1], total=367),
            fetched_at="2026-11-30T01:00:00Z",
        )
        second = [(row["id"], row["source_id"]) for row in db.week_items(self.conn, START, END)]
        self.assertEqual(stats["inserted"], 0)
        self.assertEqual(stats["duplicates"], len(self.page1["notices"]))
        self.assertEqual(db.count_rows(self.conn, "items"), items_before)
        self.assertEqual(db.count_rows(self.conn, "raw_items"), raw_before)
        self.assertEqual(first, second)

    def test_iteration_paging_follows_the_token_until_short_page(self):
        fetcher = support.ted_page_fetch([self.page1, self.page2], total=367)
        stats = ted.collect(
            self.conn, week=WEEK, start_date=START, end_date=END, fetch=fetcher,
            page_size=5, max_pages=5, fetched_at="2026-11-30T00:00:00Z",
        )
        # page 1, page 2, then an empty page that carries no token.
        self.assertEqual(stats["pages"], 3)
        self.assertEqual(stats["fetched"], 10)
        self.assertEqual(db.count_rows(self.conn, "raw_items"), 10)

        bodies = [json.loads(call["kwargs"]["data"]) for call in fetcher.calls]
        self.assertNotIn("iterationNextToken", bodies[0])
        self.assertEqual(
            bodies[1].get("iterationNextToken"), self.page1.get("iterationNextToken")
        )
        self.assertEqual(
            bodies[2].get("iterationNextToken"), self.page2.get("iterationNextToken")
        )
        # Recorded ITERATION pages must be disjoint: that is why re-runs are stable.
        first_ids = {n["publication-number"] for n in self.page1["notices"]}
        second_ids = {n["publication-number"] for n in self.page2["notices"]}
        self.assertEqual(first_ids & second_ids, set())

    def test_repeated_publication_number_across_pages_is_stored_once(self):
        # Defensive path: if the API ever repeats an id, the run-level seen set
        # must stop it before it reaches SQLite.
        repeated = json.loads(json.dumps(self.page1))
        stats = ted.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.ted_page_fetch([self.page1, repeated], total=367),
            page_size=5, max_pages=5, fetched_at="2026-11-30T00:00:00Z",
        )
        self.assertEqual(stats["fetched"], len(self.page1["notices"]))
        self.assertEqual(db.count_rows(self.conn, "raw_items"), len(self.page1["notices"]))

    def test_notices_outside_the_week_are_skipped(self):
        payload = json.loads(json.dumps(self.page1))
        payload["notices"][0]["publication-date"] = "2026-11-01+01:00"
        stats = ted.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.ted_page_fetch([payload], total=1),
            fetched_at="2026-11-30T00:00:00Z",
        )
        self.assertGreaterEqual(stats["skipped"], 1)
        dates = {row["published_date"] for row in db.week_items(self.conn, START, END)}
        self.assertNotIn("2026-11-01", dates)

    def test_api_error_is_reported_not_raised(self):
        stats = ted.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.blocked_fetch(500, "boom"),
            fetched_at="2026-11-30T00:00:00Z",
            logger=lambda message: None,
        )
        self.assertEqual(stats["status"], "error")
        self.assertIn("500", stats["error"])


if __name__ == "__main__":
    unittest.main()
