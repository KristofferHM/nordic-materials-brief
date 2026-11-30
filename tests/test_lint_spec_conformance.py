"""Conformance between the specification and the code (docs/lint-rules.md sections 6, 9, 10, 12).

Three independent guards:

* the machine registry in the specification and ``nmb/lint_rules.py`` are
  identical field for field (section 10 step 7);
* every normative test vector behaves as declared (positive fires, negative is
  silent) when run through the real engine;
* the standing disclosure exists in exactly one file and is lexically clean
  under the detectors that are scoped away from it (section 9 tests 7 and 8).
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "tools"))

import make_lint_fixtures  # noqa: E402
from nmb import lint  # noqa: E402
from nmb import lint_rules  # noqa: E402

SPEC = REPO_ROOT / "docs" / "lint-rules.md"
POLICY = REPO_ROOT / "docs" / "editorial-policy.md"
DISCLOSURE = make_lint_fixtures.canonical_disclosure(POLICY)
PROSE_KINDS = ("regex_forbidden", "person_name", "company_evaluative")


def fenced_json(text: str, marker: str) -> dict:
    start = text.index(marker)
    fence = text.index("```json", start)
    body = text.index("\n", fence) + 1
    close = text.index("\n```", body)
    return json.loads(text[body:close])


class RegistryMirrorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = SPEC.read_text(encoding="utf-8")
        cls.registry = fenced_json(cls.spec, "\n## 6. Machine-readable registry (normative)\n")

    def test_registry_is_identical_field_for_field(self) -> None:
        self.assertEqual(lint_rules.REGISTRY, self.registry)

    def test_config_defaults_match_section_12(self) -> None:
        self.assertEqual(lint_rules.CONFIG_DEFAULTS, fenced_json(self.spec, "\n## 12. Config defaults\n"))

    def test_rule_catalogue_matches_the_prose_table(self) -> None:
        rows = re.findall(r"^\| (R-\d{2}) \| ([A-Z_]+) \| ([^|]+)\| \*\*?(fail|warn)", self.spec, re.M)
        self.assertEqual(len(rows), len(lint_rules.RULES))
        for rule_id, title, clauses, severity in rows:
            rule = lint_rules.RULE_BY_ID[rule_id]
            self.assertEqual(rule["title"], title)
            self.assertEqual(rule["severity"], severity)
            declared = [chunk.strip() for chunk in clauses.split(",") if chunk.strip()]
            self.assertEqual(rule["clause"], declared, rule_id)

    def test_counts(self) -> None:
        self.assertEqual(len(lint_rules.RULES), 22)
        self.assertEqual(sum(1 for r in lint_rules.RULES if r["severity"] == "fail"), 18)
        self.assertEqual(
            [r["id"] for r in lint_rules.RULES if r["severity"] == "warn"],
            ["R-17", "R-18", "R-19", "R-20"],
        )
        self.assertEqual([r["id"] for r in lint_rules.RULES],
                         ["R-%02d" % index for index in range(1, 23)])

    def test_generated_module_is_not_stale(self) -> None:
        import build_lint_rules

        self.assertEqual(
            (REPO_ROOT / "nmb" / "lint_rules.py").read_text(encoding="utf-8"),
            build_lint_rules.render(SPEC),
            "run python tools/build_lint_rules.py",
        )


class VectorTest(unittest.TestCase):
    """Section 6 vectors, executed through the real detector surface."""

    def lint_sentence(self, sentence: str) -> set[str]:
        model = make_lint_fixtures.clean_model(DISCLOSURE)
        model["items"][0]["commentary"] = sentence
        violations = lint.check_texts(*make_lint_fixtures.artefacts(model, DISCLOSURE))
        return {v.rule_id for v in violations if v.location.startswith("issue.json")}

    def lint_source(self, url=None, retrieved: object = ...) -> set[str]:
        """Lint the clean issue with item 01's citation changed.

        ``...`` keeps the field, ``None`` removes it, a string replaces it.  The
        citation rules read the line the renderers emit, so the R-06..R-09 vectors
        are applied to the source object rather than to commentary text.
        """
        model = make_lint_fixtures.clean_model(DISCLOSURE)
        source = model["items"][0]["source"]
        if url is not None:
            source["url"] = url
        if retrieved is not ...:
            if retrieved is None:
                source.pop("retrieved_date", None)
            else:
                source["retrieved_date"] = retrieved
        violations = lint.check_texts(*make_lint_fixtures.artefacts(model, DISCLOSURE))
        return {v.rule_id for v in violations if v.location.startswith("issue.json")}

    def test_prose_vectors(self) -> None:
        executed = 0
        expected = 0
        for rule in lint_rules.RULES:
            if rule["detector"]["kind"] not in PROSE_KINDS:
                continue
            expected += len(rule["vectors"].get("positive", [])) + len(rule["vectors"].get("negative", []))
            for sentence in rule["vectors"].get("positive", []):
                with self.subTest(rule=rule["id"], vector=sentence, polarity="positive"):
                    executed += 1
                    self.assertIn(rule["id"], self.lint_sentence(sentence),
                                  "%s did not fire on %r" % (rule["id"], sentence))
            for sentence in rule["vectors"].get("negative", []):
                with self.subTest(rule=rule["id"], vector=sentence, polarity="negative"):
                    executed += 1
                    self.assertNotIn(rule["id"], self.lint_sentence(sentence),
                                     "%s fired on %r" % (rule["id"], sentence))
        self.assertEqual(executed, expected)
        self.assertGreaterEqual(executed, 80)

    def test_r06_r09_citation_vectors(self) -> None:
        # section 5 vectors for the citation rules, applied to the source object.
        self.assertIn("R-06", self.lint_source(url=""))
        self.assertIn("R-06", self.lint_source(url=""))
        self.assertNotIn("R-06", self.lint_source(url="https://example.org/notice/123"))
        self.assertNotIn("R-06", self.lint_source(url="ftp://example.org/notice/123"))

        self.assertIn("R-09", self.lint_source(url="ftp://example.org/notice/123"))
        self.assertIn("R-09", self.lint_source(url="https://localhost:8080/notice/123"))
        self.assertIn("R-09", self.lint_source(url="https://bit.ly/3xYzAbC"))
        self.assertNotIn("R-09", self.lint_source(url="https://example.org/notice/123"))
        self.assertNotIn(
            "R-09", self.lint_source(url="https://ted.europa.eu/en/notice/-/detail/123456-2026")
        )
        self.assertNotIn(
            "R-09", self.lint_source(url="https://echa.europa.eu/candidate-list-table")
        )

    def test_r07_r08_vectors(self) -> None:
        self.assertIn("R-07", self.lint_source(retrieved=None))
        self.assertNotIn("R-07", self.lint_source(retrieved="2026-11-30"))
        self.assertNotIn("R-07", self.lint_source(retrieved="last week"))
        self.assertIn("R-08", self.lint_source(retrieved="30 November 2026"))
        self.assertIn("R-08", self.lint_source(retrieved="2026-02-30"))
        self.assertNotIn("R-08", self.lint_source(retrieved="2024-02-29"))

    def test_structural_vectors_are_documented(self) -> None:
        """Structural rules carry prose vectors: each names a rule or is explicit."""
        for rule in lint_rules.RULES:
            if rule["detector"]["kind"] in PROSE_KINDS:
                continue
            vectors = rule["vectors"]
            self.assertIn(vectors.get("kind", "structural"), ("structural",), rule["id"])
            self.assertTrue(vectors["positive"], rule["id"])
            self.assertTrue(vectors["negative"], rule["id"])


class DisclosureTest(unittest.TestCase):
    def test_canonical_counts(self) -> None:
        self.assertEqual(len(DISCLOSURE), 466)
        self.assertEqual(len(DISCLOSURE.split()), 76)
        self.assertTrue(DISCLOSURE.isascii())
        self.assertNotIn("\n", DISCLOSURE)

    def test_disclosure_is_lexically_clean(self) -> None:
        """Acceptance test 7: the scope exclusion is never the only reason it passes."""
        for rule_id in ("R-02", "R-03", "R-05", "R-11", "R-17"):
            for pattern in lint_rules.RULE_BY_ID[rule_id]["detector"]["patterns"]:
                with self.subTest(rule=rule_id, pattern=pattern):
                    self.assertIsNone(re.search(pattern, DISCLOSURE, re.I),
                                      "%s matches the disclosure" % rule_id)
        detector = lint_rules.RULE_BY_ID["R-04"]["detector"]
        self.assertIsNone(re.search(detector["evaluative_pattern"], DISCLOSURE, re.I))

    def test_no_second_copy_of_the_disclosure(self) -> None:
        """Acceptance test 8: the first eight words appear in the policy file only.

        Scope is the source tree - ``nmb/``, ``tools/``, ``docs/``, ``tests/*.py``,
        the README and the config.  Rendered issues (``out/`` and
        ``tests/fixtures/lint/``) legitimately contain the paragraph: that is the
        product's output, not a second definition of the text.
        """
        needle = " ".join(DISCLOSURE.split()[:8])
        skipped = {"out", "fixtures", "__pycache__", ".git"}
        offenders = []
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file():
                continue
            parts = set(path.relative_to(REPO_ROOT).parts)
            if parts & skipped:
                continue
            if path.suffix.lower() not in {".py", ".md", ".json", ".html", ".txt", ".cfg", ".toml"}:
                continue
            if path.name == "editorial-policy.md":
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if needle in text:
                offenders.append(str(path.relative_to(REPO_ROOT)))
        self.assertEqual(offenders, [])

    def test_generator_does_not_embed_the_disclosure(self) -> None:
        source = (REPO_ROOT / "tools" / "make_lint_fixtures.py").read_text(encoding="utf-8")
        self.assertNotIn(" ".join(DISCLOSURE.split()[:8]), source)
        code = (REPO_ROOT / "nmb" / "lint.py").read_text(encoding="utf-8")
        self.assertNotIn(" ".join(DISCLOSURE.split()[:8]), code)


class ScopeExclusionTest(unittest.TestCase):
    def test_footer_is_excluded_from_lexicons(self) -> None:
        """A lexicon term placed in the footer is not a finding; R-13 catches the edit."""
        json_text, md_text, html_text = (
            path.read_text(encoding="utf-8")
            for path in (
                REPO_ROOT / "tests" / "fixtures" / "lint" / "F-00" / name
                for name in ("issue.json", "issue.md", "issue.html")
            )
        )
        amended = DISCLOSURE + " This is the best supplier coverage."
        md = md_text.replace(DISCLOSURE, amended)
        html = html_text.replace(DISCLOSURE, amended)
        model = json.loads(json_text)
        model["issue"]["disclosure"] = amended
        violations = lint.check_texts(json.dumps(model), md, html)
        fired = {v.rule_id for v in violations}
        self.assertEqual(fired, {"R-13"})

    def test_person_in_footer_is_still_caught(self) -> None:
        """R-01 is in the included set: a name may not hide in the footer."""
        json_text, md_text, html_text = (
            path.read_text(encoding="utf-8")
            for path in (
                REPO_ROOT / "tests" / "fixtures" / "lint" / "F-00" / name
                for name in ("issue.json", "issue.md", "issue.html")
            )
        )
        amended = DISCLOSURE.replace(
            "reviewed by the editor before sending.",
            "reviewed by Dr Ingrid Almgren before sending.",
        )
        md = md_text.replace(DISCLOSURE, amended)
        model = json.loads(json_text)
        model["issue"]["disclosure"] = amended
        violations = lint.check_texts(json.dumps(model), md, html_text)
        self.assertIn("R-01", {v.rule_id for v in violations})


class RuleIndependenceTest(unittest.TestCase):
    def test_fail_rules_are_individually_triggerable(self) -> None:
        fixtures = {
            "R-01": "F-01", "R-02": "F-02", "R-03": "F-03", "R-04": "F-04",
            "R-05": "F-05", "R-06": "F-06", "R-07": "F-07", "R-08": "F-08",
            "R-09": "F-09", "R-10": "F-10", "R-11": "F-11", "R-12": "F-12",
            "R-13": "F-13", "R-14": "F-14", "R-15": "F-15", "R-16": "F-16",
            "R-21": "F-17", "R-22": "F-18",
        }
        self.assertEqual(set(fixtures), {r["id"] for r in lint_rules.RULES if r["severity"] == "fail"})
        for rule_id, fixture in fixtures.items():
            with self.subTest(rule=rule_id):
                directory = REPO_ROOT / "tests" / "fixtures" / "lint" / fixture
                violations = lint.check(
                    directory / "issue.json", directory / "issue.md", directory / "issue.html"
                )
                self.assertEqual({v.rule_id for v in violations}, {rule_id})


if __name__ == "__main__":
    unittest.main()
