"""The advisory screen and the blocking gate must read the same specification.

``nmb.guard`` screens candidates before render; ``nmb.lint`` fails the build after.
If the two disagree, one of two bad things happens: the pipeline emits an issue that
is guaranteed to fail, or it silently drops a notice the gate would have accepted.

The normative prose vectors in ``docs/lint-rules.md`` section 6 are the shared
definition. This module runs every one of them through the advisory screen and
asserts the same expectation the lint conformance suite asserts, so a change to
either detector that is not also made to the other fails here.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nmb import guard as G
from nmb import policy as P
from tests import pipeline_support as sup

#: Rules the advisory screen implements (guard.SCREEN_RULES is the same tuple).
PROSE_RULES = ("R-01", "R-02", "R-03", "R-04", "R-05", "R-11", "R-17")


def registry() -> dict:
    return sup.policy().registry


class VectorAgreementTests(unittest.TestCase):
    def setUp(self):
        self.registry = registry()
        self.guard = sup.guard()
        self.assertIsNotNone(self.guard, "the screen must load its patterns from the registry")

    def _vectors(self, rule_id: str) -> dict:
        rule = [r for r in self.registry["rules"] if r["id"] == rule_id][0]
        return rule.get("vectors") or {}

    def test_screen_covers_the_rules_it_claims(self):
        self.assertEqual(set(PROSE_RULES), set(G.SCREEN_RULES))

    def test_every_positive_vector_fires_the_rule(self):
        checked = 0
        for rule_id in PROSE_RULES:
            for sentence in self._vectors(rule_id).get("positive") or ():
                hits = self.guard.scan(sentence, (rule_id,))
                self.assertTrue(
                    [h for h in hits if h.rule_id == rule_id],
                    f"{rule_id} positive vector must fire in the screen: {sentence!r}",
                )
                checked += 1
        self.assertGreaterEqual(checked, 40, "the normative vector set should be substantial")

    def test_every_negative_vector_is_silent_for_that_rule(self):
        for rule_id in PROSE_RULES:
            for sentence in self._vectors(rule_id).get("negative") or ():
                hits = [h for h in self.guard.scan(sentence, (rule_id,)) if h.rule_id == rule_id]
                self.assertFalse(hits, f"{rule_id} negative vector must stay silent: {sentence!r} -> {hits}")

    def test_screen_and_gate_split_sentences_identically(self):
        # The splitter used to be a second copy of the same regex in guard.py. It is
        # now delegated; this pins the delegation so it cannot be re-forked.
        samples = [
            "J. Smith told the committee that the file was closed. The act applies.",
            "Imports are listed in Annex I. Importers must register from 2027-01-01.",
            "Anna Lindqvist said the restriction applies from 2027.\r\n\r\nA second paragraph follows.",
            "",
        ]
        from nmb import lint as L

        for text in samples:
            gate = [piece for piece, _ in L.iter_sentences(L.normalise_newlines(text))]
            screen = G.sentences(text)
            self.assertEqual(
                [p.strip() for p in gate if p.strip()],
                screen,
                f"screen and gate disagree on the split of {text!r}",
            )


class ScreenBehaviourTests(unittest.TestCase):
    def test_a_clean_headline_passes_both_ways(self):
        headline = "Sweden - Gravel, sand, crushed stone and aggregates - framework agreement for crushed rock"
        self.assertEqual([], sup.guard().fail_hits(headline))

    def test_the_screen_catches_a_named_person_in_a_headline(self):
        self.assertTrue(sup.guard().fail_hits("Sweden - Anna Lindqvist announced the aggregate framework"))


if __name__ == "__main__":
    unittest.main()
