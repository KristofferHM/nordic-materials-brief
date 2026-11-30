"""Render the three artefacts from one in-memory issue model.

Contract: editorial-policy.md §8 (human-visible shape) and lint-rules.md §4
(``issue.json`` schema). The disclosure string is passed in from the policy file;
it is never written here (lint-rules.md §3.7: no second copy).

Everything the lint parses is produced here exactly once:

* Markdown: ``# Nordic Materials Brief - <date>``, items ``## <nn>. <title>``,
  the citation line as the item's last line, ``---``, then the disclosure as the
  final single-line paragraph.
* HTML: presentation tables only, inline CSS, 600px container, one
  ``data-item-id`` per item, the disclosure as a single ``<p>`` inside
  ``data-disclosure="true"``, anchor text equal to the URL.
* JSON: the normative schema, plus audit-only extras (``additionalProperties`` is
  unconstrained by the contract).

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Iterable

SCHEMA_VERSION = "1.0"


# --------------------------------------------------------------------------- #
# model
# --------------------------------------------------------------------------- #


def citation_line(url: str, retrieved: str) -> str:
    """The one permitted citation format (policy §3.2), byte for byte."""
    return f"Source: {url} (retrieved {retrieved})"


def build_item(
    *,
    item_id: str,
    title: str,
    bucket: str,
    commentary: str,
    url: str,
    publisher: str,
    published_date: "str | None",
    retrieved_date: str,
    excerpt: str,
    score: float,
    score_reason: str,
    candidate_id: str,
    commentary_words: int,
    commentary_origin: str,
) -> dict:
    return {
        "id": item_id,
        "title": title,
        "bucket": bucket,
        "commentary": commentary,
        "source": {
            "url": url,
            "publisher": publisher,
            "published_date": published_date or None,
            "retrieved_date": retrieved_date,
            "excerpt": excerpt,
        },
        "score": round(float(score), 3),
        "score_reason": score_reason,
        "candidate_id": candidate_id,
        "commentary_words": commentary_words,
        "commentary_origin": commentary_origin,
    }


def build_issue(
    *,
    issue_date: str,
    published_at: str,
    disclosure: str,
    items: Iterable[dict],
    edition: int = 1,
    sponsor: "str | None" = None,
    sponsor_copy: "str | None" = None,
) -> dict:
    item_list = list(items)
    subject = f"Nordic Materials Brief - {issue_date}"
    issue = {
        "schema_version": SCHEMA_VERSION,
        "issue": {
            "id": issue_date,
            "issue_date": issue_date,
            "published_at": published_at,
            "language": "en",
            "subject": subject,
            "disclosure": disclosure,
            "sponsor": sponsor or None,
            "edition": edition,
        },
        "items": item_list,
    }
    if sponsor and sponsor_copy:
        issue["issue"]["sponsor_copy"] = sponsor_copy
    return issue


# --------------------------------------------------------------------------- #
# markdown
# --------------------------------------------------------------------------- #


def render_markdown(issue: dict) -> str:
    meta = issue["issue"]
    items = issue["items"]
    lines: list[str] = [
        f"# Nordic Materials Brief - {meta['issue_date']}",
        "",
        f"Issue {meta['edition']} - {len(items)} items - compiled from public sources",
        "",
    ]
    sponsor = meta.get("sponsor")
    if sponsor:
        lines += [f"Sponsored: {sponsor}", ""]
        if meta.get("sponsor_copy"):
            lines += [meta["sponsor_copy"], ""]

    for item in items:
        number = item["id"].rsplit("-", 1)[-1]
        lines.append(f"## {number}. {item['title']}")
        lines.append("")
        for paragraph in item["commentary"].split("\n\n"):
            if paragraph.strip():
                lines += [paragraph.strip(), ""]
        lines.append(citation_line(item["source"]["url"], item["source"]["retrieved_date"]))
        lines.append("")

    lines += ["---", "", meta["disclosure"], ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# html
# --------------------------------------------------------------------------- #

_BODY = "margin:0;padding:0;background:#f3f3f0;"
_SANS = "font-family:Arial,Helvetica,sans-serif;"
_SERIF = "font-family:Georgia,'Times New Roman',serif;"


def _esc(text: str) -> str:
    return html.escape(text or "", quote=False)


def render_html(issue: dict) -> str:
    meta = issue["issue"]
    items = issue["items"]
    sponsor = meta.get("sponsor")

    rows: list[str] = []
    rows.append(
        '<tr><td style="padding:26px 28px 4px 28px;'
        + _SERIF
        + 'font-size:22px;line-height:1.3;color:#141414;">'
        + _esc(f"Nordic Materials Brief - {meta['issue_date']}")
        + "</td></tr>"
    )
    rows.append(
        '<tr><td style="padding:0 28px 20px 28px;'
        + _SANS
        + 'font-size:12px;line-height:1.5;color:#6a6a6a;">'
        + _esc(f"Issue {meta['edition']} - {len(items)} items - compiled from public sources")
        + "</td></tr>"
    )

    if sponsor:
        rows.append(
            '<tr><td style="padding:0 28px 20px 28px;'
            + _SANS
            + 'font-size:13px;line-height:1.5;color:#4a4a4a;border-top:1px solid #e2e2dd;border-bottom:1px solid #e2e2dd;padding-top:14px;">'
            + _esc(f"Sponsored: {sponsor}")
            + (("<br>" + _esc(meta["sponsor_copy"])) if meta.get("sponsor_copy") else "")
            + "</td></tr>"
        )

    for item in items:
        number = item["id"].rsplit("-", 1)[-1]
        paragraphs = "".join(
            '<p style="margin:0 0 12px 0;' + _SANS + 'font-size:15px;line-height:1.55;color:#1f1f1f;">'
            + _esc(p.strip())
            + "</p>"
            for p in item["commentary"].split("\n\n")
            if p.strip()
        )
        rows.append(
            '<tr><td data-item-id="'
            + _esc(item["id"])
            + '" style="padding:20px 28px 4px 28px;border-top:1px solid #e2e2dd;">'
            + '<h2 style="margin:0 0 10px 0;'
            + _SERIF
            + 'font-size:18px;line-height:1.3;color:#141414;">'
            + _esc(f"{number}. {item['title']}")
            + "</h2>"
            + paragraphs
            + '<p style="margin:0 0 14px 0;'
            + _SANS
            + 'font-size:12px;line-height:1.5;color:#5b5b5b;">Source: '
            + '<a href="'
            + _esc(item["source"]["url"])
            + '" style="color:#1a5f9e;text-decoration:underline;">'
            + _esc(item["source"]["url"])
            + "</a> (retrieved "
            + _esc(item["source"]["retrieved_date"])
            + ")</p>"
            + "</td></tr>"
        )

    rows.append(
        '<tr><td data-disclosure="true" style="padding:18px 28px 26px 28px;border-top:2px solid #cfcfc8;">'
        '<p style="margin:0;' + _SANS + 'font-size:11px;line-height:1.55;color:#6a6a6a;">'
        + meta["disclosure"]
        + "</p></td></tr>"
    )

    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_esc(meta['subject'])}</title>\n"
        "</head>\n"
        f'<body style="{_BODY}">\n'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
        'style="background:#f3f3f0;">\n'
        '<tr><td align="center" style="padding:22px 12px;">\n'
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" '
        'style="width:600px;max-width:600px;background:#ffffff;">\n'
        + "\n".join(rows)
        + "\n</table>\n</td></tr>\n</table>\n</body>\n</html>\n"
    )


# --------------------------------------------------------------------------- #
# json + files
# --------------------------------------------------------------------------- #


def render_json(issue: dict) -> str:
    return json.dumps(issue, indent=2, ensure_ascii=False) + "\n"


def write_artefacts(issue: dict, out_dir: "str | Path") -> dict[str, Path]:
    """Write issue.md / issue.html / issue.json atomically (temp file + replace)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    payloads = {
        "issue.md": render_markdown(issue),
        "issue.html": render_html(issue),
        "issue.json": render_json(issue),
    }
    written: dict[str, Path] = {}
    for name, body in payloads.items():
        target = out / name
        tmp = out / (name + ".tmp")
        tmp.write_text(body, encoding="utf-8", newline="\n")
        tmp.replace(target)
        written[name] = target
    return written


def disclosure_from(issue: dict) -> str:
    return issue["issue"]["disclosure"]


def html_disclosure_text(html_text: str) -> str:
    """Text of the element carrying data-disclosure="true" (lint-rules.md §3.5)."""
    m = re.search(r'data-disclosure="true"[^>]*>(.*?)</t[dh]>', html_text, re.DOTALL)
    if not m:
        return ""
    inner = re.sub(r"<[^>]*>", "", m.group(1))
    return html.unescape(inner).strip()
