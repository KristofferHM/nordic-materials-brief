"""Selection: the top N candidates for the week, explainable from the scores.

Order of operations, and the reason for each:

1. **Ineligible candidates are dropped before ranking.** An item that fails the
   primary-source test cannot be promoted by a high score (policy §3.1, §3.4).
2. **Near-duplicates are collapsed.** TED republishes the same subject under new
   notice ids; two identical items in one issue is a defect the reader sees.
3. **Ranking is by score, then recency, then id.** Fully deterministic: the same
   input produces the same issue.
4. **Caps keep the issue readable.** At most ``per_bucket_cap`` items per taxonomy
   bucket and ``per_cpv_cap`` per CPV category; the caps relax in a second pass
   rather than shipping a short issue.
5. **The cut line is recorded.** The score of the last selected item and of the
   best rejected item are written to the audit trail, so "why this item and not
   that one" has a numeric answer.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

from typing import NamedTuple

from . import candidates as C
from .score import Scored

DEFAULT_COUNT = 8
DEFAULT_PER_BUCKET_CAP = 3
DEFAULT_PER_CPV_CAP = 2
DEFAULT_MIN_SCORE = 0.05
#: An item this far below the best score of the week is filler, however empty the
#: issue would otherwise be. The brief is 6-10 items, not 8 at any price.
RELATIVE_FLOOR = 0.55
DUPLICATE_OVERLAP = 0.72


class Rejected(NamedTuple):
    candidate_id: str
    title: str
    score: float
    reason: str


class Selected(NamedTuple):
    rank: int
    scored: Scored
    reason: str


class Selection(NamedTuple):
    items: list[Selected]
    rejected: list[Rejected]
    cut_line: "float | None"
    next_best: "Rejected | None"
    considered: int
    eligible: int
    caps: dict


def _overlap(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def select(
    scored: list[Scored],
    *,
    count: int = DEFAULT_COUNT,
    per_bucket_cap: int = DEFAULT_PER_BUCKET_CAP,
    per_cpv_cap: int = DEFAULT_PER_CPV_CAP,
    min_score: float = DEFAULT_MIN_SCORE,
) -> Selection:
    if count < 1:
        raise ValueError("count must be at least 1")

    rejected: list[Rejected] = []
    eligible_pool = [s for s in scored if not s.problems]
    top_score = max((s.score for s in eligible_pool), default=0.0)
    floor = max(min_score, round(RELATIVE_FLOOR * top_score, 3))

    pool: list[Scored] = []
    for s in scored:
        if s.problems:
            rejected.append(Rejected(s.candidate["id"], C.headline(s.candidate), s.score, "; ".join(s.problems)))
        elif s.score < floor:
            rejected.append(
                Rejected(
                    s.candidate["id"],
                    C.headline(s.candidate),
                    s.score,
                    f"below the selection floor {floor:.3f} (best score this week {top_score:.3f})",
                )
            )
        else:
            pool.append(s)

    # Near-duplicate collapse, keeping the higher-ranked record.
    unique: list[Scored] = []
    kept_keys: list[tuple[str, frozenset]] = []
    for s in pool:
        key = C.dedupe_key(s.candidate)
        dup = next((cid for cid, k in kept_keys if _overlap(key, k) >= DUPLICATE_OVERLAP), None)
        if dup:
            rejected.append(
                Rejected(s.candidate["id"], C.headline(s.candidate), s.score, f"near-duplicate of {dup}")
            )
        else:
            unique.append(s)
            kept_keys.append((s.candidate["id"], key))

    chosen: list[Scored] = []
    deferred: list[Scored] = []

    def counts(s: Scored) -> tuple[int, int]:
        bucket_count = sum(1 for c in chosen if c.bucket == s.bucket)
        cpv_count = sum(1 for c in chosen if c.cpv.lower() == s.cpv.lower())
        return bucket_count, cpv_count

    # Round 1: rank order, caps as written.
    for s in unique:
        bucket_count, cpv_count = counts(s)
        if bucket_count >= per_bucket_cap or cpv_count >= per_cpv_cap:
            deferred.append(s)
            continue
        chosen.append(s)
        if len(chosen) >= count:
            break

    # Round 2: fill to the count - first respecting the CPV cap, then ignoring the
    # caps entirely. A cap is a readability preference; the 6-10 item band is the
    # contract, and the floor below stops the fill from reaching into filler.
    for relax in (False, True):
        if len(chosen) >= count:
            break
        for s in deferred:
            if len(chosen) >= count:
                break
            if s in chosen:
                continue
            _, cpv_count = counts(s)
            if not relax and cpv_count >= per_cpv_cap:
                continue
            chosen.append(s)

    chosen.sort(key=lambda s: (-s.score, C.published_date(s.candidate), s.candidate["id"]))
    selected: list[Selected] = []
    for rank, s in enumerate(chosen, start=1):
        selected.append(Selected(rank, s, f"rank {rank}: score {s.score:.3f} - {s.score_reason}"))

    chosen_ids = {s.candidate["id"] for s in chosen}
    for s in unique:
        if s.candidate["id"] in chosen_ids:
            continue
        bucket_count = sum(1 for c in chosen if c.bucket == s.bucket)
        cpv_count = sum(1 for c in chosen if c.cpv.lower() == s.cpv.lower())
        if cpv_count >= per_cpv_cap:
            reason = f"held out by the per-CPV cap ({cpv_count} items already selected for this CPV category)"
        elif bucket_count >= per_bucket_cap:
            reason = f"held out by the per-bucket cap ({bucket_count} {s.bucket} items already selected)"
        else:
            reason = "outside the requested count"
        rejected.append(Rejected(s.candidate["id"], C.headline(s.candidate), s.score, reason))

    next_best = None
    held_out = [r for r in rejected if r.reason.startswith(("held out", "outside the requested"))]
    if held_out:
        next_best = sorted(held_out, key=lambda r: -r.score)[0]

    return Selection(
        items=selected,
        rejected=rejected,
        cut_line=round(chosen[-1].score, 3) if chosen else None,
        next_best=next_best,
        considered=len(scored),
        eligible=len(unique),
        caps={
            "count": count,
            "per_bucket_cap": per_bucket_cap,
            "per_cpv_cap": per_cpv_cap,
            "min_score": min_score,
            "selection_floor": floor,
            "best_score": top_score,
            "duplicate_overlap": DUPLICATE_OVERLAP,
        },
    )
