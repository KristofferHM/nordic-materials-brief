"""Taxonomy contract: the six editorial buckets stay stable for downstream code."""

import unittest

from nmb import taxonomy


class TaxonomyTests(unittest.TestCase):
    def test_exactly_six_buckets(self):
        self.assertEqual(len(taxonomy.BUCKETS), 6)
        self.assertEqual(
            set(taxonomy.BUCKET_IDS),
            {
                "regulation",
                "procurement",
                "capacity_investment",
                "funding",
                "standards",
                "market_structure",
            },
        )

    def test_every_bucket_has_a_definition(self):
        for bucket, definition in taxonomy.BUCKETS.items():
            self.assertTrue(definition.strip(), bucket)
            self.assertTrue(taxonomy.is_valid_bucket(bucket))

    def test_echa_is_always_regulation(self):
        self.assertEqual(taxonomy.classify("Newsroom", source="echa"), "regulation")
        self.assertEqual(taxonomy.classify("", source="echa"), "regulation")

    def test_procurement_is_the_default_for_procurement_feeds(self):
        self.assertEqual(
            taxonomy.classify("Supply of steel beams", source="ted"), "procurement"
        )

    def test_standard_revision_detected(self):
        self.assertEqual(
            taxonomy.classify("Draft EN ISO 6892 revision out for comment", source="ted"),
            "standards",
        )

    def test_funding_detected(self):
        self.assertEqual(
            taxonomy.classify("Call for proposals: innovation fund for battery materials"),
            "funding",
        )

    def test_capacity_investment_detected(self):
        self.assertEqual(
            taxonomy.classify("New plant for cathode active material in Vasteras"),
            "capacity_investment",
        )

    def test_market_structure_detected(self):
        self.assertEqual(
            taxonomy.classify("Merger cleared between two Nordic steel distributors"),
            "market_structure",
        )

    def test_unknown_source_falls_back_to_procurement(self):
        self.assertEqual(taxonomy.classify("Anything at all", source="unknown"), "procurement")
        self.assertEqual(taxonomy.classify("", source="unknown"), "procurement")


if __name__ == "__main__":
    unittest.main()
