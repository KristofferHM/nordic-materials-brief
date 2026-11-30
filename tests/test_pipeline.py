"""End-to-end: fixture in, three artefacts out, lint gate wired and enforced."""

import json
import os
import tempfile
import unittest

from nmb import pipeline as PL
from tests import pipeline_support as sup


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def read_json(path):
    return json.loads(read(path))


def run_fixture(out_dir, **kwargs):
    kwargs.setdefault("candidates_path", sup.CANDIDATE_FIXTURE)
    kwargs.setdefault("published_at", sup.PUBLISHED_AT)
    kwargs.setdefault("issue_date", sup.ISSUE_DATE)
    return PL.run(out_dir=out_dir, **kwargs)


class FullRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "out")
        self.addCleanup(self.tmp.cleanup)

    def test_writes_three_artefacts_and_an_audit_trail(self):
        result = run_fixture(self.out, allow_lint_unavailable=True)
        self.assertEqual(0, result.exit_code, result.report.get("error"))
        for name in ("issue.md", "issue.html", "issue.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)), name)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "scoring.json")))
        self.assertIn(result.report["status"], ("written", "written_unchecked"))

    def test_report_is_auditable(self):
        result = run_fixture(self.out, allow_lint_unavailable=True)
        report = result.report
        self.assertGreaterEqual(report["candidates"], 6)
        self.assertTrue(report["score_table"])
        for row in report["score_table"]:
            self.assertTrue(row["score_reason"])
            self.assertGreaterEqual(row["score"], 0.0)
            self.assertLessEqual(row["score"], 1.0)
        for row in report["items"]:
            self.assertTrue(row["selection_reason"].startswith("rank "))
            self.assertIn("score", row["selection_reason"])
            issue = read_json(os.path.join(self.out, "issue.json"))
            self.assertEqual(
                row["source_url"],
                issue["items"][report["items"].index(row)]["source"]["url"],
            )

    def test_no_item_names_a_person_or_uses_a_banned_lexicon(self):
        result = run_fixture(self.out, allow_lint_unavailable=True)
        self.assertEqual([], result.report["pre_render_screen"]["hits"])
        issue = read_json(os.path.join(self.out, "issue.json"))
        self.assertEqual([], sup.guard().fail_hits(issue["issue"]["subject"]))
        for item in issue["items"]:
            self.assertEqual([], sup.guard().fail_hits(item["title"]))
            self.assertEqual([], sup.guard().fail_hits(item["commentary"]))

    def test_disclosure_is_byte_identical_in_md_and_html(self):
        run_fixture(self.out, allow_lint_unavailable=True)
        canonical = sup.policy().disclosure
        md = read(os.path.join(self.out, "issue.md"))
        html = read(os.path.join(self.out, "issue.html"))
        self.assertEqual(canonical, md.rstrip("\n").split("\n\n---\n\n")[-1].strip())
        from nmb.render import html_disclosure_text

        self.assertEqual(canonical, html_disclosure_text(html))

    def test_every_item_carries_url_and_retrieval_date_in_every_artefact(self):
        run_fixture(self.out, allow_lint_unavailable=True)
        issue = read_json(os.path.join(self.out, "issue.json"))
        md = read(os.path.join(self.out, "issue.md"))
        html = read(os.path.join(self.out, "issue.html"))
        self.assertTrue(issue["items"])
        for item in issue["items"]:
            url = item["source"]["url"]
            retrieved = item["source"]["retrieved_date"]
            self.assertIn(f"Source: {url} (retrieved {retrieved})", md)
            self.assertIn(f'href="{url}"', html)
            self.assertIn(f">{url}</a> (retrieved {retrieved})", html)
            self.assertTrue(item["source"]["excerpt"].strip())

    def test_counts_agree_across_artefacts(self):
        run_fixture(self.out, allow_lint_unavailable=True)
        issue = read_json(os.path.join(self.out, "issue.json"))
        md = read(os.path.join(self.out, "issue.md"))
        html = read(os.path.join(self.out, "issue.html"))
        self.assertEqual(len(issue["items"]), md.count("\n## "))
        self.assertEqual(len(issue["items"]), html.count("data-item-id="))

    def test_agent_drafts_are_used_when_supplied(self):
        payload = {}
        result_preview = run_fixture(
            os.path.join(self.tmp.name, "preview"), dry_run=True
        )
        first = result_preview.report["items"][0]
        payload[first["candidate_id"]] = " ".join(
            [
                "The notice covers a framework agreement for aggregates in Norway.",
                "The record points to the contract documents, which carry the scope and the award criteria.",
                "A supplier that intends to respond needs those documents before the deadline stated in them.",
                "For a procurement manager the dated question is the deadline and the estimated volume.",
                "What to watch: the notice page, where the award decision is recorded.",
            ]
            * 3
        )
        path = os.path.join(self.tmp.name, "drafts.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        result = run_fixture(self.out, drafts_path=path, allow_lint_unavailable=True)
        self.assertEqual(0, result.exit_code, result.report.get("error"))
        origins = {row["candidate_id"]: row["origin"] for row in result.report["items"]}
        self.assertEqual("agent", origins[first["candidate_id"]])


class DryRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "out")
        self.addCleanup(self.tmp.cleanup)

    def test_dry_run_writes_nothing(self):
        result = run_fixture(self.out, dry_run=True)
        self.assertEqual(0, result.exit_code, result.report.get("error"))
        self.assertEqual("dry_run", result.report["status"])
        self.assertFalse(os.path.exists(self.out))
        self.assertFalse(os.path.exists(os.path.join(self.out, "issue.md")))

    def test_dry_run_still_scores_selects_and_drafts(self):
        result = run_fixture(self.out, dry_run=True)
        self.assertTrue(result.report["items"])
        for row in result.report["items"]:
            self.assertGreater(row["words"], 0)
            self.assertTrue(row["score_reason"])
        self.assertEqual("not_run", result.report["lint"]["status"])


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "out")
        self.addCleanup(self.tmp.cleanup)

    def test_gate_failure_blocks_the_build(self):
        with sup.stub_lint([sup.StubViolation(rule_id="R-05", severity="fail")]):
            result = run_fixture(self.out)
        self.assertEqual(1, result.exit_code)
        self.assertEqual("rejected", result.report["status"])
        self.assertFalse(result.report["releasable"])
        self.assertTrue(any("R-05" in row for row in result.report["lint"]["blocking"]))

    def test_warn_only_does_not_block(self):
        with sup.stub_lint([sup.StubViolation(rule_id="R-18", severity="warn")]):
            result = run_fixture(self.out)
        self.assertEqual(0, result.exit_code)
        self.assertEqual("written", result.report["status"])
        self.assertTrue(result.report["lint"]["warnings"])

    def test_green_gate_declares_success(self):
        with sup.stub_lint([]):
            result = run_fixture(self.out)
        self.assertEqual(0, result.exit_code)
        self.assertEqual("written", result.report["status"])
        self.assertTrue(result.report["releasable"])
        self.assertEqual("pass", result.report["lint"]["status"])

    def test_crashing_lint_is_not_a_pass(self):
        with sup.stub_lint(raises=RuntimeError("boom")):
            result = run_fixture(self.out)
        self.assertEqual(2, result.exit_code)
        self.assertFalse(result.report["releasable"])

    def test_missing_lint_module_is_fatal_by_default(self):
        with sup.no_lint_module():
            result = run_fixture(self.out)
        self.assertEqual(2, result.exit_code)
        self.assertFalse(result.report["releasable"])

    def test_missing_lint_module_can_be_waived_explicitly(self):
        with sup.no_lint_module():
            result = run_fixture(self.out, allow_lint_unavailable=True)
        self.assertEqual(0, result.exit_code)
        self.assertEqual("written_unchecked", result.report["status"])
        self.assertFalse(result.report["releasable"])
        self.assertIn("waiver", result.report)

    def test_real_lint_passes_on_the_rendered_issue(self):
        try:
            import nmb.lint  # noqa: F401
        except ImportError:
            self.skipTest("nmb.lint is a separate task and is not present yet")
        result = run_fixture(self.out)
        self.assertEqual(
            0,
            result.exit_code,
            f"lint blocking: {result.report['lint']['blocking']}",
        )
        self.assertTrue(result.report["releasable"])


class InputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "out")
        self.addCleanup(self.tmp.cleanup)

    def test_missing_candidates_file_is_an_input_error(self):
        result = PL.run(candidates_path=os.path.join(self.tmp.name, "nope.json"), out_dir=self.out)
        self.assertEqual(2, result.exit_code)
        self.assertIn("cannot read candidates", result.report["error"])

    def test_malformed_candidates_file_is_an_input_error(self):
        path = os.path.join(self.tmp.name, "bad.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump([{"id": "nmb-1"}], fh)
        result = PL.run(candidates_path=path, out_dir=self.out)
        self.assertEqual(2, result.exit_code)
        self.assertIn("missing fields", result.report["error"])

    def test_bad_issue_date_is_an_input_error(self):
        result = run_fixture(self.out, issue_date="02-12-2026")
        self.assertEqual(2, result.exit_code)
        self.assertIn("issue date", result.report["error"])

    def test_default_issue_date_is_the_wednesday_after_the_week(self):
        candidates = sup.load_candidates()
        self.assertEqual("2026-12-02", PL.default_issue_date(candidates))

    def test_sponsor_block_is_labelled_and_lint_visible(self):
        result = run_fixture(
            self.out, sponsor="Acme AB", sponsor_copy="Graduate programme open.", allow_lint_unavailable=True
        )
        self.assertEqual(0, result.exit_code, result.report.get("error"))
        md = read(os.path.join(self.out, "issue.md"))
        self.assertIn("Sponsored: Acme AB", md)
        issue = read_json(os.path.join(self.out, "issue.json"))
        self.assertEqual("Acme AB", issue["issue"]["sponsor"])


class CliTests(unittest.TestCase):
    def test_cli_dry_run_exit_code(self):
        import contextlib
        import io

        buffer_out, buffer_err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buffer_out), contextlib.redirect_stderr(buffer_err):
            code = PL.main(["--candidates", sup.CANDIDATE_FIXTURE, "--dry-run", "--json"])
        self.assertEqual(0, code)
        self.assertIn("dry_run", buffer_out.getvalue())

    def test_cli_reports_input_error(self):
        import contextlib
        import io

        buffer_err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(buffer_err):
            code = PL.main(["--candidates", "does-not-exist.json", "--dry-run"])
        self.assertEqual(2, code)
        self.assertIn("cannot read candidates", buffer_err.getvalue())


if __name__ == "__main__":
    unittest.main()
