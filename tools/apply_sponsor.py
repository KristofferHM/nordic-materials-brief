"""Merge the sponsor slot into a frozen issue, re-render, re-run the gate.

This is the *only* supported way to put a sponsor into an issue. It exists so the
separation the commercial plan calls COI-1 holds mechanically, not by promise:

* the input is the finished editorial ``issue.json`` (scoring and commentary are
  already frozen and written to disk);
* this tool never reads ``out/candidates.json``, ``out/scoring.json`` or the
  drafts file, and never writes to them;
* it cannot reorder, add, drop or rewrite an item: the item list is round-tripped
  and its SHA-256 is compared before and after the merge, and the tool exits
  non-zero if it changed.

Slot file (``sponsor_slot.<issue_date>.json``)::

    {
      "sponsor": "Nordic Steel Group AB",
      "copy": "Paid placement by Nordic Steel Group AB. One sponsor per issue.
               This slot does not affect which items we select or what we say
               about them."
    }

``headline``, ``body``, ``cta``, ``logo`` and ``url`` are accepted and recorded
in the audit, but this renderer prints one line (name + copy). Do not sell a
clickable CTA until ``nmb/render.py`` supports one.

Exit codes: 0 merged and gate green (or no slot file, nothing written);
1 the gate returned a ``fail`` violation; 2 usage/input error or the item list
changed; 3 the gate could not run (never a pass).

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # allow ``python tools/apply_sponsor.py`` from anywhere
    sys.path.insert(0, str(ROOT))

from nmb import render  # noqa: E402
from nmb.lintgate import PASS, describe, run_gate  # noqa: E402
from nmb.policy import Policy  # noqa: E402

COPY_MAX = 320
NAME_MAX = 80


class SlotError(ValueError):
    pass


def items_digest(items: list) -> str:
    body = json.dumps(items, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def load_slot(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SlotError(f"cannot read slot file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SlotError(f"slot file {path} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise SlotError(f"slot file {path} must hold a JSON object")

    name = str(raw.get("sponsor") or "").strip()
    if not name:
        raise SlotError("slot file needs a non-empty 'sponsor'")
    if "\n" in name or "\r" in name:
        raise SlotError("'sponsor' must be a single line")
    if len(name) > NAME_MAX:
        raise SlotError(f"'sponsor' is {len(name)} characters, limit {NAME_MAX}")

    copy_line = raw.get("copy")
    if copy_line is None and isinstance(raw.get("body"), str):
        copy_line = raw["body"]
    copy_line = str(copy_line or "").strip()
    if copy_line and ("\n" in copy_line or "\r" in copy_line):
        raise SlotError("'copy' must be a single line (the renderer prints one line)")
    if len(copy_line) > COPY_MAX:
        raise SlotError(f"'copy' is {len(copy_line)} characters, limit {COPY_MAX}")
    if "Sponsored:" in copy_line:
        # R-14 requires the label exactly once outside every item.
        raise SlotError("'copy' must not contain 'Sponsored:' - the label is rendered by the tool")

    return {"sponsor": name, "copy": copy_line, "raw": raw}


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def merge(*, issue_path: Path, out_dir: Path, slot_path: Path, docs_dir=None) -> int:
    try:
        issue = json.loads(issue_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot read issue JSON {issue_path}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(issue, dict) or not isinstance(issue.get("items"), list):
        print(f"error: {issue_path} is not an issue document", file=sys.stderr)
        return 2

    issue_date = issue.get("issue", {}).get("issue_date")
    if not issue_date:
        print(f"error: {issue_path} has no issue.issue_date", file=sys.stderr)
        return 2

    if not slot_path.is_file():
        print(
            f"no sponsor slot for {issue_date} ({slot_path} not found) - "
            "issue unchanged, nothing written",
            file=sys.stderr,
        )
        return 0

    try:
        slot = load_slot(slot_path)
    except SlotError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    existing = issue.get("issue", {}).get("sponsor")
    if existing and existing != slot["sponsor"]:
        print(
            f"error: issue already carries sponsor {existing!r}; refusing to replace it",
            file=sys.stderr,
        )
        return 2

    before = items_digest(issue["items"])
    frozen_path = out_dir / "issue.frozen.json"
    if not frozen_path.exists():
        _write(frozen_path, render.render_json(copy.deepcopy(issue)))

    merged = copy.deepcopy(issue)
    merged["issue"]["sponsor"] = slot["sponsor"]
    if slot["copy"]:
        merged["issue"]["sponsor_copy"] = slot["copy"]
    else:
        merged["issue"].pop("sponsor_copy", None)

    after = items_digest(merged["items"])
    if before != after:
        print("error: item list changed during the sponsor merge - refusing to write", file=sys.stderr)
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    md_path, html_path = out_dir / "issue.md", out_dir / "issue.html"
    _write(md_path, render.render_markdown(merged))
    _write(html_path, render.render_html(merged))
    _write(issue_path, render.render_json(merged))

    policy = Policy(docs_dir)
    gate = run_gate(
        issue_path,
        md_path,
        html_path,
        policy_path=policy.policy_file,
    )
    blocking = [describe(v) for v in gate.blocking]
    warnings = [describe(v) for v in gate.warnings]
    for row in blocking:
        print(f"FAIL {row}", file=sys.stderr)
    for row in warnings:
        print(f"warn {row}", file=sys.stderr)

    audit = {
        "issue_date": issue_date,
        "sponsor": slot["sponsor"],
        "slot_file": str(slot_path),
        "slot_sha256": hashlib.sha256(slot_path.read_bytes()).hexdigest(),
        "slot_fields_recorded_not_rendered": sorted(
            k for k in slot["raw"] if k not in ("sponsor", "copy", "body")
        ),
        "items_sha256_before": before,
        "items_sha256_after": after,
        "items_unchanged": before == after,
        "lint_status": gate.status,
        "lint_detail": gate.detail,
        "blocking": blocking,
        "warnings": warnings,
    }
    _write(out_dir / "sponsor_audit.json", json.dumps(audit, indent=2, ensure_ascii=False) + "\n")

    print(
        f"sponsor: {slot['sponsor']}\n"
        f"items unchanged: {before == after} ({before[:16]})\n"
        f"lint: {gate.status} - {gate.detail}\n"
        f"wrote {md_path}, {html_path}, {issue_path}, {out_dir / 'sponsor_audit.json'}",
        file=sys.stderr,
    )
    if gate.status == PASS and not blocking:
        return 0
    if blocking:
        return 1
    return 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python tools/apply_sponsor.py",
        description="Merge the sponsor slot into a frozen issue and re-run the pre-send lint.",
    )
    p.add_argument("--issue", default="out/issue.json", help="frozen editorial issue (default out/issue.json)")
    p.add_argument("--out", default=None, help="artefact directory (default: directory of --issue)")
    p.add_argument(
        "--slot",
        default=None,
        help="slot JSON (default: <out>/sponsor_slot.<issue_date>.json)",
    )
    p.add_argument("--docs", default=None, help="directory holding editorial-policy.md and lint-rules.md")
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):  # pragma: no cover - unusual console
                pass
    args = build_parser().parse_args(argv)
    issue_path = Path(args.issue)
    out_dir = Path(args.out) if args.out else issue_path.parent or Path(".")
    if args.slot:
        slot_path = Path(args.slot)
    else:
        try:
            issue_date = json.loads(issue_path.read_text(encoding="utf-8"))["issue"]["issue_date"]
        except (OSError, json.JSONDecodeError, KeyError):
            print(f"error: cannot read issue date from {issue_path}", file=sys.stderr)
            return 2
        slot_path = out_dir / f"sponsor_slot.{issue_date}.json"
    return merge(
        issue_path=issue_path,
        out_dir=out_dir,
        slot_path=slot_path,
        docs_dir=args.docs,
    )


if __name__ == "__main__":
    raise SystemExit(main())
