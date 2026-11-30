"""Behavioural tests for the pre-send lint (docs/lint-rules.md sections 2, 8, 9).

Every test here runs against the committed fixtures in tests/fixtures/lint, or
against artefacts built in memory from the same model, so a change to the
engine cannot quietly weaken a conformance check.
"""

from __future__ import annotations

import io
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "tools"))

import make_lint_fixtures  # noqa: E402
from nmb import lint  # noqa: E402
from nmb.lint_rules import RULE_BY_ID, RULES  # noqa: E402

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "lint"
POLICY = REPO_ROOT / "docs" / "editorial-policy.md"
DISCLOSURE = make_lint_fixtures.canonical_disclosure(POLICY)

# docs/lint-rules.md section 9, restated independently of the generator.
EXPECTED = {
    "F-00": (0, set()),
    "F-01": (1, {"R-01"}),
    "F-02": (1, {"R-02"}),
    "F-03": (1, {"R-03"}),
    "F-04": (1, {"R-04"}),
    "F-05": (1, {"R-05"}),
    "F-06": (1, {"R-06"}),
    "F-07": (1, {"R-07"}),
    "F-08": (1, {"R-08"}),
    "F-09": (1, {"R-09"}),
    "F-10": (1, {"R-10"}),
    "F-11": (1, {"R-11"}),
    "F-12": (1, {"R-12"}),
    "F-13": (1, {"R-13"}),
    "F-14": (1, {"R-14"}),
    "F-15": (1, {"R-15"}),
    "F-16": (1, {"R-16"}),
    "F-17": (1, {"R-21"}),
    "F-18": (1, {"R-22"}),
    "F-19": (0, {"R-17"}),
    "F-20": (0, {"R-18"}),
    "F-21": (0, {"R-19"}),
    "F-22": (0, {"R-20"}),
    "S-00": (0, set()),
}

FAIL_RULES = [rule["id"] for rule in RULES if rule["severity"] == "fail"]
WARN_RULES = [rule["id"] for rule in RULES if rule["severity"] == "warn"]
LOCATION = re.compile(r"^(issue\.(json|md|html)):(doc|lead|footer|meta|issue|item:\S+)@(\d+)$")
SUMMARY = re.compile(r"^SUMMARY fail=(\d+) warn=(\d+) artefacts=(\d+) rules=(\d+) exit=(\d+)$")


def fixture_paths(name: str) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    directory = FIXTURES / name
    return directory / "issue.json", directory / "issue.md", directory / "issue.html"


def run_cli(*paths: str | pathlib.Path, extra: list[str] | None = None) -> tuple[int, str, str]:
    """Run the CLI in a subprocess and return (exit, stderr, stdout)."""
    argv = [sys.executable, "-m", "nmb.lint", *[str(path) for path in paths], *(extra or [])]
    proc = subprocess.run(argv, cwd=str(REPO_ROOT), capture_output=True, text=True)
    return proc.returncode, proc.stderr, proc.stdout


def violation_lines(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if line and not line.startswith("SUMMARY")]


def rule_ids(stderr: str) -> set[str]:
    return {line.split(" ", 1)[0] for line in violation_lines(stderr)}


def model_with_sentence(sentence: str) -> dict:
    model = make_lint_fixtures.clean_model(DISCLOSURE)
    model["items"][0]["commentary"] = sentence
    return model


class CleanFixtureTest(unittest.TestCase):
    def test_clean_fixture_is_silent(self) -> None:
        exit_code, stderr, _ = run_cli(*fixture_paths("F-00"))
        self.assertEqual(exit_code, 0, stderr)
        self.assertEqual(violation_lines(stderr), [])
        self.assertIn("SUMMARY fail=0 warn=0 artefacts=3 rules=22 exit=0", stderr)

    def test_clean_sponsored_fixture_is_silent(self) -> None:
        exit_code, stderr, _ = run_cli(*fixture_paths("S-00"))
        self.assertEqual(exit_code, 0, stderr)
        self.assertEqual(violation_lines(stderr), [])

    def test_in_process_check_matches_cli(self) -> None:
        violations = lint.check(*fixture_paths("F-00"))
        self.assertEqual(violations, [])

    def test_check_texts_matches_check(self) -> None:
        json_path, md_path, html_path = fixture_paths("F-02")
        from_files = lint.check(json_path, md_path, html_path)
        from_texts = lint.check_texts(
            json_path.read_text(encoding="utf-8"),
            md_path.read_text(encoding="utf-8"),
            html_path.read_text(encoding="utf-8"),
        )
        self.assertEqual([v.rule_id for v in from_files], [v.rule_id for v in from_texts])
        self.assertEqual([v.location for v in from_files], [v.location for v in from_texts])


class FixtureConformanceTest(unittest.TestCase):
    def test_every_seeded_fixture_names_exactly_its_rule(self) -> None:
        for name, (want_exit, want_rules) in sorted(EXPECTED.items()):
            with self.subTest(fixture=name):
                exit_code, stderr, _ = run_cli(*fixture_paths(name))
                self.assertEqual(exit_code, want_exit, stderr)
                self.assertEqual(rule_ids(stderr), want_rules, stderr)

    def test_each_fail_severity_rule_has_a_fixture(self) -> None:
        covered = set()
        for name, (want_exit, rules) in EXPECTED.items():
            if name.startswith("F-") and name != "F-00" and want_exit == 1:
                covered |= rules
        self.assertEqual(covered, set(FAIL_RULES))

    def test_warnings_print_but_do_not_block(self) -> None:
        for name in ("F-19", "F-20", "F-21", "F-22"):
            with self.subTest(fixture=name):
                exit_code, stderr, _ = run_cli(*fixture_paths(name))
                self.assertEqual(exit_code, 0, stderr)
                self.assertIn("SUMMARY fail=0", stderr)
                self.assertTrue(rule_ids(stderr) <= set(WARN_RULES), stderr)

    def test_fixtures_are_not_stale(self) -> None:
        stale = make_lint_fixtures.check_fixtures(FIXTURES, DISCLOSURE)
        self.assertEqual(stale, [], "regenerate with tools/make_lint_fixtures.py")


class BothSurfacesTest(unittest.TestCase):
    def test_violation_only_in_html_still_fails(self) -> None:
        json_text, md_text, html_text = fixture_paths("F-00")
        html = html_text.read_text(encoding="utf-8")
        seeded = html.replace(
            "Procurement teams should expect updated",
            "The new line outperforms the older process on yield. Procurement teams should expect updated",
        )
        self.assertNotEqual(html, seeded, "seeded text not found in the HTML fixture")
        violations = lint.check_texts(
            json_text.read_text(encoding="utf-8"), md_text.read_text(encoding="utf-8"), seeded
        )
        self.assertEqual({v.rule_id for v in violations}, {"R-02"})
        self.assertEqual({v.location.split(":")[0] for v in violations}, {"issue.html"})

    def test_violation_only_in_markdown_still_fails(self) -> None:
        json_text, md_text, html_text = fixture_paths("F-00")
        md = md_text.read_text(encoding="utf-8").replace(
            "Procurement teams should expect updated",
            "The new line outperforms the older process on yield. Procurement teams should expect updated",
        )
        violations = lint.check_texts(
            json_text.read_text(encoding="utf-8"), md, html_text.read_text(encoding="utf-8")
        )
        self.assertEqual({v.rule_id for v in violations}, {"R-02"})
        self.assertEqual({v.location.split(":")[0] for v in violations}, {"issue.md"})

    def test_html_only_item_removal_breaks_parity(self) -> None:
        exit_code, stderr, _ = run_cli(*fixture_paths("F-16"))
        self.assertEqual(exit_code, 1)
        self.assertIn("issue.html", stderr)

    def test_formatting_cannot_hide_a_name(self) -> None:
        # Emphasis is stripped for prose matching (rule M1): bold does not hide.
        json_text, md_text, html_text = fixture_paths("F-00")
        md = md_text.read_text(encoding="utf-8").replace(
            "Procurement teams should expect updated",
            "**Dr Ingrid Almgren** said the deadline stands. Procurement teams should expect updated",
        )
        violations = lint.check_texts(
            json_text.read_text(encoding="utf-8"), md, html_text.read_text(encoding="utf-8")
        )
        self.assertIn("R-01", {v.rule_id for v in violations})


class FalsePositiveTest(unittest.TestCase):
    """Acceptance test 4: a factual company sentence must stay silent."""

    SENTENCES = (
        "Acme AB reported a 40 % capacity increase at its Gavle plant, per its 2026-02-03 statement.",
        "Acme AB reported a 40 % capacity increase at its Gävle plant, per its 2026-02-03 statement.",
        "The Commission cleared the acquisition of Company Y by Company Z without conditions.",
    )

    def test_factual_company_sentence_fires_r04_and_r05_not(self) -> None:
        for sentence in self.SENTENCES:
            with self.subTest(sentence=sentence):
                model = model_with_sentence(sentence)
                violations = lint.check_texts(*make_lint_fixtures.artefacts(model, DISCLOSURE))
                fired = {v.rule_id for v in violations if v.location.startswith("issue.json")}
                self.assertNotIn("R-04", fired)
                self.assertNotIn("R-05", fired)

    def test_clean_fixture_carries_both_spellings(self) -> None:
        text = fixture_paths("F-00")[0].read_text(encoding="utf-8")
        self.assertIn("Gavle plant", text)
        self.assertIn("Gävle plant", text)


class OutputFormatTest(unittest.TestCase):
    def test_line_grammar_and_summary(self) -> None:
        exit_code, stderr, _ = run_cli(*fixture_paths("F-01"))
        self.assertEqual(exit_code, 1)
        lines = stderr.splitlines()
        self.assertTrue(lines[-1].startswith("SUMMARY "), lines[-1])
        self.assertTrue(SUMMARY.match(lines[-1]), lines[-1])
        for line in lines[:-1]:
            rule_id, severity, location, message = line.split(" ", 3)
            self.assertIn(rule_id, {rule["id"] for rule in RULES})
            self.assertIn(severity, ("fail", "warn"))
            self.assertTrue(LOCATION.match(location), location)
            self.assertFalse(location.split("@")[1].startswith("+"))
            self.assertTrue(message)
            self.assertFalse(message.endswith(" "))
            self.assertNotIn("\n", message)

    def test_summary_counts_are_violations_not_rules(self) -> None:
        exit_code, stderr, _ = run_cli(*fixture_paths("F-01"))
        match = SUMMARY.match(stderr.splitlines()[-1])
        self.assertIsNotNone(match)
        count, _, _, rules, reported_exit = match.groups()
        self.assertEqual(int(count), len(violation_lines(stderr)))
        self.assertEqual(int(rules), len(RULES))
        self.assertEqual(int(reported_exit), exit_code)

    def test_ordering_is_rule_then_artefact_then_offset(self) -> None:
        exit_code, stderr, _ = run_cli(*fixture_paths("F-01"))
        keys = []
        for line in violation_lines(stderr):
            rule_id, _, location, _ = line.split(" ", 3)
            file_name, rest = location.split(":", 1)
            offset = int(rest.rsplit("@", 1)[1])
            keys.append((rule_id, {"issue.json": 0, "issue.md": 1, "issue.html": 2}[file_name], offset))
        self.assertEqual(keys, sorted(keys))

    def test_json_output_on_stdout(self) -> None:
        exit_code, stderr, stdout = run_cli(*fixture_paths("F-02"), extra=["--json"])
        self.assertEqual(exit_code, 1)
        payload = json.loads(stdout)
        self.assertTrue(payload)
        for row in payload:
            self.assertEqual(set(row), {"rule_id", "severity", "file", "segment", "offset", "message"})
        self.assertEqual([row["rule_id"] for row in payload], ["R-02"] * len(payload))
        self.assertEqual(len(payload), len(violation_lines(stderr)))

    def test_duplicate_findings_collapse_within_an_artefact(self) -> None:
        model = make_lint_fixtures.clean_model(DISCLOSURE)
        model["items"][0]["commentary"] = (
            "We recommend the low-carbon grade. We recommend the low-carbon grade."
        )
        violations = lint.check_texts(*make_lint_fixtures.artefacts(model, DISCLOSURE))
        json_hits = [
            v for v in violations
            if v.rule_id == "R-03" and v.location.startswith("issue.json")
        ]
        self.assertEqual(len(json_hits), 1)


class ExitCodeTest(unittest.TestCase):
    def test_missing_file_is_exit_2(self) -> None:
        json_path, md_path, html_path = fixture_paths("F-00")
        exit_code, stderr, _ = run_cli(json_path, md_path, pathlib.Path("nope.html"))
        self.assertEqual(exit_code, 2)
        self.assertIn("cannot read", stderr)

    def test_wrong_artefact_set_is_exit_2(self) -> None:
        json_path, md_path, _ = fixture_paths("F-00")
        exit_code, stderr, _ = run_cli(json_path, md_path, md_path)
        self.assertEqual(exit_code, 2)
        self.assertIn("duplicate artefact suffix", stderr)

    def test_two_paths_are_exit_2(self) -> None:
        json_path, md_path, _ = fixture_paths("F-00")
        exit_code, stderr, _ = run_cli(json_path, md_path)
        self.assertEqual(exit_code, 2)

    def test_malformed_policy_is_exit_2(self) -> None:
        json_path, md_path, html_path = fixture_paths("F-00")
        broken = REPO_ROOT / "tests" / ".tmp_broken_policy.md"
        broken.write_text("no markers here\n", encoding="utf-8")
        try:
            exit_code, stderr, _ = run_cli(json_path, md_path, html_path, extra=["--policy", str(broken)])
        finally:
            broken.unlink()
        self.assertEqual(exit_code, 2)
        self.assertIn("disclosure markers", stderr)

    def test_policy_with_wrong_counts_is_exit_2(self) -> None:
        json_path, md_path, html_path = fixture_paths("F-00")
        broken = REPO_ROOT / "tests" / ".tmp_short_policy.md"
        broken.write_text(
            "<!-- BEGIN DISCLOSURE -->\nThis briefing is published by an editor.\n<!-- END DISCLOSURE -->\n",
            encoding="utf-8",
        )
        try:
            exit_code, stderr, _ = run_cli(json_path, md_path, html_path, extra=["--policy", str(broken)])
        finally:
            broken.unlink()
        self.assertEqual(exit_code, 2)
        self.assertIn("expected 466", stderr)

    def test_malformed_json_is_exit_2(self) -> None:
        _, md_path, html_path = fixture_paths("F-00")
        broken = REPO_ROOT / "tests" / ".tmp_broken.json"
        broken.write_text('{"schema_version": "1.0",', encoding="utf-8")
        try:
            exit_code, stderr, _ = run_cli(broken, md_path, html_path)
        finally:
            broken.unlink()
        self.assertEqual(exit_code, 2)
        self.assertIn("not valid JSON", stderr)

    def test_warn_only_run_exits_zero(self) -> None:
        exit_code, stderr, _ = run_cli(*fixture_paths("F-19"))
        self.assertEqual(exit_code, 0)
        summary = stderr.splitlines()[-1]
        self.assertIn("fail=0", summary)
        self.assertIn("exit=0", summary)
        self.assertNotIn("warn=0", summary)

    def test_main_returns_two_on_lint_error(self) -> None:
        buffer = io.StringIO()
        with redirect_stderr(buffer):
            exit_code = lint.main([str(REPO_ROOT / "missing.json"), "a.md", "a.html"])
        self.assertEqual(exit_code, 2)


class DeterminismTest(unittest.TestCase):
    def test_repeated_runs_are_byte_identical(self) -> None:
        paths = [str(path) for path in fixture_paths("F-01")]
        runs = [
            subprocess.run(
                [sys.executable, "-m", "nmb.lint", *paths],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                env={**os.environ, "PYTHONHASHSEED": seed},
            ).stderr
            for seed in ("0", "1", "12345")
        ]
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[1], runs[2])

    def test_no_sockets_are_opened(self) -> None:
        def explode(*args, **kwargs):  # pragma: no cover - only on failure
            raise AssertionError("the lint attempted a network call")

        with mock.patch.object(socket, "socket", explode), mock.patch.object(
            socket, "create_connection", explode
        ), mock.patch.object(socket, "getaddrinfo", explode):
            for name in sorted(EXPECTED):
                with self.subTest(fixture=name):
                    lint.check(*fixture_paths(name))

    def test_stack_words_do_not_change_the_result(self) -> None:
        # same inputs twice in one process: state must not leak between runs
        first = lint.check(*fixture_paths("F-02"))
        second = lint.check(*fixture_paths("F-02"))
        self.assertEqual(first, second)


class ConfigTest(unittest.TestCase):
    def test_config_can_extend_the_company_gazetteer(self) -> None:
        model = make_lint_fixtures.clean_model(DISCLOSURE)
        model["items"][0]["commentary"] = "Kanthal is struggling with its Gavle line, per the notice."
        texts = make_lint_fixtures.artefacts(model, DISCLOSURE)
        without = lint.check_texts(*texts)
        self.assertNotIn("R-04", {v.rule_id for v in without})
        with_gazetteer = lint.check_texts(*texts, config={"companies": ["Kanthal"]})
        self.assertIn("R-04", {v.rule_id for v in with_gazetteer})

    def test_config_cannot_shorten_the_aggregator_list(self) -> None:
        resolved = lint.resolve_config({"aggregator_hosts": ["example.com"]}, None)
        self.assertIn("linkedin.com", resolved["aggregator_hosts"])
        self.assertIn("example.com", resolved["aggregator_hosts"])


class StdlibOnlyTest(unittest.TestCase):
    def test_modules_import_nothing_outside_the_standard_library(self) -> None:
        allowed = set(sys.stdlib_module_names)
        for module in ("nmb/lint.py", "nmb/lint_rules.py"):
            source = (REPO_ROOT / module).read_text(encoding="utf-8")
            for match in re.finditer(r"^(?:from|import)\s+([A-Za-z_][\w.]*)", source, re.M):
                root = match.group(1).split(".")[0]
                if root in ("nmb", "urllib"):
                    continue
                self.assertIn(root, allowed, "%s imports non-stdlib %r" % (module, root))


if __name__ == "__main__":
    unittest.main()
