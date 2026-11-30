"""The materials scope gate: no off-sector tender reaches an issue.

Every negative vector here is a notice that actually appeared in the live
2026-W49 TED set and was selected before the gate existed. Each positive is a
notice the gate must keep. The vectors are expressed through
``relevance.has_materials_signal`` and, for the bucket exemption, through
``score.eligibility_problems``, so a change to either path is covered.
"""

import unittest

from nmb import relevance as R
from nmb import score as S
from tests import pipeline_support as sup


class SignalTests(unittest.TestCase):
    def test_aggregates_category_is_the_material(self):
        ok, why = R.has_materials_signal(
            "Sweden - Gravel, sand, crushed stone and aggregates - Ramavtal for krossprodukter",
            "Gravel, sand, crushed stone and aggregates",
        )
        self.assertTrue(ok, why)

    def test_nordic_compound_is_read_as_the_material(self):
        # "Bromssand" is sand. Nordic compounds put the stem in front, not behind.
        ok, why = R.has_materials_signal(
            "Sweden - Construction structures and materials - Bromssand till sparvagnar",
            "Construction structures and materials; auxiliary products to construction",
        )
        self.assertTrue(ok, why)

    def test_materials_word_in_a_generic_sector_category_is_enough(self):
        ok, why = R.has_materials_signal(
            "Sweden - Construction structures and materials - Supply of concrete elements",
            "Construction structures and materials; auxiliary products to construction",
        )
        self.assertTrue(ok, why)

    def test_pet_is_not_petroleum(self):
        # The scorer's prefix matcher reads "pet" out of "Petroleum"; the gate must not.
        ok, why = R.has_materials_signal(
            "Denmark - Petroleum products, fuel, electricity - Marine gas oil for ferries",
            "Petroleum products, fuel, electricity and other sources of energy",
        )
        self.assertFalse(ok, why)

    def test_sand_inside_a_place_name_is_not_sand(self):
        ok, why = R.has_materials_signal(
            "Sweden - Litter collection services - Sandviken municipality",
            "Refuse collection services",
        )
        self.assertFalse(ok, why)

    def test_door_lock_cylinders_are_out(self):
        ok, why = R.has_materials_signal(
            "Finland - Construction structures and materials - Opinportti school lock cylinders",
            "Construction structures and materials; auxiliary products to construction (except electric apparatus)",
        )
        self.assertFalse(ok, why)

    def test_dental_instruments_are_out_even_in_stainless_steel(self):
        ok, why = R.has_materials_signal(
            "Norway - Dental and subspecialty instruments and devices - stainless steel instruments",
            "Dental and subspecialty instruments and devices",
        )
        self.assertFalse(ok, why)

    def test_a_parenthetical_exclusion_is_not_a_material(self):
        # "(excl. glasses)" is an exclusion, not a glass purchase.
        ok, why = R.has_materials_signal(
            "Denmark - Laboratory, optical and precision equipments (excl. glasses) - microscope stands",
            "Laboratory, optical and precision equipments (excl. glasses)",
        )
        self.assertFalse(ok, why)

    def test_container_adapters_are_out(self):
        ok, why = R.has_materials_signal(
            "Finland - Transport equipment and auxiliary products to transportation - Container adapters",
            "Transport equipment and auxiliary products to transportation",
        )
        self.assertFalse(ok, why)

    def test_item_without_category_needs_the_text_to_carry_it(self):
        ok, _ = R.has_materials_signal("New anode line commissioned at a Norwegian smelter", "")
        self.assertTrue(ok)
        ok, _ = R.has_materials_signal("Quarterly results presentation published", "")
        self.assertFalse(ok)

    def test_every_decision_carries_a_reason(self):
        for text, cpv in (
            ("Sweden - Gravel, sand - supply", "Gravel, sand, crushed stone and aggregates"),
            ("Denmark - Marine gas oil", "Petroleum products, fuel"),
        ):
            ok, why = R.has_materials_signal(text, cpv)
            self.assertIsInstance(ok, bool)
            self.assertTrue(why.strip())


class EligibilityTests(unittest.TestCase):
    def test_off_sector_procurement_is_ineligible(self):
        row = sup.make_candidate(
            title="Finland - Construction structures and materials - School lock cylinders",
            summary_raw="Pielaveden kunta pyytaa tarjousta lukkopesien toimituksesta ja asennuksesta.",
        )
        scored = S.score_candidate(row, issue_date=sup.ISSUE_DATE, policy=sup.policy(), guard=sup.guard())
        self.assertTrue(scored.problems)
        self.assertIn("no materials signal", " ".join(scored.problems))

    def test_regulation_is_exempt_from_the_scope_test(self):
        row = sup.make_candidate(
            title="EU - Commission Regulation amending Annex XVII to REACH",
            summary_raw="The act amends entry 27 of Annex XVII on the restriction of substances.",
            category_hint="regulation",
        )
        scored = S.score_candidate(row, issue_date=sup.ISSUE_DATE, policy=sup.policy(), guard=sup.guard())
        self.assertFalse([p for p in scored.problems if "no materials signal" in p])

    def test_funding_is_exempt_from_the_scope_test(self):
        row = sup.make_candidate(
            title="EU - Innovation Fund call for proposals",
            summary_raw="The programme invites proposals from consortia for a call opening this week.",
            category_hint="funding",
        )
        scored = S.score_candidate(row, issue_date=sup.ISSUE_DATE, policy=sup.policy(), guard=sup.guard())
        self.assertFalse([p for p in scored.problems if "no materials signal" in p])

    def test_a_high_score_cannot_promote_an_out_of_scope_row(self):
        row = sup.make_candidate(
            title="Norway - Dental and subspecialty instruments and devices - stainless steel instruments",
            summary_raw="The contract covers stainless steel dental instruments with an estimated value of NOK 9,000,000.",
        )
        scored = S.score_candidate(row, issue_date=sup.ISSUE_DATE, policy=sup.policy(), guard=sup.guard())
        self.assertGreater(scored.score, 0.0)
        self.assertFalse(scored.eligible)


if __name__ == "__main__":
    unittest.main()
