"""Rendering: one model, three artefacts, byte-identical disclosure."""

import html as html_lib
import json
import re
import unittest

from nmb import candidates as C
from nmb import render as RN
from tests import pipeline_support as sup

DISCLOSURE = sup.policy().disclosure


def sample_issue(sponsor=None, sponsor_copy=None):
    items = [
        RN.build_item(
            item_id="2026-12-02-01",
            title="Norway - Gravel, sand, crushed stone and aggregates: Framework agreement",
            bucket="PROC",
            commentary=(
                "First paragraph about the notice and the buying authority it names.\n\n"
                "Second paragraph about the consequence for a supplier in the Nordic market, including the "
                "contract documents that carry the scope, the quantities and the award criteria.\n\n"
                "What to watch: the notice page, where amendments and the award decision are recorded."
            ),
            url="https://ted.europa.eu/en/notice/-/detail/900001-2026",
            publisher="Tenders Electronic Daily (TED), EU Publications Office",
            published_date="2026-11-25",
            retrieved_date="2026-11-29",
            excerpt="900001-2026 2026-11-25. Framework agreement for aggregates.",
            score=0.65,
            score_reason="sector CPV (gravel); materials vocabulary (minerals)",
            candidate_id="nmb-0000000000000001",
            commentary_words=140,
            commentary_origin="template",
        )
    ]
    return RN.build_issue(
        issue_date="2026-12-02",
        published_at="2026-12-01T07:00:00+01:00",
        disclosure=DISCLOSURE,
        items=items,
        edition=7,
        sponsor=sponsor,
        sponsor_copy=sponsor_copy,
    )


class MarkdownTests(unittest.TestCase):
    def setUp(self):
        self.md = RN.render_markdown(sample_issue())

    def test_skeleton(self):
        lines = self.md.split("\n")
        self.assertEqual("# Nordic Materials Brief - 2026-12-02", lines[0])
        self.assertEqual("Issue 7 - 1 items - compiled from public sources", lines[2])

    def test_item_heading_and_citation(self):
        self.assertIn("## 01. Norway - Gravel, sand, crushed stone and aggregates: Framework agreement", self.md)
        self.assertIn(
            "Source: https://ted.europa.eu/en/notice/-/detail/900001-2026 (retrieved 2026-11-29)", self.md
        )

    def test_citation_is_the_last_line_of_the_item(self):
        block = self.md.split("## 01. ")[1].split("\n\n---\n\n")[0]
        item_lines = [ln for ln in block.split("\n") if ln.strip()]
        citation = [ln for ln in item_lines if ln.startswith("Source: ")]
        self.assertEqual(1, len(citation))
        self.assertEqual(item_lines[-1], citation[0])

    def test_horizontal_rule_then_disclosure_last(self):
        self.assertTrue(self.md.rstrip("\n").endswith(DISCLOSURE))
        self.assertIn("\n---\n\n" + DISCLOSURE, self.md)

    def test_disclosure_is_one_line(self):
        tail = self.md.rstrip("\n").split("\n\n---\n\n")[-1]
        self.assertNotIn("\n", tail.strip())

    def test_no_sponsor_label_without_a_sponsor(self):
        # "Sponsored" appears inside the canonical disclosure, so the label that
        # matters is the slot marker "Sponsored: <name>".
        self.assertNotIn("Sponsored: ", self.md)

    def test_sponsor_block_is_labelled_and_outside_items(self):
        md = RN.render_markdown(sample_issue(sponsor="Acme AB", sponsor_copy="Graduate programme open."))
        self.assertIn("Sponsored: Acme AB", md)
        self.assertLess(md.index("Sponsored: Acme AB"), md.index("## 01."))


class HtmlTests(unittest.TestCase):
    def setUp(self):
        self.html = RN.render_html(sample_issue())

    def test_document_shape(self):
        self.assertTrue(self.html.startswith("<!DOCTYPE html>"))
        self.assertIn('<html lang="en">', self.html)
        self.assertIn('<meta charset="utf-8">', self.html)

    def test_no_external_resources_or_scripts(self):
        low = self.html.lower()
        for forbidden in ("<script", "<style", "<link", "@import", "javascript:"):
            self.assertNotIn(forbidden, low)
        self.assertNotIn("class=", self.html)

    def test_table_layout_and_width(self):
        self.assertIn('role="presentation"', self.html)
        self.assertIn('width="100%"', self.html)
        self.assertIn('width="600"', self.html)
        self.assertIn("width:600px;max-width:600px", self.html)
        self.assertIn('cellpadding="0" cellspacing="0" border="0"', self.html)

    def test_item_container_and_citation(self):
        self.assertEqual(1, self.html.count('data-item-id="2026-12-02-01"'))
        self.assertIn(
            'href="https://ted.europa.eu/en/notice/-/detail/900001-2026"', self.html
        )
        self.assertIn(
            ">https://ted.europa.eu/en/notice/-/detail/900001-2026</a> (retrieved 2026-11-29)", self.html
        )

    def test_disclosure_container_extracts_exactly(self):
        self.assertEqual(1, self.html.count('data-disclosure="true"'))
        self.assertEqual(DISCLOSURE, RN.html_disclosure_text(self.html))

    def test_title_is_escaped(self):
        issue = sample_issue()
        issue["items"][0]["title"] = "Sweden - Steel & aluminium <pilot> line"
        rendered = RN.render_html(issue)
        self.assertIn("Steel &amp; aluminium &lt;pilot&gt; line", rendered)
        self.assertNotIn("<pilot>", rendered)

    def test_sponsor_block_when_present(self):
        rendered = RN.render_html(sample_issue(sponsor="Acme AB", sponsor_copy="Graduate programme open."))
        self.assertIn("Sponsored: Acme AB", rendered)
        self.assertLess(rendered.index("Sponsored: Acme AB"), rendered.index('data-item-id='))


class JsonTests(unittest.TestCase):
    def setUp(self):
        self.issue = json.loads(RN.render_json(sample_issue()))

    def test_schema_required_fields(self):
        self.assertEqual("1.0", self.issue["schema_version"])
        meta = self.issue["issue"]
        for key in ("id", "issue_date", "published_at", "language", "subject", "disclosure", "sponsor"):
            self.assertIn(key, meta)
        self.assertEqual(meta["id"], meta["issue_date"])
        self.assertRegex(meta["issue_date"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
        self.assertRegex(meta["published_at"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}$")
        self.assertEqual("en", meta["language"])
        self.assertGreaterEqual(len(meta["subject"]), 8)
        self.assertGreaterEqual(len(meta["disclosure"]), 400)
        self.assertIsNone(meta["sponsor"])

    def test_item_required_fields(self):
        item = self.issue["items"][0]
        for key in ("id", "title", "bucket", "commentary", "source", "score", "score_reason"):
            self.assertIn(key, item)
        self.assertRegex(item["id"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2}$")
        self.assertGreaterEqual(len(item["title"]), 8)
        self.assertIn(item["bucket"], ("REG", "PROC", "CAPEX", "FUND", "STD", "STRUCT"))
        self.assertGreaterEqual(len(item["commentary"]), 200)
        self.assertGreaterEqual(item["score"], 0)
        self.assertLessEqual(item["score"], 1)
        self.assertGreaterEqual(len(item["score_reason"]), 8)
        source = item["source"]
        for key in ("url", "publisher", "retrieved_date", "excerpt"):
            self.assertIn(key, source)
        self.assertGreaterEqual(len(source["url"]), 12)
        self.assertGreaterEqual(len(source["publisher"]), 2)
        self.assertRegex(source["retrieved_date"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
        self.assertLessEqual(len(source["excerpt"]), 1200)

    def test_several_items_get_sequential_ids(self):
        issue = sample_issue()
        second = dict(issue["items"][0])
        second["id"] = "2026-12-02-02"
        issue["items"].append(second)
        parsed = json.loads(RN.render_json(issue))
        self.assertEqual(["2026-12-02-01", "2026-12-02-02"], [i["id"] for i in parsed["items"]])


class ParityTests(unittest.TestCase):
    def test_disclosure_is_identical_in_all_three_artefacts(self):
        issue = sample_issue()
        md = RN.render_markdown(issue)
        html_text = RN.render_html(issue)
        parsed = json.loads(RN.render_json(issue))
        md_disclosure = md.rstrip("\n").split("\n\n---\n\n")[-1].strip()
        self.assertEqual(DISCLOSURE, md_disclosure)
        self.assertEqual(DISCLOSURE, RN.html_disclosure_text(html_text))
        self.assertEqual(DISCLOSURE, parsed["issue"]["disclosure"])

    def test_item_ids_match_across_artefacts(self):
        issue = sample_issue()
        md_ids = re.findall(r"^## (\d{2})\. ", RN.render_markdown(issue), re.MULTILINE)
        html_ids = re.findall(r'data-item-id="[0-9-]+-(\d{2})"', RN.render_html(issue))
        json_ids = [i["id"][-2:] for i in json.loads(RN.render_json(issue))["items"]]
        self.assertEqual(md_ids, html_ids)
        self.assertEqual(md_ids, json_ids)


class WriteTests(unittest.TestCase):
    def test_write_artefacts(self):
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            written = RN.write_artefacts(sample_issue(), tmp)
            self.assertEqual({"issue.md", "issue.html", "issue.json"}, set(written))
            for name, path in written.items():
                self.assertTrue(os.path.isfile(path), name)
                with open(path, encoding="utf-8") as fh:
                    body = fh.read()
                self.assertTrue(body.endswith("\n"), name)
                self.assertNotIn("\r\n", body, name)


if __name__ == "__main__":
    unittest.main()
