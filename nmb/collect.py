"""Collector CLI: ``python -m nmb.collect --week YYYY-Www``.

Writes ``out/candidates.json`` — a JSON array of normalized candidates for that
ISO week — and keeps the SQLite store up to date. Re-running the same week adds
zero rows and rewrites a byte-identical candidate file.

Exit codes: 0 success, 1 the primary source (TED) failed or produced nothing,
2 bad arguments.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timezone

from . import db
from .sources import doffin, echa, eurlex, ted

WEEK_PATTERN = re.compile(r"^(\d{4})-W(\d{2})$")
ALL_SOURCES = ("ted", "eurlex", "doffin", "echa")
DEFAULT_DB = os.path.join("data", "nmb.sqlite")
DEFAULT_OUT = os.path.join("out", "candidates.json")


def parse_week(value: str) -> tuple[date, date, str]:
    """``2026-W48`` -> (Monday, Sunday, "2026-W48")."""
    match = WEEK_PATTERN.match(value.strip())
    if not match:
        raise argparse.ArgumentTypeError(
            f"--week must look like 2026-W48 (got {value!r})"
        )
    year, week = int(match.group(1)), int(match.group(2))
    try:
        start = date.fromisocalendar(year, week, 1)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"--week {value!r} is not a valid ISO week: {exc}")
    end = date.fromisocalendar(year, week, 7)
    return start, end, f"{year}-W{week:02d}"


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m nmb.collect",
        description="Collect Nordic materials/manufacturing signals into SQLite "
        "and emit out/candidates.json for one ISO week.",
    )
    parser.add_argument("--week", required=True, type=parse_week, help="ISO week, e.g. 2026-W48")
    parser.add_argument("--db", default=DEFAULT_DB, help=f"SQLite path (default {DEFAULT_DB})")
    parser.add_argument("--out", default=DEFAULT_OUT, help=f"candidate JSON path (default {DEFAULT_OUT})")
    parser.add_argument(
        "--sources",
        default=",".join(ALL_SOURCES),
        help=f"comma-separated subset of {', '.join(ALL_SOURCES)} (default all)",
    )
    parser.add_argument("--max-pages", type=int, default=5, help="max API pages per source (default 5)")
    parser.add_argument("--page-size", type=int, default=250, help="results per page, max 250 (default 250)")
    parser.add_argument("--quiet", action="store_true", help="only print warnings/errors and the summary")
    return parser.parse_args(argv)


def selected_sources(value: str) -> list[str]:
    wanted = [part.strip().lower() for part in value.split(",") if part.strip()]
    unknown = [name for name in wanted if name not in ALL_SOURCES]
    if unknown:
        raise ValueError(f"unknown source(s): {', '.join(unknown)}")
    return wanted


def write_candidates(path: str, candidates: list[dict]) -> None:
    """Write deterministically (fixed key order, LF, trailing newline)."""
    if os.path.isdir(path):
        # --out takes a JSON file, not a directory. Saying so beats "PermissionError:
        # [WinError 5] ... 'out.tmp' -> 'out'", which is what a directory produced.
        raise SystemExit(
            f"error: --out must be a JSON file path, not a directory ({path}). "
            f"Try --out {os.path.join(path, 'candidates.json')}"
        )
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(candidates, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(tmp_path, path)


def main(argv=None) -> int:
    args = parse_args(argv)
    start, end, week = args.week
    start_date, end_date = start.isoformat(), end.isoformat()

    try:
        sources = selected_sources(args.sources)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    def log(message: str) -> None:
        print(message, file=sys.stderr)

    quiet_log = (lambda message: None) if args.quiet else log

    conn = db.connect(args.db)
    db.init_db(conn)

    print(f"Collecting {week} ({start_date}..{end_date}) into {args.db}", file=sys.stderr)
    stats: list[dict] = []

    if "ted" in sources:
        stats.append(
            ted.collect(
                conn,
                week=week,
                start_date=start_date,
                end_date=end_date,
                page_size=args.page_size,
                max_pages=args.max_pages,
                logger=quiet_log,
            )
        )
    if "eurlex" in sources:
        stats.append(
            eurlex.collect(
                conn,
                week=week,
                start_date=start_date,
                end_date=end_date,
                logger=log,
            )
        )
    if "doffin" in sources:
        stats.append(
            doffin.collect(
                conn,
                week=week,
                start_date=start_date,
                end_date=end_date,
                page_size=args.page_size,
                max_pages=args.max_pages,
                logger=log,  # the no-key warning is always shown
            )
        )
    if "echa" in sources:
        stats.append(
            echa.collect(
                conn,
                week=week,
                start_date=start_date,
                end_date=end_date,
                retries=2,
                logger=quiet_log,
            )
        )

    rows = db.week_items(conn, start_date, end_date)
    candidates = db.candidate_payload(rows)
    write_candidates(args.out, candidates)

    totals = db.count_rows(conn, "items")
    raw_total = db.count_rows(conn, "raw_items")
    review_total = db.count_rows(conn, "manual_review")
    retrieved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    print("", file=sys.stderr)
    for entry in stats:
        detail = (
            f"  {entry['source']:<7} {entry['status']:<14} "
            f"fetched={entry['fetched']:<4} new={entry['inserted']:<4} "
            f"dup={entry['duplicates']:<4} skipped={entry['skipped']}"
        )
        if entry["source"] == "echa":
            detail += f" blocked={entry['blocked']} review+={entry['manual_review_new']}"
        if entry["source"] == "eurlex":
            detail += (
                f" not_materials={entry['not_materials']}"
                f" corrigenda={entry['corrigenda']}"
            )
        if entry.get("error"):
            detail += f" error={entry['error']}"
        print(detail, file=sys.stderr)

    print(
        f"\nCandidates for {week}: {len(candidates)} written to {args.out}\n"
        f"DB totals: items={totals} raw_items={raw_total} manual_review={review_total}\n"
        f"Run finished {retrieved_at}",
        file=sys.stderr,
    )
    conn.close()

    ted_entry = next((entry for entry in stats if entry["source"] == "ted"), None)
    if ted_entry is not None and ted_entry["status"] not in ("ok",):
        print("ERROR: primary source TED did not complete successfully", file=sys.stderr)
        return 1
    eurlex_entry = next((entry for entry in stats if entry["source"] == "eurlex"), None)
    if eurlex_entry is not None and eurlex_entry["status"] == "error":
        # A regulation source that fails silently is how a procurement-only issue
        # ships under a masthead that promises regulation coverage.
        print(
            "WARNING: the regulation source (EUR-Lex) failed - check the error above "
            "before the week is built",
            file=sys.stderr,
        )
    if not candidates:
        print("WARNING: no candidates for this week", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
