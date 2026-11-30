"""Scoring: deterministic, bounded, explainable, and conservative about source."""

import unittest

from nmb import candidates as C
from nmb import relevance as R
from nmb import score as S
from tests import pipeline_support as sup


class ScoreTests(unittest.TestCase):
    def test_score_is_bounded_and_explained(self):
        for item in sup.scored_candidates():
            self.assertGreaterEqual(item.score, 0.0)
            self.assertLessEqual(item.score, 1.0)
            self.assertEqual(item.score, round(item.score, 3))
            self.assertTrue(item.score_reason.strip())
            self.assertLessEqual(len(item.score_reason), 240)
            self.assertIn(item.bucket, sup.policy().bucket_codes)

    def test_scoring_is_deterministic(self):
        first = [(s.candidate["id"], s.score, s.score_reason) for s in sup.scored_candidates()]
        second = [(s.candidate["id"], s.score, s.score_reason) for s in sup.scored_candidates()]
        self.assertEqual(first, second)

    def test_materials_notice_outranks_office_cleaning(self):
        by_id = {s.candidate["id"]: s for s in sup.scored_candidates()}
        materials = by_id["nmb-0000000000000001"]  # aggregates framework, NOK 8m
        cleaning = by_id["nmb-0000000000000005"]  # office cleaning
        self.assertGreater(materials.score, cleaning.score)
        self.assertIn("materials vocabulary", materials.score_reason)

    def test_reason_names_the_features_it_paid_for(self):
        item = sup.make_scored()
        self.assertIn("sector CPV", item.score_reason)
        self.assertTrue(any("+" in reason for reason in item.reasons))

    def test_bucket_comes_from_the_collector_hint(self):
        for slug, code in (
            ("procurement", "PROC"),
            ("regulation", "REG"),
            ("capacity_investment", "CAPEX"),
            ("funding", "FUND"),
            ("standards", "STD"),
            ("market_structure", "STRUCT"),
        ):
            item = sup.make_scored(category_hint=slug)
            self.assertEqual(code, item.bucket)

    def test_value_and_recency_contribute(self):
        rich = sup.make_scored(summary_raw="Framework agreement. The estimated value is NOK 12,000,000.")
        thin = sup.make_scored(summary_raw="Framework agreement for concrete elements.")
        self.assertGreater(rich.score, thin.score)


class EligibilityTests(unittest.TestCase):
    def problems(self, **overrides):
        item = sup.make_scored(**overrides)
        return list(item.problems)

    def test_clean_candidate_is_eligible(self):
        self.assertEqual([], self.problems())

    def test_aggregator_source_is_rejected(self):
        problems = self.problems(source_url="https://www.linkedin.com/posts/aggregate-framework")
        self.assertTrue(any("aggregator" in p for p in problems), problems)

    def test_missing_retrieval_date_is_rejected(self):
        problems = self.problems(retrieved_at="")
        self.assertTrue(any("retrieval date" in p for p in problems), problems)

    def test_retrieval_after_issue_date_is_rejected(self):
        problems = self.problems(retrieved_at="2026-12-09T10:00:00Z")
        self.assertTrue(any("after the issue date" in p for p in problems), problems)

    def test_unusable_publication_date_is_rejected(self):
        problems = self.problems(published_date="last Tuesday")
        self.assertTrue(any("publication date" in p for p in problems), problems)

    def test_bad_url_scheme_is_rejected(self):
        problems = self.problems(source_url="ftp://ted.europa.eu/en/notice/-/detail/1-2026")
        self.assertTrue(any("source URL" in p for p in problems), problems)

    def test_person_in_source_title_is_rejected(self):
        problems = self.problems(
            title="Finland \u2013 Specialised chemical products \u2013 Coating procurement for steel structures by Dr Ingrid Almgren"
        )
        self.assertTrue(any("R-01" in p for p in problems), problems)

    def test_superlative_in_source_title_is_rejected(self):
        problems = self.problems(
            title="Sweden \u2013 Specialised chemical products \u2013 World-class coating system for steel structures and concrete"
        )
        self.assertTrue(any("R-05" in p for p in problems), problems)


class RelevanceModelTests(unittest.TestCase):
    def test_cpv_classification(self):
        self.assertEqual("industry", R.cpv_class("Construction materials and associated items")[0])
        self.assertEqual("service", R.cpv_class("Cleaning services")[0])
        self.assertEqual("other", R.cpv_class("Musical instruments")[0])

    def test_value_magnitude_reads_nordic_amounts(self):
        self.assertEqual(8000000.0, R.value_magnitude("value of NOK 8,000,000 excluding VAT"))
        self.assertGreaterEqual(R.value_magnitude("budget EUR 3 500 000 over the term"), 3500000.0)
        self.assertEqual(0.0, R.value_magnitude("no amounts here"))

    def test_english_detector_rejects_nordic_prose(self):
        danish = "Udbuddet vedr\u00f8rer indk\u00f8b af kemikalier til vandbehandling i kommunens sv\u00f8mmeanl\u00e6g."
        english = "The contract covers the supply of steel reinforcement bars and mesh for public works."
        self.assertLess(R.english_score(danish), 0.35)
        self.assertGreaterEqual(R.english_score(english), 0.35)


class TitleAnatomyTests(unittest.TestCase):
    def test_parse_title_splits_three_parts(self):
        country, cpv, subject = C.parse_title(
            "Norway \u2013 Gravel, sand, crushed stone and aggregates \u2013 Framework agreement for aggregates"
        )
        self.assertEqual("Norway", country)
        self.assertEqual("Gravel, sand, crushed stone and aggregates", cpv)
        self.assertEqual("Framework agreement for aggregates", subject)

    def test_notice_ref(self):
        self.assertEqual("821336-2026", C.notice_ref("https://ted.europa.eu/en/notice/-/detail/821336-2026"))
        self.assertEqual("", C.notice_ref("https://echa.europa.eu/candidate-list-table"))

    def test_headline_is_ascii_hyphen_and_ref_aware(self):
        cand = sup.make_candidate()
        self.assertEqual(
            "Sweden - Construction materials and associated items: Supply of concrete elements for a bridge",
            C.headline(cand),
        )
        nordic = sup.make_candidate(
            country="DK",
            title="Denmark \u2013 Chemical products \u2013 Indk\u00f8b af kemikalier til vandbehandling",
        )
        self.assertEqual("Denmark - Chemical products (notice 999001-2026)", C.headline(nordic))

    def test_excerpt_carries_ref_date_and_summary(self):
        excerpt = C.source_excerpt(sup.make_candidate())
        self.assertIn("999001-2026", excerpt)
        self.assertIn("2026-11-25", excerpt)
        self.assertIn("precast concrete elements", excerpt)
        self.assertLessEqual(len(excerpt), 1200)

    def test_excerpt_falls_back_to_the_title_without_a_summary(self):
        excerpt = C.source_excerpt(sup.make_candidate(summary_raw=""))
        self.assertIn("Supply of concrete elements for a bridge", excerpt)


if __name__ == "__main__":
    unittest.main()
