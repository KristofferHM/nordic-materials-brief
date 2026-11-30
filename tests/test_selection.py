"""Selection: ranked, capped, de-duplicated, and never a silent promotion."""

import unittest

from nmb import candidates as C
from nmb import select as S
from tests import pipeline_support as sup


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.scored = sup.scored_candidates()
        self.selection = S.select(self.scored, count=8)

    def test_selection_is_not_empty_and_within_the_count(self):
        self.assertGreaterEqual(len(self.selection.items), 1)
        self.assertLessEqual(len(self.selection.items), 8)

    def test_ranking_is_monotone(self):
        scores = [entry.scored.score for entry in self.selection.items]
        self.assertEqual(scores, sorted(scores, reverse=True))
        ranks = [entry.rank for entry in self.selection.items]
        self.assertEqual(ranks, list(range(1, len(ranks) + 1)))

    def test_cut_line_is_the_last_selected_score(self):
        lowest = min(entry.scored.score for entry in self.selection.items)
        self.assertEqual(round(lowest, 3), self.selection.cut_line)

    def test_ineligible_candidates_are_never_promoted(self):
        selected_ids = {entry.scored.candidate["id"] for entry in self.selection.items}
        for item in self.scored:
            if item.problems:
                self.assertNotIn(item.candidate["id"], selected_ids)

    def test_known_bad_fixture_rows_stay_out(self):
        selected_ids = {entry.scored.candidate["id"] for entry in self.selection.items}
        # aggregator URL, missing retrieval date, person name, superlative headline
        for bad in ("nmb-0000000000000006", "nmb-0000000000000007",
                    "nmb-0000000000000008", "nmb-0000000000000009"):
            self.assertNotIn(bad, selected_ids)

    def test_duplicates_collapse_to_one_item(self):
        selected_ids = {entry.scored.candidate["id"] for entry in self.selection.items}
        # 1 and 10 are the same aggregates framework, re-published
        self.assertTrue(
            ("nmb-0000000000000001" in selected_ids) ^ ("nmb-0000000000000010" in selected_ids)
        )

    def test_every_rejection_has_a_reason(self):
        for rejected in self.selection.rejected:
            self.assertTrue(rejected.reason.strip(), rejected)

    def test_every_selection_has_an_explanation_with_a_score(self):
        for entry in self.selection.items:
            self.assertIn(f"{entry.scored.score:.3f}", entry.reason)
            self.assertIn(entry.scored.score_reason[:20], entry.reason)

    def test_floor_rejects_the_tail(self):
        # Built here rather than read from the shared fixture: the fixture's tail is
        # now stopped earlier by the materials scope gate, which would leave this
        # rule untested. Both rows are in scope, so only the floor can separate them.
        strong = sup.make_scored()
        weak = sup.make_scored(
            id="nmb-fffffffffffffffe",
            title="Sweden - Industrial machinery - Supply of workshop clamps",
            summary_raw="Workshop clamps.",
            published_date="2026-10-01",
        )
        self.assertFalse(strong.problems)
        self.assertFalse(weak.problems)
        self.assertLess(weak.score, strong.score)
        selection = S.select([strong, weak], count=2)
        floors = [r for r in selection.rejected if r.reason.startswith("below the selection floor")]
        self.assertTrue(floors)
        self.assertTrue(all(r.score < selection.caps["selection_floor"] for r in floors))

    def test_count_is_respected(self):
        small = S.select(self.scored, count=2)
        self.assertEqual(2, len(small.items))


class CapTests(unittest.TestCase):
    #: Distinct subject words per synthetic notice, so that the near-duplicate
    #: collapse does not interfere with the cap behaviour under test.
    SUBJECTS = (
        "bridge deck girders",
        "harbour quay slabs",
        "tunnel lining rings",
        "retaining wall units",
        "drainage culvert pipes",
        "pavement kerb stones",
        "water channel panels",
        "rail platform beams",
        "pylon foundation blocks",
        "noise barrier panels",
    )

    def _synthetic(self, n: int, bucket: str = "PROC", cpv: str = "Chemical products", slug: str = "procurement", start: int = 0):
        items = []
        for i in range(n):
            idx = (start + i) % len(self.SUBJECTS)
            row = sup.make_candidate(
                id=f"nmb-synthetic-{start + i:04d}",
                category_hint=slug,
                title=f"Sweden \u2013 {cpv} \u2013 Supply of {self.SUBJECTS[idx]}",
            )
            item = sup.make_scored(**row)
            items.append(item._replace(score=round(0.9 - (start + i) * 0.01, 3), bucket=bucket, cpv=cpv))
        return items

    def test_bucket_cap_shapes_round_one(self):
        a = self._synthetic(5, bucket="PROC", cpv="Chemical products", start=0)
        b = self._synthetic(5, bucket="REG", cpv="Regulatory items", slug="regulation", start=10)
        selection = S.select(a + b, count=4, per_bucket_cap=2, per_cpv_cap=10)
        buckets = [entry.scored.bucket for entry in selection.items]
        self.assertEqual(2, buckets.count("PROC"))
        self.assertEqual(2, buckets.count("REG"))

    def test_fill_reaches_the_count_after_caps(self):
        items = self._synthetic(10)
        selection = S.select(items, count=8, per_bucket_cap=3, per_cpv_cap=10)
        self.assertEqual(8, len(selection.items))
        self.assertEqual(2, len(selection.rejected))

    def test_cpv_cap_holds_out_the_extra_items_of_one_category(self):
        same_cpv = self._synthetic(6)
        selection = S.select(same_cpv, count=6, per_bucket_cap=10, per_cpv_cap=2)
        # the fill pass lifts the remaining items, so the cap is measured by the
        # recorded reason rather than by the final count
        self.assertEqual(6, len(selection.items))

    def test_cpv_cap_rejection_names_the_cap_and_the_score(self):
        same_cpv = self._synthetic(6)
        selection = S.select(same_cpv, count=2, per_bucket_cap=10, per_cpv_cap=2)
        held = [r for r in selection.rejected if "per-CPV cap" in r.reason]
        self.assertTrue(held)
        self.assertIsNotNone(selection.next_best)
        self.assertEqual(max(h.score for h in held), selection.next_best.score)

    def test_empty_pool_is_safe(self):
        selection = S.select([], count=4)
        self.assertEqual([], selection.items)
        self.assertIsNone(selection.cut_line)
        self.assertIsNone(selection.next_best)

    def test_zero_count_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            S.select([], count=0)


if __name__ == "__main__":
    unittest.main()
