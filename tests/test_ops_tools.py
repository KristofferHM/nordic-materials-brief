"""Tests for the two operational tools the runbook names.

``tools/apply_sponsor.py`` (COI-1: the sponsor slot cannot touch editorial) and
``tools/render_text.py`` (the plain-text part of the send).
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nmb import render  # noqa: E402
from nmb.policy import Policy  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import apply_sponsor  # noqa: E402
import render_text  # noqa: E402


def sample_issue(disclosure: str, *, sponsor=None, sponsor_copy=None) -> dict:
    items = [
        render.build_item(
            item_id=f"2026-12-02-0{n}",
            title=f"Item {n} on materials procurement",
            bucket="PROC",
            commentary=(
                "The notice describes a framework agreement for chemical products. "
                "Bidders must hold a documented quality system and supply from an EEA plant. "
                "Read the notice page for the deadline and the award criteria, because "
                "amendments are recorded against the same reference."
            ),
            url=f"https://ted.europa.eu/en/notice/-/detail/82133{n}-2026",
            publisher="TED",
            published_date="2026-11-26",
            retrieved_date="2026-11-30",
            excerpt="Framework agreement for chemical products, notice 821336-2026.",
            score=0.5,
            score_reason="bucket PROC; materials vocabulary",
            candidate_id=f"nmb-test{n}",
            commentary_words=45,
            commentary_origin="template",
        )
        for n in (1, 2)
    ]
    return render.build_issue(
        issue_date="2026-12-02",
        published_at="2026-12-01T06:00:00+01:00",
        disclosure=disclosure,
        items=items,
        edition=1,
        sponsor=sponsor,
        sponsor_copy=sponsor_copy,
    )


class OpsToolCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.disclosure = Policy(None).disclosure

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nmbtools-"))
        self.out = self.tmp
        self.issue_path = self.out / "issue.json"
        self.write_issue(sample_issue(self.disclosure))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_issue(self, issue: dict) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        self.issue_path.write_text(render.render_json(issue), encoding="utf-8", newline="\n")
        (self.out / "issue.md").write_text(render.render_markdown(issue), encoding="utf-8", newline="\n")
        (self.out / "issue.html").write_text(render.render_html(issue), encoding="utf-8", newline="\n")

    def slot(self, payload: dict) -> Path:
        path = self.out / "sponsor_slot.2026-12-02.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def merge(self, slot_path=None):
        return apply_sponsor.merge(
            issue_path=self.issue_path,
            out_dir=self.out,
            slot_path=slot_path or (self.out / "sponsor_slot.2026-12-02.json"),
            docs_dir=None,
        )


class NoSlotTest(OpsToolCase):
    def test_no_slot_file_is_a_no_op(self):
        before = {p.name: p.read_bytes() for p in self.out.glob("issue.*")}
        self.assertEqual(self.merge(), 0)
        after = {p.name: p.read_bytes() for p in self.out.glob("issue.*")}
        self.assertEqual(before, after)
        self.assertFalse((self.out / "sponsor_audit.json").exists())


class SponsorMergeTest(OpsToolCase):
    COPY = "Paid placement. One sponsor per issue. This slot does not affect which items we select or what we say about them."

    def test_green_merge_leaves_items_untouched(self):
        issue = json.loads(self.issue_path.read_text(encoding="utf-8"))
        digest_before = apply_sponsor.items_digest(issue["items"])
        md_before = (self.out / "issue.md").read_text(encoding="utf-8")

        self.assertEqual(self.merge(self.slot({"sponsor": "Nordic Steel Group AB", "copy": self.COPY})), 0)

        md_after = (self.out / "issue.md").read_text(encoding="utf-8")
        merged = json.loads(self.issue_path.read_text(encoding="utf-8"))
        self.assertEqual(apply_sponsor.items_digest(merged["items"]), digest_before)
        self.assertEqual(merged["issue"]["sponsor"], "Nordic Steel Group AB")
        self.assertIn("Sponsored: Nordic Steel Group AB", md_after)
        # Only the masthead changed: everything from item 1 onwards is byte-identical.
        self.assertEqual(md_before[md_before.index("## 01."):], md_after[md_after.index("## 01."):])
        self.assertEqual(md_after.count("Nordic Steel Group AB"), 1)

        audit = json.loads((self.out / "sponsor_audit.json").read_text(encoding="utf-8"))
        self.assertTrue(audit["items_unchanged"])
        self.assertEqual(audit["lint_status"], "pass")
        self.assertTrue((self.out / "issue.frozen.json").exists())

    def test_copy_repeating_the_sponsor_name_is_blocked_by_r14(self):
        code = self.merge(
            self.slot(
                {
                    "sponsor": "Nordic Steel Group AB",
                    "copy": "Paid placement by Nordic Steel Group AB. One sponsor per issue.",
                }
            )
        )
        self.assertEqual(code, 1)
        audit = json.loads((self.out / "sponsor_audit.json").read_text(encoding="utf-8"))
        self.assertTrue(any(row.startswith("R-14") for row in audit["blocking"]), audit["blocking"])

    def test_sponsor_name_inside_an_item_blocks_the_send(self):
        issue = json.loads(self.issue_path.read_text(encoding="utf-8"))
        issue["items"][1]["commentary"] += " Nordic Steel Group AB declined to comment."
        self.write_issue(issue)
        code = self.merge(self.slot({"sponsor": "Nordic Steel Group AB", "copy": self.COPY}))
        self.assertEqual(code, 1)
        audit = json.loads((self.out / "sponsor_audit.json").read_text(encoding="utf-8"))
        self.assertTrue(
            any("inside item" in row for row in audit["blocking"]),
            audit["blocking"],
        )

    def test_copy_cannot_smuggle_a_second_label(self):
        with self.assertRaises(apply_sponsor.SlotError):
            apply_sponsor.load_slot(self.slot({"sponsor": "Acme AB", "copy": "Sponsored: Acme AB"}))

    def test_replacing_an_existing_sponsor_is_refused(self):
        self.write_issue(sample_issue(self.disclosure, sponsor="First AB", sponsor_copy="Paid placement."))
        code = self.merge(self.slot({"sponsor": "Second AB", "copy": "Paid placement."}))
        self.assertEqual(code, 2)

    def test_empty_sponsor_is_refused(self):
        with self.assertRaises(apply_sponsor.SlotError):
            apply_sponsor.load_slot(self.slot({"sponsor": "   ", "copy": "x"}))


class PipelineExcludeTest(unittest.TestCase):
    """``--exclude`` is how the runbook drops a bad item: it must not shrink the issue."""

    FIXTURE = ROOT / "tests" / "fixtures" / "candidates_fixture_2026w48.json"

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nmbexcl-"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_pipeline(self, name: str, **kwargs):
        from nmb import pipeline

        out = self.tmp / name
        result = pipeline.run(
            candidates_path=str(self.FIXTURE),
            out_dir=str(out),
            count=8,
            published_at="2026-12-01T06:00:00+01:00",
            **kwargs,
        )
        return result, out

    def test_excluded_candidate_is_dropped_and_recorded(self):
        first, out = self.run_pipeline("baseline")
        self.assertEqual(first.exit_code, 0, first.report.get("lint"))
        items = json.loads((out / "issue.json").read_text(encoding="utf-8"))["items"]
        self.assertGreaterEqual(len(items), 1)
        victim = items[0]["candidate_id"]

        second, out2 = self.run_pipeline("excluded", exclude=[victim])
        self.assertEqual(second.exit_code, 0, second.report.get("lint"))
        kept = json.loads((out2 / "issue.json").read_text(encoding="utf-8"))["items"]
        self.assertNotIn(victim, [i["candidate_id"] for i in kept])
        self.assertEqual(second.report["excluded_by_operator"], [victim])
        self.assertTrue(
            any(
                row["candidate_id"] == victim and "excluded by operator" in row["reason"]
                for row in second.report["rejected"]
            )
        )

    def test_live_set_refills_after_exclusion(self):
        """The real weekly set has more eligible items than the 8-item count."""
        live = ROOT / "out" / "candidates.json"
        if not live.exists():
            self.skipTest("out/candidates.json not present in this checkout")
        self.FIXTURE = live
        first, out = self.run_pipeline("live-baseline")
        self.assertEqual(first.exit_code, 0)
        items = json.loads((out / "issue.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(len(items), 8)
        victim = items[0]["candidate_id"]
        second, out2 = self.run_pipeline("live-excluded", exclude=[victim])
        self.assertEqual(second.exit_code, 0)
        kept = json.loads((out2 / "issue.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(len(kept), 8, "excluding one item must not shrink the issue")
        self.assertNotIn(victim, [i["candidate_id"] for i in kept])

    def test_unknown_exclusion_is_reported_not_fatal(self):
        result, _ = self.run_pipeline("unknown", exclude=["nmb-not-a-real-id"])
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.report.get("exclude_not_found"), ["nmb-not-a-real-id"])

    def test_same_inputs_reproduce_the_same_items(self):
        first, out = self.run_pipeline("a")
        second, out2 = self.run_pipeline("b")
        a = json.loads((out / "issue.json").read_text(encoding="utf-8"))["items"]
        b = json.loads((out2 / "issue.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(a, b)


class PlainTextTest(OpsToolCase):
    def test_disclosure_and_every_url_survive(self):
        issue = json.loads(self.issue_path.read_text(encoding="utf-8"))
        body = render_text.render_text(issue)
        self.assertEqual(render_text.check(issue, body), [])
        self.assertEqual(body.count(self.disclosure), 1)
        for item in issue["items"]:
            self.assertIn(item["source"]["url"], body)
            self.assertIn(f"{item['id'].rsplit('-', 1)[-1]}. {item['title']}", body)
        self.assertNotIn("Sponsored:", body)

    def test_sponsored_issue_carries_the_label(self):
        issue = sample_issue(
            self.disclosure,
            sponsor="Nordic Steel Group AB",
            sponsor_copy="Paid placement. One sponsor per issue.",
        )
        body = render_text.render_text(issue)
        self.assertEqual(render_text.check(issue, body), [])
        self.assertTrue(body.startswith("NORDIC MATERIALS BRIEF - 2026-12-02"))
        self.assertIn("Sponsored: Nordic Steel Group AB", body)

    def test_missing_disclosure_is_reported(self):
        issue = json.loads(self.issue_path.read_text(encoding="utf-8"))
        body = render_text.render_text(issue).replace(self.disclosure, "")
        problems = render_text.check(issue, body)
        self.assertTrue(any("disclosure" in p for p in problems), problems)

    def test_missing_url_is_reported(self):
        issue = json.loads(self.issue_path.read_text(encoding="utf-8"))
        body = render_text.render_text(issue).replace(issue["items"][0]["source"]["url"], "")
        problems = render_text.check(issue, body)
        self.assertTrue(any("source URL missing" in p for p in problems), problems)

    def test_cli_writes_the_file(self):
        target = self.out / "issue.txt"
        code = render_text.main(["--issue", str(self.issue_path), "--out", str(target)])
        self.assertEqual(code, 0)
        self.assertIn(self.disclosure, target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
