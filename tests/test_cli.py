"""End-to-end CLI tests with recorded fixtures (no live network)."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from nmb import collect, db
from tests import support
from tests.support import END, START, WEEK


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "data", "nmb.sqlite")
        self.out_path = os.path.join(self.tmp.name, "out", "candidates.json")
        self.page1 = support.load_json("ted_response_2026w48.json")
        self.ted_fetcher = support.ted_page_fetch([self.page1], total=367)
        self.echa_fetcher = support.blocked_fetch(403, "blocked by gateway")
        self.patchers = [
            mock.patch("nmb.sources.ted.default_fetch", new=self.ted_fetcher),
            mock.patch("nmb.sources.echa.default_fetch", new=self.echa_fetcher),
            # An empty EUR-Lex week by default: a CLI test must never reach the
            # live Cellar endpoint. The source-specific test opts in below.
            mock.patch("nmb.sources.eurlex.default_fetch", new=support.eurlex_fetch()),
            mock.patch.dict(os.environ, {"DOFFIN_AZURE_KEY": ""}, clear=False),
        ]
        for patcher in self.patchers:
            patcher.start()
        self.stderr = io.StringIO()

    def tearDown(self):
        for patcher in self.patchers:
            patcher.stop()
        self.tmp.cleanup()

    def run_cli(self, extra=None):
        argv = ["--week", WEEK, "--db", self.db_path, "--out", self.out_path]
        argv.extend(extra or [])
        with redirect_stderr(self.stderr), redirect_stdout(io.StringIO()):
            return collect.main(argv)

    def test_end_to_end_writes_contract_shaped_candidates(self):
        code = self.run_cli()
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.out_path))
        with open(self.out_path, encoding="utf-8") as handle:
            candidates = json.load(handle)
        self.assertEqual(len(candidates), len(self.page1["notices"]))
        for candidate in candidates:
            self.assertEqual(tuple(candidate), db.CANDIDATE_FIELDS)
            self.assertTrue(candidate["id"].startswith("nmb-"))
            self.assertEqual(candidate["source"], "ted")
            self.assertTrue(candidate["source_url"].startswith("https://ted.europa.eu/"))
            self.assertTrue(candidate["title"])
            self.assertTrue(candidate["retrieved_at"])
            self.assertIn(candidate["category_hint"], ("regulation", "procurement",
                                                      "capacity_investment", "funding",
                                                      "standards", "market_structure"))

    def test_second_identical_run_is_byte_identical_with_zero_new_rows(self):
        self.assertEqual(self.run_cli(), 0)
        with open(self.out_path, "rb") as handle:
            first_bytes = handle.read()
        conn = db.connect(self.db_path)
        items_after_first = db.count_rows(conn, "items")
        raw_after_first = db.count_rows(conn, "raw_items")
        conn.close()

        self.assertEqual(self.run_cli(), 0)
        with open(self.out_path, "rb") as handle:
            second_bytes = handle.read()

        self.assertEqual(first_bytes, second_bytes)
        conn = db.connect(self.db_path)
        try:
            self.assertEqual(db.count_rows(conn, "items"), items_after_first)
            self.assertEqual(db.count_rows(conn, "raw_items"), raw_after_first)
            inserted = conn.execute(
                "SELECT COUNT(*) FROM items WHERE source = 'ted'"
            ).fetchone()[0]
            self.assertEqual(inserted, len(self.page1["notices"]))
        finally:
            conn.close()

    def test_doffin_warns_and_skips_without_breaking_the_run(self):
        self.assertEqual(self.run_cli(), 0)
        self.assertIn("DOFFIN_AZURE_KEY is not set", self.stderr.getvalue())
        conn = db.connect(self.db_path)
        try:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM items WHERE source='doffin'").fetchone()[0], 0
            )
        finally:
            conn.close()

    def test_echa_block_lands_in_manual_review(self):
        self.assertEqual(self.run_cli(), 0)
        conn = db.connect(self.db_path)
        try:
            review = conn.execute(
                "SELECT source_url FROM manual_review WHERE source='echa'"
            ).fetchall()
            self.assertEqual(len(review), 3)
            self.assertTrue(all(row[0].startswith("https://echa.europa.eu/") for row in review))
        finally:
            conn.close()

    def test_candidates_are_limited_to_the_requested_week(self):
        self.assertEqual(self.run_cli(), 0)
        with open(self.out_path, encoding="utf-8") as handle:
            candidates = json.load(handle)
        self.assertTrue(candidates)
        for candidate in candidates:
            self.assertTrue(START <= candidate["published_date"] <= END, candidate)

    def test_source_subset_is_honoured(self):
        self.assertEqual(self.run_cli(["--sources", "ted"]), 0)
        self.assertNotIn("DOFFIN_AZURE_KEY", self.stderr.getvalue())

    def test_eurlex_items_join_the_same_candidate_file(self):
        with mock.patch(
            "nmb.sources.eurlex.default_fetch", new=support.eurlex_fixture_fetch()
        ):
            self.assertEqual(self.run_cli(["--sources", "ted,eurlex"]), 0)
        with open(self.out_path, encoding="utf-8") as handle:
            candidates = json.load(handle)
        self.assertEqual(len(candidates), len(self.page1["notices"]) + 2)
        regulation = [c for c in candidates if c["source"] == "eurlex"]
        self.assertEqual(len(regulation), 2)
        for candidate in regulation:
            self.assertEqual(candidate["category_hint"], "regulation")
            self.assertTrue(candidate["source_url"].startswith("https://eur-lex.europa.eu/"))
        self.assertIn("eurlex", self.stderr.getvalue())

    def test_ted_failure_exits_non_zero_but_still_writes_the_file(self):
        with mock.patch("nmb.sources.ted.default_fetch", new=support.blocked_fetch(500, "boom")):
            code = self.run_cli(["--sources", "ted"])
        self.assertEqual(code, 1)
        self.assertTrue(os.path.exists(self.out_path))
        with open(self.out_path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), [])

    def test_invalid_week_argument_exits_two(self):
        with self.assertRaises(SystemExit) as caught:
            collect.main(["--week", "2026-48", "--db", self.db_path])
        self.assertEqual(caught.exception.code, 2)

    def test_iso_week_parsing(self):
        start, end, label = collect.parse_week("2026-W48")
        self.assertEqual((start.isoformat(), end.isoformat(), label),
                         ("2026-11-23", "2026-11-29", "2026-W48"))
        with self.assertRaises(Exception):
            collect.parse_week("2026-W60")

    def test_unknown_source_is_rejected(self):
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            code = collect.main(["--week", WEEK, "--db", self.db_path,
                                 "--out", self.out_path, "--sources", "ted,nope"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
