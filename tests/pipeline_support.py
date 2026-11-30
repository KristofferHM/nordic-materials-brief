"""Shared plumbing for the editorial pipeline tests (no network, no wall clock)."""

from __future__ import annotations

import contextlib
import copy
import json
import os
import sys
import types

from nmb import candidates as C
from nmb import score as S
from nmb.guard import Guard
from nmb.policy import Policy

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
CANDIDATE_FIXTURE = os.path.join(FIXTURES, "candidates_fixture_2026w48.json")
ISSUE_DATE = "2026-12-02"
PUBLISHED_AT = "2026-12-01T07:00:00+01:00"

_policy: "Policy | None" = None
_guard: "Guard | None" = None


def policy() -> Policy:
    global _policy
    if _policy is None:
        _policy = Policy()
    return _policy


def guard() -> Guard:
    global _guard
    if _guard is None:
        _guard = Guard(policy().registry)
    return _guard


def load_candidates() -> list[dict]:
    return C.load_candidates(CANDIDATE_FIXTURE)


def scored_candidates() -> list[S.Scored]:
    return S.score_all(load_candidates(), issue_date=ISSUE_DATE, policy=policy(), guard=guard())


BASE_CANDIDATE = {
    "id": "nmb-ffffffffffffffff",
    "source": "ted",
    "source_url": "https://ted.europa.eu/en/notice/-/detail/999001-2026",
    "published_date": "2026-11-25",
    "title": "Sweden \u2013 Construction materials and associated items \u2013 Supply of concrete elements for a bridge",
    "summary_raw": "The contract covers the supply of precast concrete elements for a road bridge. The estimated value is SEK 5,000,000 over two years.",
    "country": "SE",
    "category_hint": "procurement",
    "retrieved_at": "2026-11-29T22:10:00Z",
}


def make_candidate(**overrides) -> dict:
    row = copy.deepcopy(BASE_CANDIDATE)
    row.update(overrides)
    return row


def make_scored(**overrides) -> S.Scored:
    row = make_candidate(**overrides)
    return S.score_candidate(row, issue_date=ISSUE_DATE, policy=policy(), guard=guard())


@contextlib.contextmanager
def stub_lint(violations=None, raises: "Exception | None" = None):
    """Install a fake nmb.lint module for the duration of the block."""

    module = types.ModuleType("nmb.lint")

    def check(issue_json, issue_md, issue_html, policy_path=None, config=None):
        if raises is not None:
            raise raises
        return violations or []

    module.check = check
    previous = sys.modules.get("nmb.lint")
    sys.modules["nmb.lint"] = module
    try:
        yield module
    finally:
        if previous is None:
            sys.modules.pop("nmb.lint", None)
        else:
            sys.modules["nmb.lint"] = previous


@contextlib.contextmanager
def no_lint_module():
    """Simulate the lint not existing yet (its own task is separate)."""
    previous = sys.modules.get("nmb.lint")
    sys.modules["nmb.lint"] = None
    try:
        yield
    finally:
        if previous is None:
            sys.modules.pop("nmb.lint", None)
        else:
            sys.modules["nmb.lint"] = previous


class StubViolation:
    def __init__(self, rule_id="R-05", severity="fail", location="item:2026-12-02-01", message="seeded"):
        self.rule_id = rule_id
        self.severity = severity
        self.location = location
        self.message = message


def json_report(result):
    return json.loads(json.dumps(result.report))
