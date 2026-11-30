"""EUR-Lex adapter: two-query shape, act normalization, fixtures, idempotency.

Everything runs from the recorded Cellar responses for 2026-W48 —
``eurlex_rows_2026w48.json`` (41 works dated in the window) and
``eurlex_titles_2026w48.json`` (26 of them with an English title). No socket is
opened.
"""

import json
import os
import socket
import tempfile
import unittest
import urllib.parse
from unittest import mock

from nmb import db, taxonomy
from nmb.sources import eurlex
from tests import support
from tests.support import END, START, WEEK

ROWS_FIXTURE = "eurlex_rows_2026w48.json"
TITLES_FIXTURE = "eurlex_titles_2026w48.json"


def fresh_conn(directory: str):
    conn = db.connect(os.path.join(directory, "nmb.sqlite"))
    db.init_db(conn)
    return conn


def fixture_fetch(rows_payload=None, titles_payload=None):
    """Answer the date query and the title query from the recorded fixtures."""
    rows = rows_payload if rows_payload is not None else support.load_json(ROWS_FIXTURE)
    titles = titles_payload if titles_payload is not None else support.load_json(TITLES_FIXTURE)

    def handler(url, kwargs):
        query = urllib.parse.parse_qs(kwargs["data"].decode("utf-8"))["query"][0]
        payload = titles if "VALUES ?work" in query else rows
        return support.json_result(payload, url=url)

    return support.StubFetch(handler)


class QueryTests(unittest.TestCase):
    def test_date_query_is_sector_3_and_the_iso_week(self):
        query = eurlex.build_date_query(START, END)
        self.assertIn('FILTER(STRSTARTS(STR(?celex), "3"))', query)
        self.assertIn('STR(?date) >= "2026-11-23"', query)
        self.assertIn('STR(?date) <= "2026-11-29"', query)
        self.assertIn("cdm:work_date_document", query)
        self.assertIn("ORDER BY ?date ?celex", query)
        # Cellar does not match typed literals in a triple pattern; a literal
        # CELEX would silently return nothing.
        self.assertNotIn('id_celex "', query)
        # The title join must not be part of this query: corpus-wide it is the
        # difference between five seconds and a timeout.
        self.assertNotIn("expression_title", query)

    def test_title_query_asks_only_for_the_named_works(self):
        works = [
            "http://publications.europa.eu/resource/cellar/aaa",
            "http://publications.europa.eu/resource/cellar/bbb",
        ]
        query = eurlex.build_title_query(works)
        for uri in works:
            self.assertIn(f"<{uri}>", query)
        self.assertIn("VALUES ?work", query)
        self.assertIn("cdm:expression_uses_language <" + eurlex.ENGLISH + ">", query)
        self.assertIn("cdm:expression_title ?title", query)
        # A required join: wrapping this in OPTIONAL returns an empty result.
        self.assertNotIn("OPTIONAL", query)

    def test_endpoint_is_the_unauthenticated_public_one(self):
        self.assertEqual(
            eurlex.API_URL, "https://publications.europa.eu/webapi/rdf/sparql"
        )


class ParseTests(unittest.TestCase):
    def test_rows_fixture_parses_into_sorted_unique_works(self):
        rows = eurlex.parse_rows(support.load_json(ROWS_FIXTURE))
        self.assertEqual(len(rows), 41)
        self.assertEqual([r["celex"] for r in rows], sorted(r["celex"] for r in rows))
        self.assertEqual(len({r["celex"] for r in rows}), len(rows))
        for row in rows:
            self.assertTrue(row["work"].startswith("http://publications.europa.eu/"))
            self.assertEqual(row["date"].count("-"), 2)

    def test_titles_fixture_covers_26_of_the_41_works(self):
        titles = eurlex.parse_titles(support.load_json(TITLES_FIXTURE))
        self.assertEqual(len(titles), 26)

    def test_longest_title_wins_when_a_work_binds_several(self):
        payload = {
            "results": {
                "bindings": [
                    {"work": {"value": "urn:w"}, "title": {"value": "Short title"}},
                    {"work": {"value": "urn:w"}, "title": {"value": "A much longer official title"}},
                ]
            }
        }
        self.assertEqual(eurlex.parse_titles(payload), {"urn:w": "A much longer official title"})

    def test_merge_keeps_works_without_a_title(self):
        rows = [
            {"work": "urn:a", "celex": "32026R0002", "date": "2026-11-25", "type": "R"},
            {"work": "urn:b", "celex": "32026R0001", "date": "2026-11-25", "type": "R"},
        ]
        acts = eurlex.merge_acts(rows, {"urn:a": "Title A"})
        self.assertEqual([act["celex"] for act in acts], ["32026R0001", "32026R0002"])
        self.assertEqual(acts[1]["title"], "Title A")
        self.assertEqual(acts[0]["title"], "")

    def test_empty_payloads_are_not_errors(self):
        self.assertEqual(eurlex.parse_rows({"results": {"bindings": []}}), [])
        self.assertEqual(eurlex.parse_rows({}), [])
        self.assertEqual(eurlex.parse_titles({}), {})


class MaterialsFilterTests(unittest.TestCase):
    def test_materials_titles_match(self):
        for title in (
            "Commission Regulation (EU) 2026/2593 amending Annex XVII to Regulation (EC) No 1907/2006 as regards creosote",
            "Directive (EU) 2026/1 on end-of-life vehicles",
            "Commission Implementing Regulation on carbon border adjustment",
            "Regulation on batteries and waste batteries",
            "Decision on the use of hazardous substances in electrical equipment",
            "Regulation on critical raw materials",
            "Regulation on ecodesign for sustainable products",
        ):
            self.assertTrue(eurlex.is_materials_act(title), title)

    def test_non_materials_titles_do_not_match(self):
        for title in (
            # GMO authorisation: "authorisation" alone must not be a signal
            "Commission Implementing Decision (EU) 2026/2602 of 25 November 2026 renewing the authorisation "
            "for placing on the market of products containing genetically modified soybean",
            # foreign policy / institutional noise
            "Council Decision (CFSP) 2026/2600 amending Decision (CFSP) 2021/1143 on a European Union Military Assistance Mission",
            "Council Decision in support of enhancing the operational effectiveness of the Organisation for the "
            "Prohibition of Chemical Weapons (OPCW)",
            "Council Decision amending Decision (CFSP) 2026/455 on restrictive measures to combat terrorism",
            "Council Recommendation on the appointment of the President of the European Central Bank",
            "Council Decision (EU, Euratom) amending the Council's Rules of Procedure",
            "Commission Implementing Decision on harmonised standards for domestic cooking appliances",
            "",
        ):
            self.assertFalse(eurlex.is_materials_act(title), title)

    def test_reach_must_be_a_word_not_a_verb_form(self):
        self.assertFalse(eurlex.is_materials_act("Decision reaching a conclusion on the annual report"))
        self.assertTrue(eurlex.is_materials_act("Regulation amending REACH Annex XVII"))

    def test_corrigenda_are_recognised(self):
        self.assertTrue(eurlex.is_corrigendum("32025R1190R(02)", "Corrigendum to Regulation"))
        self.assertTrue(eurlex.is_corrigendum("32026R0001", "CORRIGENDUM to Decision"))
        self.assertFalse(eurlex.is_corrigendum("32026R2593", "Commission Regulation (EU) 2026/2593"))


class ActTypeTests(unittest.TestCase):
    def test_celex_letter_gives_the_base_type(self):
        self.assertEqual(eurlex.act_type_label("32026R2593", "Commission Regulation (EU) 2026/2593"), "Regulation")
        self.assertEqual(eurlex.act_type_label("32026L2610", "Directive (EU) 2026/2610"), "Directive")
        self.assertEqual(eurlex.act_type_label("32026D2600", "Council Decision (CFSP) 2026/2600"), "Decision")

    def test_title_prefix_refines_to_implementing_and_delegated(self):
        self.assertEqual(
            eurlex.act_type_label("32026R2626", "Commission Implementing Regulation (EU) 2026/2626"),
            "Implementing regulation",
        )
        self.assertEqual(
            eurlex.act_type_label("32026R0401", "Commission Delegated Regulation (EU) 2026/401"),
            "Delegated regulation",
        )
        self.assertEqual(
            eurlex.act_type_label("32026D2602", "Commission Implementing Decision (EU) 2026/2602"),
            "Implementing decision",
        )

    def test_topic_label_names_the_regime(self):
        self.assertEqual(eurlex.topic_label("amending Annex XVII to Regulation (EC) No 1907/2006"), "chemicals regulation")
        self.assertEqual(eurlex.topic_label("establishing a carbon border adjustment mechanism"), "carbon border adjustment")
        self.assertEqual(eurlex.topic_label("on batteries and waste batteries 2023/1542"), "batteries regulation")
        self.assertEqual(eurlex.topic_label("amending Directive 2011/65 on hazardous substances"), "hazardous substances")
        self.assertEqual(eurlex.topic_label("cancelling a biocidal product authorisation"), "")


class NormalizationTests(unittest.TestCase):
    def test_act_becomes_a_regulation_item_with_a_primary_url(self):
        act = {
            "celex": "32026R2593",
            "date": "2026-11-25",
            "type": "R",
            "title": "Commission Regulation (EU) 2026/2593 of 25 November 2026 amending Annex XVII to "
            "Regulation (EC) No 1907/2006 as regards creosote",
        }
        item = eurlex.act_to_item(act, week=WEEK, retrieved_at="2026-11-30T00:00:00Z")
        self.assertEqual(item["source"], "eurlex")
        self.assertEqual(item["source_id"], "32026R2593")
        self.assertEqual(item["category_hint"], "regulation")
        self.assertEqual(item["country"], "EU")
        self.assertEqual(item["published_date"], "2026-11-25")
        self.assertEqual(
            item["source_url"],
            "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32026R2593",
        )
        # The title is the engine's "<country> - <category> - <subject>" anatomy,
        # with the regime as category and the act's own title as subject.
        self.assertTrue(item["title"].startswith("EU \u2013 chemicals regulation \u2013 Commission Regulation"))
        # The summary is the act's own title, verbatim: the drafter quotes the
        # first sentence of it, so collector metadata must not live there.
        self.assertEqual(item["summary_raw"], act["title"])

    def test_incomplete_act_is_skipped(self):
        self.assertIsNone(eurlex.act_to_item({"celex": "32026R2593", "title": "", "date": "2026-11-25"}))
        self.assertIsNone(eurlex.act_to_item({"celex": "", "title": "Something", "date": "2026-11-25"}))
        self.assertIsNone(eurlex.act_to_item({"celex": "32026R2593", "title": "Something", "date": ""}))

    def test_taxonomy_never_rebuckets_a_legal_act(self):
        # "standards" and "grant" would claim a normal record; a legal instrument
        # is regulation whatever its title mentions.
        self.assertEqual(
            taxonomy.classify("amending harmonised standards for cement", source="eurlex"),
            "regulation",
        )
        self.assertEqual(
            taxonomy.classify("grant scheme for battery recycling", source="eurlex"),
            "regulation",
        )


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = fresh_conn(self.tmp.name)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_fixture_collect_inserts_only_materials_acts(self):
        fetcher = fixture_fetch()
        stats = eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, fetched_at="2026-11-30T00:00:00Z",
            logger=lambda message: None,
        )
        self.assertEqual(stats["status"], "ok")
        self.assertEqual(stats["fetched"], 41)
        self.assertEqual(stats["inserted"], 2)
        # The 15 works without an English title are all corrigenda, so they are
        # counted (and dropped) as corrigenda rather than as missing titles.
        self.assertEqual(stats["corrigenda"], 16)
        self.assertEqual(stats["no_title"], 0)
        self.assertEqual(stats["not_materials"], 23)
        self.assertEqual(db.count_rows(self.conn, "raw_items"), 2)
        # Two requests: the date scan, then one title batch.
        self.assertEqual(len(fetcher.calls), 2)

        rows = db.week_items(self.conn, START, END)
        self.assertEqual({row["source_id"] for row in rows}, {"32026R2593", "32026R2626"})
        for row in rows:
            self.assertEqual(row["source"], "eurlex")
            self.assertEqual(row["category_hint"], "regulation")
            self.assertEqual(row["country"], "EU")
            self.assertTrue(row["source_url"].startswith("https://eur-lex.europa.eu/"))
            self.assertTrue(START <= row["published_date"] <= END)
            self.assertTrue(row["id"].startswith("nmb-"))
            # The summary is the act's own title; collector metadata stays out of it.
            self.assertTrue(row["summary_raw"])
            self.assertNotIn("CELEX", row["summary_raw"])

    def test_second_run_adds_zero_rows_and_keeps_ids(self):
        eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fixture_fetch(), fetched_at="2026-11-30T00:00:00Z",
            logger=lambda message: None,
        )
        first = [(row["id"], row["source_id"]) for row in db.week_items(self.conn, START, END)]
        stats = eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fixture_fetch(), fetched_at="2026-11-30T01:00:00Z",
            logger=lambda message: None,
        )
        second = [(row["id"], row["source_id"]) for row in db.week_items(self.conn, START, END)]
        self.assertEqual(stats["inserted"], 0)
        self.assertEqual(stats["duplicates"], 2)
        self.assertEqual(db.count_rows(self.conn, "items"), 2)
        self.assertEqual(db.count_rows(self.conn, "raw_items"), 2)
        self.assertEqual(first, second)

    def test_act_outside_the_window_is_skipped(self):
        payload = json.loads(json.dumps(support.load_json(ROWS_FIXTURE)))
        for binding in payload["results"]["bindings"]:
            binding["date"]["value"] = "2026-11-01"
        stats = eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fixture_fetch(rows_payload=payload),
            fetched_at="2026-11-30T00:00:00Z", logger=lambda message: None,
        )
        self.assertEqual(stats["inserted"], 0)
        self.assertEqual(db.count_rows(self.conn, "items"), 0)

    def test_empty_week_is_reported_as_no_acts(self):
        messages: list[str] = []
        fetcher = fixture_fetch(rows_payload={"results": {"bindings": []}})
        stats = eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, fetched_at="2026-11-30T00:00:00Z", logger=messages.append,
        )
        self.assertEqual(stats["status"], "no_acts")
        self.assertEqual(stats["fetched"], 0)
        self.assertEqual(db.count_rows(self.conn, "items"), 0)
        self.assertTrue(any("no indexed legal act" in m for m in messages))
        # No title round-trip is attempted for an empty week.
        self.assertEqual(len(fetcher.calls), 1)

    def test_http_error_is_reported_not_raised(self):
        messages: list[str] = []
        stats = eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.blocked_fetch(503, "service unavailable"),
            fetched_at="2026-11-30T00:00:00Z", logger=messages.append,
        )
        self.assertEqual(stats["status"], "error")
        self.assertTrue(any("503" in m for m in messages))

    def test_invalid_json_is_reported_not_raised(self):
        messages: list[str] = []
        fetcher = support.StubFetch(
            lambda url, kwargs: support.json_result(b"<html>not sparql</html>", url=url)
        )
        stats = eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=fetcher, fetched_at="2026-11-30T00:00:00Z", logger=messages.append,
        )
        self.assertEqual(stats["status"], "error")
        self.assertTrue(any("invalid JSON" in m for m in messages))

    def test_a_failing_title_query_is_an_error_not_an_empty_week(self):
        rows = support.load_json(ROWS_FIXTURE)

        def handler(url, kwargs):
            query = urllib.parse.parse_qs(kwargs["data"].decode("utf-8"))["query"][0]
            if "VALUES ?work" in query:
                raise support.FetchError(url, 500, "boom")
            return support.json_result(rows, url=url)

        messages: list[str] = []
        stats = eurlex.collect(
            self.conn, week=WEEK, start_date=START, end_date=END,
            fetch=support.StubFetch(handler), fetched_at="2026-11-30T00:00:00Z",
            logger=messages.append,
        )
        self.assertEqual(stats["status"], "error")
        self.assertEqual(stats["inserted"], 0)
        self.assertEqual(db.count_rows(self.conn, "items"), 0)

    def test_collect_opens_no_socket(self):
        def explode(*args, **kwargs):
            raise AssertionError("the collector must not touch the network during tests")

        with mock.patch.object(socket, "socket", explode), mock.patch.object(
            socket, "create_connection", explode
        ), mock.patch.object(socket, "getaddrinfo", explode):
            stats = eurlex.collect(
                self.conn, week=WEEK, start_date=START, end_date=END,
                fetch=fixture_fetch(), fetched_at="2026-11-30T00:00:00Z",
                logger=lambda message: None,
            )
        self.assertEqual(stats["status"], "ok")
        self.assertEqual(stats["inserted"], 2)


if __name__ == "__main__":
    unittest.main()
