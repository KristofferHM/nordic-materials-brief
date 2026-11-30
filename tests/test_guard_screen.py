"""The advisory screen: it must agree with the registry it reads."""

import unittest

from nmb.guard import Guard, is_aggregator, sentences, url_problems
from tests import pipeline_support as sup


class PersonNameTests(unittest.TestCase):
    def setUp(self):
        self.guard = sup.guard()

    def assert_fires(self, text):
        hits = [h for h in self.guard.fail_hits(text) if h.rule_id == "R-01"]
        self.assertTrue(hits, f"expected R-01 for: {text}")

    def assert_silent(self, text):
        self.assertEqual([], self.guard.fail_hits(text), f"expected no hit for: {text}")

    def test_title_prefix_fires(self):
        self.assert_fires("Dr Ingrid Almgren said the deadline stands.")
        self.assert_fires("Commissioner Kadri Simson announced the delegated act.")

    def test_initials_fire(self):
        self.assert_fires("J. Smith told the committee that the file was closed.")

    def test_bare_pair_with_cue_fires(self):
        self.assert_fires("Anna Lindqvist said the restriction applies from 2027.")

    def test_institutional_capitalisation_is_silent(self):
        self.assert_silent("The President of the Commission signed the act on 2026-11-19.")
        self.assert_silent("ECHA added two substances to the candidate list.")
        self.assert_silent("Imports are listed in Annex I. Importers must register from 2027-01-01.")
        self.assert_silent("Tenders Electronic Daily published the notice, according to the authority.")
        self.assert_silent("Smart High Tech AB said the plant would expand in Gothenburg.")

    def test_renderer_copy_is_silent(self):
        text = (
            "TED published notice 821336-2026 on 2026-11-26 for specialised chemical products in Norway. "
            "The record names one buying authority and points to the contract documents."
        )
        self.assert_silent(text)


class LexiconTests(unittest.TestCase):
    def setUp(self):
        self.guard = sup.guard()

    def test_comparison_fires(self):
        self.assertTrue(self.guard.fail_hits("The new line outperforms the older process on yield."))

    def test_endorsement_fires(self):
        self.assertTrue(self.guard.fail_hits("This supplier is the go-to partner for the sector."))

    def test_superlative_fires(self):
        self.assertTrue(self.guard.fail_hits("The plant is the largest in the Nordic region."))

    def test_rumour_fires(self):
        self.assertTrue(self.guard.fail_hits("The plant will reportedly close in 2027."))

    def test_company_evaluative_fires(self):
        self.assertTrue(self.guard.fail_hits("Acme AB is struggling with its Gavle line, per the notice."))

    def test_factual_company_sentence_is_silent(self):
        self.assertEqual(
            [],
            self.guard.fail_hits(
                "Acme AB reported a 40 % capacity increase at its Gavle plant, per its 2026-02-03 statement."
            ),
        )

    def test_numeric_restriction_is_silent(self):
        self.assertEqual(
            [],
            self.guard.fail_hits("The restriction applies to articles containing more than 0.1 % of the substance."),
        )

    def test_hype_is_warn_not_fail(self):
        hits = self.guard.scan("The call is a game-changing moment for the region.")
        self.assertTrue(any(h.rule_id == "R-17" for h in hits))
        self.assertEqual([], self.guard.fail_hits("The call is a game-changing moment for the region."))


class UrlTests(unittest.TestCase):
    def setUp(self):
        self.registry = sup.policy().registry

    def test_public_url_passes(self):
        for url in (
            "https://ted.europa.eu/en/notice/-/detail/123456-2026",
            "https://echa.europa.eu/candidate-list-table",
            "https://doffin.no/notice/2026-900013",
        ):
            self.assertEqual([], url_problems(url, self.registry), url)

    def test_bad_scheme_and_hosts_fail(self):
        self.assertTrue(url_problems("ftp://example.org/notice/123", self.registry))
        self.assertTrue(url_problems("https://localhost:8080/notice/123", self.registry))
        self.assertTrue(url_problems("https://bit.ly/abc", self.registry))
        self.assertTrue(url_problems("https://example.org/notice?user=a@b", self.registry))

    def test_aggregator_matching_is_by_registrable_suffix(self):
        self.assertTrue(is_aggregator("https://www.linkedin.com/posts/x", self.registry))
        self.assertTrue(is_aggregator("https://en.wikipedia.org/wiki/CBAM", self.registry))
        self.assertFalse(is_aggregator("https://ted.europa.eu/en/notice/-/detail/1", self.registry))


class SentenceSplitTests(unittest.TestCase):
    def test_paragraphs_and_sentences(self):
        text = "First one. Second one!\n\nThird paragraph here?"
        self.assertEqual(["First one.", "Second one!", "Third paragraph here?"], sentences(text))


class RegistryFidelityTests(unittest.TestCase):
    """The screen must read the registry, not carry its own patterns."""

    def test_guard_uses_registry_patterns(self):
        registry = sup.policy().registry
        guard = Guard(registry)
        r05 = next(r for r in registry["rules"] if r["id"] == "R-05")
        self.assertTrue(guard._regex["R-05"])
        self.assertEqual(len(guard._regex["R-05"]), len(r05["detector"]["patterns"]))

    def test_guard_survives_a_registry_without_the_screen_rules(self):
        stripped = {"rules": [], "stoplists": {}, "aggregator_hosts": []}
        guard = Guard(stripped)
        self.assertEqual([], guard.fail_hits("The plant is the largest in the Nordic region."))


if __name__ == "__main__":
    unittest.main()
