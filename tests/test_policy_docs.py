"""Policy loading: the disclosure has one home and the registry has one shape."""

import os
import tempfile
import unittest

from nmb import policy as P
from tests import pipeline_support as sup


class DisclosureTests(unittest.TestCase):
    def test_counts_match_the_specification(self):
        text = sup.policy().disclosure
        self.assertEqual(len(text), P.DISCLOSURE_CHARS)
        self.assertEqual(len(text.split()), P.DISCLOSURE_WORDS)

    def test_single_line_ascii_no_markup(self):
        text = sup.policy().disclosure
        self.assertNotIn("\n", text)
        text.encode("ascii")  # raises if not ASCII
        for marker in ("<", ">", "*", "_", "`", "&"):
            self.assertNotIn(marker, text)

    def _write_policy(self, body: str) -> str:
        handle, path = tempfile.mkstemp(suffix=".md")
        os.close(handle)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        self.addCleanup(os.unlink, path)
        return path

    def test_missing_markers_are_an_error(self):
        path = self._write_policy("no markers here\n")
        with self.assertRaises(P.PolicyError):
            P.load_disclosure(path)

    def test_duplicate_markers_are_an_error(self):
        body = f"{P.BEGIN_MARKER}\ntext\n{P.END_MARKER}\n{P.BEGIN_MARKER}\ntext again\n{P.END_MARKER}\n"
        path = self._write_policy(body)
        with self.assertRaises(P.PolicyError):
            P.load_disclosure(path)

    def test_altered_word_count_is_an_error(self):
        body = f"{P.BEGIN_MARKER}\nThis briefing is published by an editor.\n{P.END_MARKER}\n"
        path = self._write_policy(body)
        with self.assertRaises(P.PolicyError):
            P.load_disclosure(path)

    def test_multi_line_block_is_an_error(self):
        canonical = sup.policy().disclosure
        half = canonical[:100]
        body = f"{P.BEGIN_MARKER}\n{half}\n{canonical[100:]}\n{P.END_MARKER}\n"
        path = self._write_policy(body)
        with self.assertRaises(P.PolicyError):
            P.load_disclosure(path)


class RegistryTests(unittest.TestCase):
    def test_registry_shape(self):
        registry = sup.policy().registry
        self.assertEqual(len(registry["rules"]), 22)
        severities = [r["severity"] for r in registry["rules"]]
        self.assertEqual(severities.count("fail"), 18)
        self.assertEqual(severities.count("warn"), 4)

    def test_bucket_enum_comes_from_the_registry(self):
        self.assertEqual(tuple(sup.policy().bucket_codes), ("REG", "PROC", "CAPEX", "FUND", "STD", "STRUCT"))

    def test_slug_mapping_covers_the_six_collector_slugs(self):
        self.assertEqual(set(P.SLUG_TO_BUCKET.values()), set(sup.policy().bucket_codes))
        for slug, code in P.SLUG_TO_BUCKET.items():
            self.assertEqual(P.bucket_for_slug(slug), code)

    def test_unknown_slugs_fall_back_to_a_valid_bucket(self):
        self.assertIn(P.bucket_for_slug("something_new"), sup.policy().bucket_codes)
        self.assertIn(P.bucket_for_slug(""), sup.policy().bucket_codes)

    def test_docs_resolution_is_explicit_about_failure(self):
        with self.assertRaises(P.PolicyError):
            P.resolve_docs_dir(os.path.join(tempfile.gettempdir(), "definitely-not-a-docs-dir"))


if __name__ == "__main__":
    unittest.main()
