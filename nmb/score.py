"""Candidate scoring: 0-1 relevance, one bucket, one auditable reason line.

The scorer is deterministic and offline. Every point it awards comes from a named
feature of the candidate record, and the features that fired are written into
``score_reason`` so the owner can audit a selection without re-running anything.

Weights (total is clamped to 1.0):

======================  =================================================
bucket                     REG .28 > CAPEX .24 > FUND/STD/STRUCT .22 > PROC .06
materials vocabulary       .07 per group, at most .28
CPV category               .04 - .24 for sector categories, -.20 for service categories
stated value               .12 >= 1,000,000 | .08 >= 100,000 | .04 otherwise
recency                    .08 <= 4 days | .05 <= 7 days | .02 <= 14 days before the issue date
English summary            .06 when the summary reads as English
primary source             .05
======================  =================================================

Regulatory, capital and structural events outrank routine tenders because a
notice is one buyer's shopping list while a rule change binds every buyer - that
ordering is the brief's editorial premise (editorial-policy.md §1).

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import datetime as _dt
from typing import NamedTuple

from . import candidates as C
from . import relevance as R
from .guard import Guard, is_aggregator, url_problems
from .policy import Policy, bucket_for_slug

BUCKET_WEIGHT = {"REG": 0.28, "CAPEX": 0.24, "FUND": 0.22, "STD": 0.22, "STRUCT": 0.22, "PROC": 0.06}

MATERIAL_PER_GROUP = 0.07
MATERIAL_CAP = 0.28
ENGLISH_BONUS = 0.06
PRIMARY_BONUS = 0.05


class Scored(NamedTuple):
    candidate: dict
    score: float
    bucket: str
    cpv: str
    english: float
    reasons: tuple[str, ...]
    score_reason: str
    problems: tuple[str, ...]

    @property
    def eligible(self) -> bool:
        return not self.problems


def _recency(published: str, issue_date: str) -> tuple[float, "str | None"]:
    try:
        pub = _dt.date.fromisoformat(published)
        issue = _dt.date.fromisoformat(issue_date)
    except ValueError:
        return 0.0, None
    days = (issue - pub).days
    if days < 0:
        return 0.0, "published after the issue date"
    if days <= 4:
        return 0.08, f"published {days} days before the issue date"
    if days <= 7:
        return 0.05, f"published {days} days before the issue date"
    if days <= 14:
        return 0.02, f"published {days} days before the issue date"
    return 0.0, None


def _value_points(amount: float) -> tuple[float, "str | None"]:
    if amount >= 1_000_000:
        return 0.12, f"stated value {amount:,.0f}"
    if amount >= 100_000:
        return 0.08, f"stated value {amount:,.0f}"
    if amount > 0:
        return 0.04, "stated value below 100,000"
    return 0.0, None


def eligibility_problems(
    candidate: dict,
    *,
    issue_date: str,
    guard: Guard | None,
    registry: dict | None,
    bucket: "str | None" = None,
) -> list[str]:
    """Reasons the candidate must not be promoted (primary-source test first).

    Two gates are hard, in the sense that no score can override them: the
    primary-source test (policy §3.1) and the materials scope test (policy §1).
    ``REG`` and ``FUND`` items are exempt from the scope test: a rule change or a
    funding call is a sector-level event whose relevance is its subject matter, not
    a product category, and the collector only files those it recognised as such.
    """
    problems: list[str] = []
    url = candidate.get("source_url", "")
    for problem in url_problems(url, registry):
        problems.append(f"source URL {problem}")
    if is_aggregator(url, registry):
        problems.append("source URL is an aggregator or wire host")
    if not C.retrieved_date(candidate):
        problems.append("no usable retrieval date (retrieved_at)")
    if not C.published_date(candidate):
        problems.append("no usable publication date")
    retrieved = C.retrieved_date(candidate)
    if retrieved and retrieved > issue_date:
        problems.append(f"retrieved {retrieved} after the issue date {issue_date}")
    text = C.headline(candidate)
    if len(text) < 8:
        problems.append("headline shorter than 8 characters")

    if bucket not in ("REG", "FUND"):
        _title, cpv, _subject = C.parse_title(candidate.get("title", ""))
        in_scope, why = R.has_materials_signal(f"{candidate.get('title', '')} {candidate.get('summary_raw', '')}", cpv)
        if not in_scope:
            problems.append(why)

    if guard is not None:
        hits = guard.fail_hits(text)
        if hits:
            problems.append(f"headline fails policy screen ({hits[0].rule_id}: '{hits[0].match}')")
        elif guard.fail_hits(candidate.get("title", "")):
            hit = guard.fail_hits(candidate.get("title", ""))[0]
            problems.append(
                f"source title fails policy screen ({hit.rule_id}: '{hit.match}') - the notice cannot be reported without repeating it"
            )
    return problems


def score_candidate(
    candidate: dict,
    *,
    issue_date: str,
    policy: Policy | None = None,
    guard: Guard | None = None,
) -> Scored:
    registry = policy.registry if policy else None
    title, summary = candidate.get("title", ""), candidate.get("summary_raw", "")
    haystack = f"{title} {summary}"
    _, cpv, _subject = C.parse_title(title)
    bucket = bucket_for_slug(candidate.get("category_hint", ""), registry)

    points: list[tuple[float, str]] = []

    points.append((BUCKET_WEIGHT.get(bucket, 0.06), f"bucket {bucket}"))

    groups = R._material_groups(haystack)
    if groups:
        material_points = min(len(groups) * MATERIAL_PER_GROUP, MATERIAL_CAP)
        names = ", ".join(g for g, _ in groups[:3])
        points.append((material_points, f"materials vocabulary ({names})"))

    cpv_kind, cpv_weight = R.cpv_class(cpv)
    if cpv_weight > 0:
        points.append((cpv_weight, f"sector CPV ({cpv.lower()[:60]})"))
    elif cpv_weight < 0:
        points.append((cpv_weight, f"outside-sector CPV ({cpv.lower()[:60]})"))

    value_points, value_label = _value_points(R.value_magnitude(summary))
    if value_points:
        points.append((value_points, value_label or "stated value"))

    recency_points, recency_label = _recency(C.published_date(candidate), issue_date)
    if recency_points:
        points.append((recency_points, recency_label or "recent"))

    english = R.english_score(summary)
    if english >= 0.35:
        points.append((ENGLISH_BONUS, "English-language summary"))

    if (candidate.get("source") or "").lower() in C.SOURCE_PUBLISHERS:
        points.append((PRIMARY_BONUS, f"primary source ({candidate['source']})"))

    total = max(0.0, min(1.0, round(sum(p for p, _ in points), 3)))
    ranked = sorted(points, key=lambda item: (-item[0], item[1]))
    reason_labels = [label for value, label in ranked if value > 0][:4] if any(
        v > 0 for v, _ in ranked
    ) else [label for _, label in ranked][:2]
    score_reason = "; ".join(reason_labels)[:240]

    problems = tuple(
        eligibility_problems(candidate, issue_date=issue_date, guard=guard, registry=registry, bucket=bucket)
    )

    return Scored(
        candidate=candidate,
        score=total,
        bucket=bucket,
        cpv=cpv,
        english=english,
        reasons=tuple(f"{label} +{value:.2f}" if value > 0 else f"{label} {value:.2f}" for value, label in ranked),
        score_reason=score_reason,
        problems=problems,
    )


def score_all(
    candidates: list[dict],
    *,
    issue_date: str,
    policy: Policy | None = None,
    guard: Guard | None = None,
) -> list[Scored]:
    scored = [score_candidate(c, issue_date=issue_date, policy=policy, guard=guard) for c in candidates]
    scored.sort(key=lambda s: (-s.score, C.published_date(s.candidate), s.candidate["id"]))
    return scored
