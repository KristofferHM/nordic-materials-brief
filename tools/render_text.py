"""Render ``out/issue.txt`` - the plain-text part of the email.

The HTML file is pasted into the list tool's Custom HTML editor; this file is
pasted into its plain-text editor, and is also the fallback body when the HTML
campaign cannot be used. It is built from the same ``issue.json``, so it cannot
drift from the checked artefacts.

Checks before exit 0: the disclosure appears verbatim, every item's source URL
appears verbatim, and every item id appears. Exit 1 if any check fails.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

WIDTH = 68


def _rule(char: str = "-") -> str:
    return char * WIDTH


def render_text(issue: dict) -> str:
    meta = issue["issue"]
    items = issue["items"]
    out: list[str] = [
        f"NORDIC MATERIALS BRIEF - {meta['issue_date']}",
        f"Issue {meta.get('edition', 1)} - {len(items)} items - compiled from public sources",
        "",
    ]

    sponsor = meta.get("sponsor")
    if sponsor:
        out.append(f"Sponsored: {sponsor}")
        if meta.get("sponsor_copy"):
            out.append(str(meta["sponsor_copy"]))
        out.append(_rule())
        out.append("")

    for item in items:
        number = item["id"].rsplit("-", 1)[-1]
        out.append(f"{number}. {item['title']}")
        out.append("")
        for paragraph in str(item["commentary"]).split("\n\n"):
            text = paragraph.strip()
            if text:
                out.append(text)
                out.append("")
        source = item["source"]
        out.append(f"Source: {source['url']} (retrieved {source['retrieved_date']})")
        out.append("")

    out.append(_rule())
    out.append("")
    out.append(str(meta["disclosure"]))
    out.append("")
    return "\n".join(out)


def check(issue: dict, text: str) -> list[str]:
    problems: list[str] = []
    disclosure = str(issue["issue"]["disclosure"])
    if disclosure not in text:
        problems.append("disclosure is not verbatim in the plain-text body")
    if text.count(disclosure) != 1:
        problems.append(f"disclosure appears {text.count(disclosure)} times, expected 1")
    for item in issue["items"]:
        url = item["source"]["url"]
        if url not in text:
            problems.append(f"{item['id']}: source URL missing from the plain-text body")
        if item["id"].rsplit("-", 1)[-1] not in text:
            problems.append(f"{item['id']}: item number missing from the plain-text body")
        if not str(item["commentary"]).strip():
            problems.append(f"{item['id']}: empty commentary")
    sponsor = issue["issue"].get("sponsor")
    if sponsor:
        if f"Sponsored: {sponsor}" not in text:
            problems.append("sponsor label missing from the plain-text body")
    elif "Sponsored:" in text:
        problems.append("unsponsored issue contains a 'Sponsored:' label")
    return problems


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):  # pragma: no cover
                pass
    p = argparse.ArgumentParser(
        prog="python tools/render_text.py",
        description="Render the plain-text email body from a finished issue.json.",
    )
    p.add_argument("--issue", default="out/issue.json")
    p.add_argument("--out", default="out/issue.txt")
    args = p.parse_args(argv)

    try:
        issue = json.loads(Path(args.issue).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot read {args.issue}: {exc}", file=sys.stderr)
        return 2

    body = render_text(issue)
    problems = check(issue, body)
    if problems:
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(body, encoding="utf-8", newline="\n")
    tmp.replace(target)
    print(
        f"wrote {target}: {len(body)} chars, {len(body.splitlines())} lines, "
        f"{len(issue['items'])} items, disclosure ok",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
