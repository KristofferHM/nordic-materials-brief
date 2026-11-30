"""The editorial pipeline: candidates in, review-ready issue out.

    python -m nmb.pipeline --candidates out/candidates.json --out out --dry-run
    python -m nmb.pipeline --candidates out/candidates.json --out out --count 8

Stages, in order, each one writing its evidence into the run report:

1. load + validate ``out/candidates.json`` (nine fields, from the collector)
2. score every candidate 0-1 with one auditable reason line (``nmb.score``)
3. select the top N, never promoting an item that fails the primary-source test
   (``nmb.select``)
4. draft ~150 words per item, agent copy preferred, deterministic floor
   otherwise (``nmb.draft``)
5. render ``issue.md`` / ``issue.html`` / ``issue.json`` from one model
   (``nmb.render``)
6. call the pre-send lint (``nmb.lintgate``) and refuse to declare success unless
   it passes

``--dry-run`` runs stages 1-4 and the pre-render screen, prints the audit, and
writes nothing.

Exit codes: 0 issue written and gate green (or warn-only); 1 a ``fail`` violation
blocked the build; 2 usage/IO error, or the lint was unavailable and was not
explicitly waived.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import sys
from pathlib import Path
from typing import NamedTuple

from . import candidates as C
from . import draft as D
from . import render as RN
from . import score as S
from . import select as SEL
from .guard import Guard, is_aggregator, url_problems
from .lintgate import FAIL, PASS, UNAVAILABLE, describe, run_gate
from .policy import Policy, PolicyError

DEFAULT_CANDIDATES = "out/candidates.json"
DEFAULT_OUT = "out"


class PipelineError(RuntimeError):
    """A recoverable configuration or input problem (exit code 2)."""


def default_issue_date(candidates: list[dict]) -> str:
    """Wednesday of the week after the week that holds the newest notice.

    The brief goes out on Wednesdays (see the project brief: Tuesday 07:00 CET
    draft, Wednesday 08:00 CET send). Deriving the date from the data instead of
    the wall clock keeps a re-run reproducible.
    """
    dates = [C.published_date(c) for c in candidates if C.published_date(c)]
    if not dates:
        raise PipelineError("no candidate carries a usable publication date")
    latest = max(_dt.date.fromisoformat(d) for d in dates)
    monday = latest - _dt.timedelta(days=latest.weekday())
    return (monday + _dt.timedelta(days=9)).isoformat()  # +7 days, then Mon->Wed


def _now_stamp() -> str:
    return _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


class RunResult(NamedTuple):
    exit_code: int
    report: dict


def _screen_candidates(candidates: list[dict], guard: Guard, registry: dict) -> list[dict]:
    """Cheap veto list used before scoring, purely to explain drops in the audit."""
    problems = []
    for cand in candidates:
        reasons = url_problems(cand.get("source_url", ""), registry)
        if is_aggregator(cand.get("source_url", ""), registry):
            reasons.append("aggregator host")
        if reasons:
            problems.append({"candidate_id": cand.get("id"), "problems": reasons})
    return problems


def run(
    *,
    candidates_path: str = DEFAULT_CANDIDATES,
    out_dir: str = DEFAULT_OUT,
    issue_date: "str | None" = None,
    count: int = SEL.DEFAULT_COUNT,
    per_bucket_cap: int = SEL.DEFAULT_PER_BUCKET_CAP,
    per_cpv_cap: int = SEL.DEFAULT_PER_CPV_CAP,
    min_score: float = SEL.DEFAULT_MIN_SCORE,
    drafts_path: "str | None" = None,
    exclude: "list[str] | None" = None,
    sponsor: "str | None" = None,
    sponsor_copy: "str | None" = None,
    edition: int = 1,
    published_at: "str | None" = None,
    docs_dir: "str | None" = None,
    dry_run: bool = False,
    allow_lint_unavailable: bool = False,
    lint_config: "str | None" = None,
) -> RunResult:
    report: dict = {
        "status": "error",
        "ok": False,
        "dry_run": bool(dry_run),
        "releasable": False,
        "inputs": {
            "candidates": str(candidates_path),
            "count": count,
            "min_score": min_score,
            "per_bucket_cap": per_bucket_cap,
            "per_cpv_cap": per_cpv_cap,
        },
        "items": [],
        "rejected": [],
        "artefacts": {},
        "lint": {"status": "not_run", "blocking": [], "warnings": [], "detail": "dry run: no artefacts to lint"},
    }

    try:
        policy = Policy(docs_dir)
    except PolicyError as exc:
        report["error"] = str(exc)
        return RunResult(2, report)

    guard = Guard(policy.registry)
    report["policy"] = {
        "docs_dir": str(policy.docs_dir),
        "policy_sha256": hashlib.sha256(policy.policy_file.read_bytes()).hexdigest(),
        "lint_rules_sha256": hashlib.sha256(policy.lint_file.read_bytes()).hexdigest(),
        "disclosure_chars": len(policy.disclosure),
        "disclosure_words": len(policy.disclosure.split()),
    }

    try:
        candidates = C.load_candidates(candidates_path)
    except C.CandidateError as exc:
        report["error"] = str(exc)
        return RunResult(2, report)

    resolved_issue_date = issue_date or default_issue_date(candidates)
    try:
        _dt.date.fromisoformat(resolved_issue_date)
    except ValueError:
        report["error"] = f"issue date {resolved_issue_date!r} is not YYYY-MM-DD"
        return RunResult(2, report)

    report["issue_date"] = resolved_issue_date
    report["issue_date_source"] = "argument" if issue_date else "derived from the newest notice"
    report["candidates"] = len(candidates)
    report["candidate_source_problems"] = _screen_candidates(candidates, guard, policy.registry)

    scored = S.score_all(candidates, issue_date=resolved_issue_date, policy=policy, guard=guard)
    report["scored"] = len(scored)

    operator_excluded: list[dict] = []
    if exclude:
        wanted = {str(value).strip() for value in exclude if str(value).strip()}
        known = {s.candidate["id"] for s in scored}
        operator_excluded = [
            {
                "candidate_id": s.candidate["id"],
                "title": C.headline(s.candidate),
                "score": s.score,
                "reason": "excluded by operator (--exclude)",
            }
            for s in scored
            if s.candidate["id"] in wanted
        ]
        if wanted - known:
            report["exclude_not_found"] = sorted(wanted - known)
        scored = [s for s in scored if s.candidate["id"] not in wanted]
        report["excluded_by_operator"] = [row["candidate_id"] for row in operator_excluded]
    report["score_table"] = [
        {
            "candidate_id": s.candidate["id"],
            "title": C.headline(s.candidate),
            "bucket": s.bucket,
            "score": s.score,
            "score_reason": s.score_reason,
            "features": list(s.reasons),
            "problems": list(s.problems),
        }
        for s in scored
    ]

    selection = SEL.select(
        scored,
        count=count,
        per_bucket_cap=per_bucket_cap,
        per_cpv_cap=per_cpv_cap,
        min_score=min_score,
    )
    report["selection"] = {
        "selected": len(selection.items),
        "eligible": selection.eligible,
        "considered": selection.considered,
        "cut_line": selection.cut_line,
        "caps": selection.caps,
        "next_best": (
            {
                "candidate_id": selection.next_best.candidate_id,
                "score": selection.next_best.score,
                "reason": selection.next_best.reason,
            }
            if selection.next_best
            else None
        ),
    }
    report["rejected"] = operator_excluded + [
        {"candidate_id": r.candidate_id, "title": r.title, "score": r.score, "reason": r.reason}
        for r in selection.rejected
    ]

    if not selection.items:
        report["error"] = "no candidate survived scoring, eligibility and the caps"
        return RunResult(2, report)

    try:
        drafts = D.load_drafts(drafts_path)
    except (OSError, ValueError, KeyError) as exc:
        report["error"] = f"cannot read drafts file: {exc}"
        return RunResult(2, report)
    report["draft_notes"] = D.validate_drafts(
        drafts, items=[s.scored for s in selection.items], guard=guard
    )

    built: list[dict] = []
    for rank, entry in enumerate(selection.items, start=1):
        item_id = f"{resolved_issue_date}-{rank:02d}"
        drafted = D.draft_item(entry.scored, guard=guard, drafts=drafts)
        item = RN.build_item(
            item_id=item_id,
            title=C.headline(entry.scored.candidate),
            bucket=entry.scored.bucket,
            commentary=drafted.commentary,
            url=entry.scored.candidate["source_url"],
            publisher=C.publisher(entry.scored.candidate),
            published_date=C.published_date(entry.scored.candidate) or None,
            retrieved_date=C.retrieved_date(entry.scored.candidate),
            excerpt=C.source_excerpt(entry.scored.candidate),
            score=entry.scored.score,
            score_reason=entry.scored.score_reason,
            candidate_id=entry.scored.candidate["id"],
            commentary_words=drafted.words,
            commentary_origin=drafted.origin,
        )
        built.append(item)
        report["items"].append(
            {
                "item_id": item_id,
                "candidate_id": entry.scored.candidate["id"],
                "title": item["title"],
                "bucket": item["bucket"],
                "score": item["score"],
                "score_reason": item["score_reason"],
                "selection_reason": entry.reason,
                "words": drafted.words,
                "origin": drafted.origin,
                "removed_sentences": list(drafted.removed),
                "notes": list(drafted.notes),
                "source_url": item["source"]["url"],
                "retrieved_date": item["source"]["retrieved_date"],
            }
        )

    issue = RN.build_issue(
        issue_date=resolved_issue_date,
        published_at=published_at or _now_stamp(),
        disclosure=policy.disclosure,
        items=built,
        edition=edition,
        sponsor=sponsor,
        sponsor_copy=sponsor_copy,
    )

    # Pre-render screen: cheap, advisory, and always overridden by the lint below.
    screen_hits = []
    for item in built:
        for hit in guard.fail_hits(item["title"] + "\n\n" + item["commentary"]):
            screen_hits.append({"item_id": item["id"], "rule_id": hit.rule_id, "match": hit.match})
    report["pre_render_screen"] = {"hits": screen_hits, "clean": not screen_hits}

    if dry_run:
        report["status"] = "dry_run"
        report["ok"] = not screen_hits
        report["lint"]["detail"] = "dry run: artefacts were not written, so the lint did not run"
        return RunResult(0 if not screen_hits else 1, report)

    try:
        written = RN.write_artefacts(issue, out_dir)
    except OSError as exc:
        report["error"] = f"cannot write artefacts to {out_dir}: {exc}"
        return RunResult(2, report)
    report["artefacts"] = {name: str(path) for name, path in written.items()}

    audit_path = Path(out_dir) / "scoring.json"
    config = None
    if lint_config:
        try:
            config = json.loads(Path(lint_config).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report["error"] = f"cannot read lint config {lint_config}: {exc}"
            return RunResult(2, report)

    gate = run_gate(
        written["issue.json"],
        written["issue.md"],
        written["issue.html"],
        policy_path=policy.policy_file,
        config=config,
    )
    report["lint"] = {
        "status": gate.status,
        "detail": gate.detail,
        "blocking": [describe(v) for v in gate.blocking],
        "warnings": [describe(v) for v in gate.warnings],
    }

    report["status"] = "written" if gate.releasable else ("rejected" if gate.status == FAIL else gate.status)
    report["ok"] = gate.releasable
    report["releasable"] = gate.releasable

    try:
        audit_path.write_text(
            json.dumps(
                {
                    "issue_date": resolved_issue_date,
                    "status": report["status"],
                    "releasable": report["releasable"],
                    "selection": report["selection"],
                    "score_table": report["score_table"],
                    "rejected": report["rejected"],
                    "items": report["items"],
                    "lint": report["lint"],
                    "pre_render_screen": report["pre_render_screen"],
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        report["audit"] = str(audit_path)
    except OSError as exc:  # audit is not load-bearing for the send decision
        report["audit_error"] = str(exc)

    if gate.status == FAIL:
        return RunResult(1, report)
    if gate.status in (UNAVAILABLE, "error"):
        if allow_lint_unavailable and gate.status == UNAVAILABLE:
            report["status"] = "written_unchecked"
            report["releasable"] = False
            report["waiver"] = "lint module unavailable; --allow-lint-unavailable set by the operator"
            return RunResult(0, report)
        return RunResult(2, report)
    return RunResult(0, report)


def _human_summary(report: dict) -> str:
    lines: list[str] = []
    lines.append(f"status: {report['status']}")
    if report.get("error"):
        lines.append(f"error: {report['error']}")
    if report.get("issue_date"):
        lines.append(f"issue date: {report['issue_date']} ({report.get('issue_date_source', '')})")
    if report.get("candidates") is not None:
        lines.append(
            f"candidates: {report.get('candidates', 0)} scored, {report.get('selection', {}).get('eligible', 0)} eligible, "
            f"{len(report.get('items', []))} selected"
        )
    sel = report.get("selection") or {}
    if sel:
        lines.append(
            f"cut line: {sel.get('cut_line')} | caps: {sel.get('caps')} | next best: "
            f"{(sel.get('next_best') or {}).get('score')}"
        )
    for item in report.get("items", []):
        lines.append(
            f"  {item['item_id']} [{item['bucket']}] {item['score']:.3f} {item['words']}w "
            f"({item['origin']}) {item['title'][:70]}"
        )
    if report.get("pre_render_screen", {}).get("hits"):
        for hit in report["pre_render_screen"]["hits"]:
            lines.append(f"  screen: {hit['item_id']} {hit['rule_id']} '{hit['match']}'")
    lint = report.get("lint") or {}
    if lint.get("status"):
        lines.append(f"lint: {lint['status']} - {lint.get('detail', '')}")
        for row in lint.get("blocking", []):
            lines.append(f"  FAIL {row}")
        for row in lint.get("warnings", []):
            lines.append(f"  warn {row}")
    for name, path in (report.get("artefacts") or {}).items():
        lines.append(f"wrote {name}: {path}")
    if report.get("audit"):
        lines.append(f"audit: {report['audit']}")
    if report.get("waiver"):
        lines.append(f"WARNING: {report['waiver']} - this issue is NOT releasable")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m nmb.pipeline",
        description="Score, select, draft and render one weekly Nordic Materials Brief issue.",
    )
    p.add_argument("--candidates", default=DEFAULT_CANDIDATES, help="collector output (default: out/candidates.json)")
    p.add_argument("--out", default=DEFAULT_OUT, help="artefact directory (default: out)")
    p.add_argument("--issue-date", default=None, help="YYYY-MM-DD; default: Wednesday after the newest notice")
    p.add_argument("--count", type=int, default=SEL.DEFAULT_COUNT, help="items to select (default 8, brief says 6-10)")
    p.add_argument("--per-bucket-cap", type=int, default=SEL.DEFAULT_PER_BUCKET_CAP)
    p.add_argument("--per-cpv-cap", type=int, default=SEL.DEFAULT_PER_CPV_CAP)
    p.add_argument("--min-score", type=float, default=SEL.DEFAULT_MIN_SCORE)
    p.add_argument("--drafts", default=None, help="JSON of agent-written commentary keyed by candidate id")
    p.add_argument(
        "--exclude",
        action="append",
        default=None,
        metavar="CANDIDATE_ID",
        help="drop this candidate before selection (repeatable, comma-separated accepted); recorded in the audit",
    )
    p.add_argument("--sponsor", default=None, help="sponsor name; renders a labelled block outside every item")
    p.add_argument("--sponsor-copy", default=None, help="one line of sponsor copy (never inside an item)")
    p.add_argument("--edition", type=int, default=1)
    p.add_argument("--published-at", default=None, help="ISO timestamp with offset (default: now)")
    p.add_argument("--docs", default=None, help="directory holding editorial-policy.md and lint-rules.md")
    p.add_argument("--lint-config", default=None, help="JSON config passed through to the lint")
    p.add_argument("--dry-run", action="store_true", help="score, select and draft; write nothing")
    p.add_argument(
        "--allow-lint-unavailable",
        action="store_true",
        help="development only: write artefacts even though nmb.lint is absent (issue is NOT releasable)",
    )
    p.add_argument("--json", action="store_true", help="print the full run report as JSON")
    return p


def main(argv: "list[str] | None" = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):  # pragma: no cover - unusual console
                pass
    args = build_parser().parse_args(argv)
    try:
        result = run(
            candidates_path=args.candidates,
            out_dir=args.out,
            issue_date=args.issue_date,
            count=args.count,
            per_bucket_cap=args.per_bucket_cap,
            per_cpv_cap=args.per_cpv_cap,
            min_score=args.min_score,
            drafts_path=args.drafts,
            exclude=[
                part.strip()
                for value in (args.exclude or [])
                for part in str(value).split(",")
                if part.strip()
            ],
            sponsor=args.sponsor,
            sponsor_copy=args.sponsor_copy,
            edition=args.edition,
            published_at=args.published_at,
            docs_dir=args.docs,
            dry_run=args.dry_run,
            allow_lint_unavailable=args.allow_lint_unavailable,
            lint_config=args.lint_config,
        )
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result.report, indent=2, ensure_ascii=False))
    else:
        print(_human_summary(result.report))
        if result.report.get("error") and not args.json:
            print(f"error: {result.report['error']}", file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
