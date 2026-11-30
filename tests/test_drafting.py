"""Drafting: agent copy preferred, template floor, both screened before render."""

import unittest

from nmb import candidates as C
from nmb import draft as D
from tests import pipeline_support as sup

BUCKET_SLUGS = {
    "PROC": "procurement",
    "REG": "regulation",
    "CAPEX": "capacity_investment",
    "FUND": "funding",
    "STD": "standards",
    "STRUCT": "market_structure",
}

ENGLISH_SUMMARY = (
    "The contracting authority is procuring steel reinforcement and heat treatment capacity for a new plant. "
    "The estimated value is SEK 7,500,000 over three years, and commissioning is scheduled for the second quarter "
    "of 2027 according to the notice documents."
)


def bucket_item(bucket: str, **overrides):
    row = sup.make_candidate(
        category_hint=BUCKET_SLUGS[bucket],
        title="Sweden \u2013 Construction materials and associated items \u2013 Supply of steel reinforcement for a plant",
        summary_raw=ENGLISH_SUMMARY,
    )
    row.update(overrides)
    item = sup.make_scored(**row)
    return item._replace(bucket=bucket)


class TemplateDraftTests(unittest.TestCase):
    def test_every_bucket_produces_a_commentary_in_the_length_band(self):
        for bucket in BUCKET_SLUGS:
            draft = D.draft_item(bucket_item(bucket), guard=sup.guard())
            self.assertTrue(
                D.LINT_MIN <= draft.words <= D.LINT_MAX,
                f"{bucket}: {draft.words} words",
            )

    def test_commentary_has_three_parts(self):
        draft = D.draft_item(bucket_item("PROC"), guard=sup.guard())
        paragraphs = [p for p in draft.commentary.split("\n\n") if p.strip()]
        self.assertEqual(3, len(paragraphs))
        self.assertTrue(paragraphs[2].startswith("What to watch:"))

    def test_commentary_is_screen_clean_for_every_bucket(self):
        for bucket in BUCKET_SLUGS:
            draft = D.draft_item(bucket_item(bucket), guard=sup.guard())
            self.assertEqual([], sup.guard().fail_hits(draft.commentary), bucket)

    def test_numbers_are_traceable_to_the_excerpt(self):
        for bucket in BUCKET_SLUGS:
            item = bucket_item(bucket)
            draft = D.draft_item(item, guard=sup.guard())
            self.assertEqual(
                [],
                D.untraceable_numbers(draft.commentary, C.source_excerpt(item.candidate)),
                bucket,
            )

    def test_no_item_names_a_person(self):
        item = bucket_item("PROC")
        draft = D.draft_item(item, guard=sup.guard())
        self.assertNotIn("Dr ", draft.commentary)
        self.assertEqual([], [h for h in sup.guard().scan(draft.commentary) if h.rule_id == "R-01"])

    def test_deterministic(self):
        first = D.draft_item(bucket_item("PROC"), guard=sup.guard())
        second = D.draft_item(bucket_item("PROC"), guard=sup.guard())
        self.assertEqual(first.commentary, second.commentary)

    def test_nordic_summary_is_not_quoted(self):
        item = bucket_item(
            "PROC",
            summary_raw=(
                "Udbuddet vedr\u00f8rer indk\u00f8b af kemikalier til vandbehandling i kommunens sv\u00f8mmeanl\u00e6g. "
                "Leverancen omfatter klor, syre og base samt r\u00e5dgivning om dosering."
            ),
        )
        draft = D.draft_item(item, guard=sup.guard())
        self.assertNotIn("Udbuddet", draft.commentary)
        self.assertNotIn("vandbehandling", draft.commentary)

    def test_empty_summary_still_drafts(self):
        item = bucket_item("PROC", summary_raw="")
        draft = D.draft_item(item, guard=sup.guard())
        self.assertTrue(draft.words > 0)
        self.assertEqual([], sup.guard().fail_hits(draft.commentary))


class AgentDraftTests(unittest.TestCase):
    def test_agent_draft_is_used_when_it_passes(self):
        item = bucket_item("PROC")
        text = (
            "The contract notice covers the supply of steel reinforcement for a plant in Sweden. "
            "The estimated value is SEK 7,500,000 over three years, per the notice. "
            "A supplier that intends to respond needs the contract documents, because the qualification "
            "requirements and the price schedule are set there. Deliveries are called off against the "
            "contractor's schedule, so the production plan matters more than the headline value. "
            "For a procurement manager the dated question is the deadline for tenders, which the notice "
            "documents state. What to watch: the notice page, where the award decision is recorded."
        )
        draft = D.draft_item(item, guard=sup.guard(), drafts={item.candidate["id"]: text})
        self.assertEqual("agent", draft.origin)
        self.assertEqual(text.strip(), draft.commentary)

    def test_person_name_in_an_agent_draft_falls_back(self):
        item = bucket_item("PROC")
        text = "Dr Ingrid Almgren said the notice would be amended. " + "Filler sentence about the notice. " * 30
        draft = D.draft_item(item, guard=sup.guard(), drafts={item.candidate["id"]: text})
        self.assertEqual("template", draft.origin)
        self.assertEqual([], sup.guard().fail_hits(draft.commentary))
        self.assertTrue(any("R-01" in note for note in draft.notes))

    def test_untraceable_number_is_removed_from_an_agent_draft(self):
        item = bucket_item("PROC")
        text = (
            "The contract notice covers steel reinforcement for a plant in Sweden. "
            "The programme is worth 999,999,999 SEK, per the notice. "
            "A supplier that intends to respond needs the contract documents before the deadline. "
        )
        draft = D.draft_item(item, guard=sup.guard(), drafts={item.candidate["id"]: text})
        self.assertNotIn("999,999,999", draft.commentary)

    def test_load_drafts_accepts_objects_arrays_and_item_maps(self):
        import json
        import os
        import tempfile

        payloads = {
            "map": {"a": "one"},
            "items": {"items": {"a": "one"}},
            "array": [{"id": "a", "commentary": "one"}],
        }
        for name, payload in payloads.items():
            handle, path = tempfile.mkstemp(suffix=".json")
            os.close(handle)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            self.addCleanup(os.unlink, path)
            self.assertEqual({"a": "one"}, D.load_drafts(path), name)

    def test_load_drafts_rejects_garbage(self):
        import os
        import tempfile

        handle, path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("[1, 2, 3]")
        self.addCleanup(os.unlink, path)
        with self.assertRaises(ValueError):
            D.load_drafts(path)

    def test_validate_drafts_reports_unselected_ids(self):
        item = bucket_item("PROC")
        notes = D.validate_drafts({"nmb-not-selected": "text"}, items=[item], guard=sup.guard())
        self.assertTrue(any("not selected" in n for n in notes))


class TraceabilityHelperTests(unittest.TestCase):
    def test_untraceable_numbers_ignores_numbers_present_in_the_excerpt(self):
        self.assertEqual([], D.untraceable_numbers("value NOK 8,000,000 in 2026", "value NOK 8,000,000 in 2026"))

    def test_untraceable_numbers_flags_a_new_number(self):
        self.assertEqual(["42"], D.untraceable_numbers("there are 42 items", "no numbers here"))


if __name__ == "__main__":
    unittest.main()
