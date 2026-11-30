"""Build the lint conformance fixtures (docs/lint-rules.md section 9).

The clean issue is one in-memory model, rendered to all three artefacts by the
same functions, so the fixtures cannot disagree with each other.  Every dirty
fixture applies exactly one seeded change to that model or to one rendering.

    python tools/make_lint_fixtures.py            # write tests/fixtures/lint/
    python tools/make_lint_fixtures.py --check    # verify committed fixtures
    python tools/make_lint_fixtures.py --out out   # also write the demo issue

Fixtures:
    F-00  clean issue
    F-01..F-18  one seeded violation each, one rule each
    F-19..F-22  one seeded warning each
    S-00  clean *sponsored* issue (R-14 negative vector)
"""

from __future__ import annotations

import argparse
import copy
import json
import pathlib
import re
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "tests" / "fixtures" / "lint"

ISSUE_DATE = "2026-12-02"
RETRIEVED = "2026-11-30"
PUBLISHED_AT = "2026-12-02T08:00:00+01:00"
SUBJECT = (
    "Nordic Materials Brief - 2026-12-02: ECHA candidate list, rail tender, "
    "capacity, funding call, standard enquiry"
)

DISCLOSURE_BEGIN = "<!-- BEGIN DISCLOSURE -->"
DISCLOSURE_END = "<!-- END DISCLOSURE -->"


def canonical_disclosure(policy_path: pathlib.Path) -> str:
    lines = policy_path.read_text(encoding="utf-8").split("\n")
    starts = [i for i, line in enumerate(lines) if line.strip() == DISCLOSURE_BEGIN]
    ends = [i for i, line in enumerate(lines) if line.strip() == DISCLOSURE_END]
    if len(starts) != 1 or len(ends) != 1:
        raise SystemExit("policy disclosure markers missing or duplicated")
    body = "\n".join(lines[starts[0] + 1 : ends[0]]).strip()
    return body


# --------------------------------------------------------------------------
# The clean issue
# --------------------------------------------------------------------------

ITEMS = [
    {
        "id": ISSUE_DATE + "-01",
        "title": "ECHA adds two substances to the candidate list",
        "bucket": "REG",
        "score": 0.87,
        "score_reason": "Binding notification duty for articles placed on the EU market",
        "commentary": [
            "On 2026-11-26 ECHA added two substances to the candidate list, following a "
            "unanimous vote of the Member State Committee. The entries take effect on "
            "2026-12-01 and trigger notification duties for articles placed on the EU "
            "market after that date.",
            "Suppliers must check whether their articles contain either substance above "
            "0.1 % by weight and, where they do, pass that information down the supply "
            "chain. Requests for information must be answered within 45 days of receipt, "
            "so a declaration process that still cites the previous list needs revision "
            "before the first customer audit.",
            "The next decision point is a third substance drafted for the March 2027 "
            "meeting, per the same statement. Procurement teams should expect updated "
            "declarations from converters in the first quarter of 2027. A declaration that "
            "arrives after the audit date is treated as a gap in the file, and closing "
            "that gap usually means a second visit at the supplier's cost.",
        ],
        "source": {
            "url": "https://echa.europa.eu/candidate-list-table",
            "publisher": "European Chemicals Agency",
            "published_date": "2026-11-26",
            "retrieved_date": RETRIEVED,
            "excerpt": (
                "On 2026-11-26 the Agency added two substances to the candidate list, "
                "following a unanimous vote of the Member State Committee. The entries "
                "take effect on 2026-12-01. Requests for information must be answered "
                "within 45 days. A third substance is scheduled for a decision in "
                "March 2027."
            ),
        },
    },
    {
        "id": ISSUE_DATE + "-02",
        "title": "Rail fastening framework reopened with four lots",
        "bucket": "PROC",
        "score": 0.81,
        "score_reason": "Open framework with a dated bid window and an EEA supply condition",
        "commentary": [
            "The Swedish Transport Administration has reopened framework agreement "
            "712345-2026 for rail fastening systems. The notice covers four lots with an "
            "estimated value of 40 MSEK and closes on 2027-01-15.",
            "Bidders must hold a documented quality system and must be able to supply "
            "from a plant inside the EEA. The award criterion is lowest price per lot, "
            "with no qualitative weighting, so bid preparation cost is the main barrier "
            "for smaller suppliers. Consortia are permitted, but each member must submit "
            "its own declaration of suitability and the lead bidder carries the "
            "performance guarantee.",
            "Firms that already supply rail fasteners to national operators should review "
            "the technical annex before the deadline. The previous agreement expired in "
            "October 2026, and the new lots are drawn to the same geometry, so existing "
            "tooling stays usable. The notice carries no additional environmental "
            "criterion.",
        ],
        "source": {
            "url": "https://ted.europa.eu/en/notice/-/detail/712345-2026",
            "publisher": "Tenders Electronic Daily",
            "published_date": "2026-11-27",
            "retrieved_date": RETRIEVED,
            "excerpt": (
                "Tender 712345-2026: framework agreement for rail fastening systems, four "
                "lots, estimated value 40 MSEK, deadline 2027-01-15. Supply must come "
                "from a plant inside the EEA."
            ),
        },
    },
    {
        "id": ISSUE_DATE + "-03",
        "title": "Acme AB reports a capacity increase at its Gatineau line",
        "bucket": "CAPEX",
        "score": 0.78,
        "score_reason": "Named supplier capacity added in a grade the brief covers",
        "commentary": [
            "Acme AB reported a 40 % capacity increase at its Gavle plant, per its "
            "2026-02-03 statement. Output at the site reached 120,000 t/yr, and the "
            "company attributes the gain to a rebuilt annealing line.",
            "For buyers of cold-rolled strip, the practical effect is a shorter order book "
            "on standard grades from the second quarter of 2027. Qualification of a new "
            "line typically takes six to nine months, so purchasing teams that need a "
            "second source should start audits now rather than at the next contract "
            "renewal. That matters for converters that buy on a quarterly schedule and "
            "hold little stock.",
            "The statement gives no date for the second phase, which covers surface "
            "treatment. Watch the company's quarterly reporting for a start date, and ask "
            "for the tonnage figure before adjusting contracts. Without that figure, treat "
            "the increase as a claim to verify at the next supplier audit.",
        ],
        "source": {
            "url": "https://www.acme.se/press/capacity-increase",
            "publisher": "Acme AB",
            "published_date": "2026-02-03",
            "retrieved_date": RETRIEVED,
            "excerpt": (
                "Acme AB reported a 40 % capacity increase at its Gavle plant, per its "
                "2026-02-03 statement. Output at the site reached 120,000 t/yr. The "
                "company expects the rebuilt line to be qualified by the second quarter "
                "of 2027."
            ),
        },
    },
    {
        "id": ISSUE_DATE + "-04",
        "title": "Nordic Metals AB consolidates output at its Gavle site",
        "bucket": "STRUCT",
        "score": 0.74,
        "score_reason": "Regional mill closure changes who can serve short-run orders",
        "commentary": [
            "Nordic Metals AB reported a 12 % rise in output at its Gävle plant, per its "
            "2026-10-14 filing. The filing links the increase to the closure of a smaller "
            "rolling mill in the same region.",
            "Consolidation of this kind changes who can deliver short-run orders. When a "
            "mill closes, the remaining capacity in a region is concentrated in fewer "
            "sites, and lead times for small batches usually lengthen before they settle. "
            "Buyers with a single qualified supplier should map alternative sites before "
            "the next tender round.",
            "The Gavle site now runs two shifts. The filing does not say whether the closed "
            "mill's staff were transferred, and the regional authority has not published "
            "an updated permit. Both points matter for local supply, because a permit "
            "change can add months before the site can take on new grades.",
        ],
        "source": {
            "url": "https://www.nordicmetals.se/news/2026-10-14-output",
            "publisher": "Nordic Metals AB",
            "published_date": "2026-10-14",
            "retrieved_date": RETRIEVED,
            "excerpt": (
                "Nordic Metals AB reported a 12 % rise in output at its Gavle plant, per "
                "its 2026-10-14 filing. The filing links the increase to the closure of a "
                "smaller rolling mill in the same region."
            ),
        },
    },
    {
        "id": ISSUE_DATE + "-05",
        "title": "Innovation Fund call opens with a 120 MEUR budget",
        "bucket": "FUND",
        "score": 0.71,
        "score_reason": "Dated funding window with eligible cost categories for materials sites",
        "commentary": [
            "The Innovation Fund call has a budget of 120 MEUR and closes on 2027-04-22. "
            "Projects in the materials and manufacturing categories are eligible where "
            "they cut emissions at a single site and reach financial close within 48 "
            "months of the grant agreement.",
            "Applications need a verified baseline, a monitoring plan and a cost "
            "calculation per tonne of avoided carbon. The baseline is the step that most "
            "often delays a submission, because it requires data from an audited "
            "operating year rather than a design study. Budget twelve weeks for that work "
            "if the plant's metering is not already certified.",
            "The call documents include the scoring matrix and the eligible cost "
            "categories. Read both before drafting, since a proposal that fails an "
            "eligibility check is not scored at all. Smaller proposals are handled under a "
            "shorter procedure with two review stages instead of three, and the "
            "documentation set is the same.",
        ],
        "source": {
            "url": "https://cinea.ec.europa.eu/funding/innovation-fund-2026-call",
            "publisher": "European Climate, Infrastructure and Environment Executive Agency",
            "published_date": "2026-11-20",
            "retrieved_date": RETRIEVED,
            "excerpt": (
                "The call has a budget of 120 MEUR and closes on 2027-04-22. Projects must "
                "reach financial close within 48 months of the grant agreement and cut "
                "emissions at a single site."
            ),
        },
    },
    {
        "id": ISSUE_DATE + "-06",
        "title": "Enquiry opens on the revised EN ISO 10993-1",
        "bucket": "STD",
        "score": 0.69,
        "score_reason": "Standard revision with a dated comment window for technical files",
        "commentary": [
            "The draft revision of EN ISO 10993-1 was published for enquiry on 2026-11-18. "
            "The comment period closes on 2027-01-12, and the final text is expected in "
            "the fourth quarter of 2027.",
            "The revision regroups the biological evaluation tests and adds a requirement "
            "to document the rationale for each endpoint that is waived. Laboratories that "
            "report against the current edition will need to reissue test reports where "
            "the rationale is missing, and notified bodies have signalled that they will "
            "ask for the new format at the next surveillance audit.",
            "Members of the national standards body can comment through the usual portal. "
            "Suppliers that cite the standard in a technical file should review the draft "
            "against their current justification before the comment period closes, "
            "because a changed rationale can move an endpoint from waived to tested.",
        ],
        "source": {
            "url": "https://www.sis.se/en/standards/health-care/iso-10993-1/",
            "publisher": "Swedish Institute for Standards",
            "published_date": "2026-11-18",
            "retrieved_date": RETRIEVED,
            "excerpt": (
                "The draft revision of EN ISO 10993-1 was published for enquiry on "
                "2026-11-18; the comment period closes on 2027-01-12."
            ),
        },
    },
]


def clean_model(disclosure: str) -> dict:
    items = copy.deepcopy(ITEMS)
    for item in items:
        if isinstance(item["commentary"], list):
            item["commentary"] = "\n\n".join(item["commentary"])
    return {
        "schema_version": "1.0",
        "issue": {
            "id": ISSUE_DATE,
            "issue_date": ISSUE_DATE,
            "published_at": PUBLISHED_AT,
            "language": "en",
            "subject": SUBJECT,
            "disclosure": disclosure,
            "sponsor": None,
            "edition": 1,
        },
        "items": items,
    }


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def citation(item: dict) -> str:
    source = item.get("source") or {}
    url = (source.get("url") or "").strip()
    retrieved = (source.get("retrieved_date") or "").strip()
    if not url:
        return ""
    if not retrieved:
        return "Source: %s" % url
    return "Source: %s (retrieved %s)" % (url, retrieved)


def _suffix(item: dict, index: int) -> str:
    item_id = item.get("id") or ""
    tail = item_id.rsplit("-", 1)[-1] if "-" in item_id else ""
    return tail if len(tail) == 2 and tail.isdigit() else "%02d" % (index + 1)


def render_md(model: dict, disclosure: str, *, items: list[dict] | None = None, footer: bool = True) -> str:
    issue = model["issue"]
    items = model["items"] if items is None else items
    lines = [
        "# Nordic Materials Brief - %s" % issue["issue_date"],
        "",
        "Issue %d - %d items - compiled from public sources"
        % (issue.get("edition", 1), len(model["items"])),
        "",
    ]
    sponsor = issue.get("sponsor")
    if sponsor:
        lines.extend(["Sponsored: %s" % sponsor, ""])
    for index, item in enumerate(items):
        lines.append("## %s. %s" % (_suffix(item, index), item["title"]))
        lines.append("")
        for paragraph in item["commentary"].split("\n\n"):
            lines.extend([paragraph, ""])
        line = citation(item)
        if line:
            lines.extend([line, ""])
    if footer:
        lines.extend(["---", "", disclosure, ""])
    return "\n".join(lines)


def render_html(model: dict, disclosure: str, *, items: list[dict] | None = None, footer: bool = True) -> str:
    issue = model["issue"]
    items = model["items"] if items is None else items
    p = 'style="margin:0 0 12px;font:16px/24px Georgia,serif;color:#1a1a1a"'
    h2 = 'style="margin:0 0 8px;font:600 20px/26px Georgia,serif;color:#111"'
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        "<title>Nordic Materials Brief - %s</title>" % issue["issue_date"],
        "</head>",
        '<body style="margin:0;padding:0;background:#f4f4f2">',
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">',
        "<tr><td align=\"center\">",
        '<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" '
        'style="width:600px;max-width:600px;background:#ffffff">',
        "<tr><td style=\"padding:24px 24px 8px\">",
        '<h1 style="margin:0 0 8px;font:600 26px/32px Georgia,serif;color:#111">'
        "Nordic Materials Brief - %s</h1>" % issue["issue_date"],
        "<p %s>Issue %d - %d items - compiled from public sources</p>"
        % (p, issue.get("edition", 1), len(model["items"])),
        "</td></tr>",
    ]
    sponsor = issue.get("sponsor")
    if sponsor:
        out.extend(
            [
                '<tr><td style="padding:8px 24px">',
                "<p %s>Sponsored: %s</p>" % (p, sponsor),
                "</td></tr>",
            ]
        )
    for index, item in enumerate(items):
        out.append(
            '<tr><td data-item-id="%s" style="padding:16px 24px">' % item["id"]
        )
        out.append("<h2 %s>%s. %s</h2>" % (h2, _suffix(item, index), item["title"]))
        for paragraph in item["commentary"].split("\n\n"):
            out.append("<p %s>%s</p>" % (p, paragraph))
        source = item.get("source") or {}
        url = (source.get("url") or "").strip()
        retrieved = (source.get("retrieved_date") or "").strip()
        if url:
            if retrieved:
                out.append(
                    '<p %s>Source: <a href="%s" style="color:#0b5c8a">%s</a> (retrieved %s)</p>'
                    % (p, url, url, retrieved)
                )
            else:
                out.append('<p %s>Source: <a href="%s" style="color:#0b5c8a">%s</a></p>' % (p, url, url))
        else:
            out.append('<p %s>No citation available for this item.</p>' % p)
        out.append("</td></tr>")
    if footer:
        out.extend(
            [
                '<tr><td data-disclosure="true" style="padding:24px;border-top:1px solid #d8d8d4">',
                '<p style="margin:0;font:13px/19px Georgia,serif;color:#555">%s</p>' % disclosure,
                "</td></tr>",
            ]
        )
    out.extend(
        [
            "</table>",
            "</td></tr>",
            "</table>",
            "</body>",
            "</html>",
            "",
        ]
    )
    return "\n".join(out)


def artefacts(model: dict, disclosure: str) -> tuple[str, str, str]:
    return (
        json.dumps(model, indent=2, ensure_ascii=False) + "\n",
        render_md(model, disclosure),
        render_html(model, disclosure),
    )


# --------------------------------------------------------------------------
# Seeded changes
# --------------------------------------------------------------------------


def _set_last_sentence(model: dict, index: int, sentence: str) -> dict:
    paragraphs = model["items"][index]["commentary"].split("\n\n")
    paragraphs[-1] = (paragraphs[-1].rstrip() + " " + sentence).strip()
    model["items"][index]["commentary"] = "\n\n".join(paragraphs)
    return model


def _replace_last_sentence(model: dict, index: int, sentence: str) -> dict:
    paragraphs = model["items"][index]["commentary"].split("\n\n")
    parts = re.split(r"(?<=[.!?])\s+", paragraphs[-1].strip())
    parts[-1] = sentence
    paragraphs[-1] = " ".join(parts)
    model["items"][index]["commentary"] = "\n\n".join(paragraphs)
    return model


FIXTURES: list[tuple[str, str, str]] = []  # (name, rule, description)


def build(disclosure: str) -> dict[str, tuple[str, str, str]]:
    """Return {fixture_name: (json, md, html)}."""
    out: dict[str, tuple[str, str, str]] = {}

    clean = clean_model(disclosure)
    out["F-00"] = artefacts(clean, disclosure)

    def prose(name: str, index: int, sentence: str, replace: bool = True) -> None:
        model = clean_model(disclosure)
        if replace:
            _replace_last_sentence(model, index, sentence)
        else:
            _set_last_sentence(model, index, sentence)
        out[name] = artefacts(model, disclosure)

    prose("F-01", 0, "Dr Ingrid Almgren said the deadline stands.")
    prose("F-02", 0, "The new line outperforms the older process on yield.")
    prose("F-03", 0, "We recommend the low-carbon grade for structural use.")
    prose("F-04", 2, "Acme AB is well-positioned for the new threshold.")
    prose("F-05", 0, "The plant is the largest in the Nordic region.")
    prose("F-11", 0, "The plant will reportedly close in 2027.")
    prose("F-19", 4, "The funding is a game-changing moment for the region.")

    model = clean_model(disclosure)
    model["items"][1]["source"]["url"] = ""
    out["F-06"] = artefacts(model, disclosure)

    model = clean_model(disclosure)
    model["items"][2]["source"]["retrieved_date"] = None
    out["F-07"] = artefacts(model, disclosure)

    model = clean_model(disclosure)
    model["items"][2]["source"]["retrieved_date"] = "30 November 2026"
    out["F-08"] = artefacts(model, disclosure)

    model = clean_model(disclosure)
    model["items"][3]["source"]["url"] = "https://bit.ly/3xYzAbC"
    out["F-09"] = artefacts(model, disclosure)

    model = clean_model(disclosure)
    model["items"][4]["source"]["url"] = "https://www.linkedin.com/posts/acme_capacity-123"
    out["F-10"] = artefacts(model, disclosure)

    # F-12: footer removed from md and html, disclosure emptied in json.
    model = clean_model(disclosure)
    model["issue"]["disclosure"] = ""
    out["F-12"] = (
        json.dumps(model, indent=2, ensure_ascii=False) + "\n",
        render_md(model, disclosure, footer=False),
        render_html(model, disclosure, footer=False),
    )

    # F-13: one character inside the disclosure, in all three artefacts.
    altered = disclosure.replace("Gothenburg - an industry role", "Gothenburg, an industry role")
    model = clean_model(altered)
    out["F-13"] = (
        json.dumps(model, indent=2, ensure_ascii=False) + "\n",
        render_md(model, altered),
        render_html(model, altered),
    )

    # F-14: a sponsor with no label block.
    model = clean_model(disclosure)
    model["issue"]["sponsor"] = "Acme AB"
    out["F-14"] = artefacts(model, disclosure)

    # F-15: unknown bucket.
    model = clean_model(disclosure)
    model["items"][0]["bucket"] = "MARKET"
    out["F-15"] = artefacts(model, disclosure)

    # F-16: item 06 removed from the HTML rendering only.
    model = clean_model(disclosure)
    json_text, md_text, _ = artefacts(model, disclosure)
    out["F-16"] = (json_text, md_text, render_html(model, disclosure, items=model["items"][:5]))

    # F-17: duplicate item id (md/html headings follow the id suffix).
    model = clean_model(disclosure)
    model["items"][2]["id"] = model["items"][1]["id"]
    out["F-17"] = artefacts(model, disclosure)

    # F-18: the source object itself is gone.
    model = clean_model(disclosure)
    json_text, md_text, html_text = artefacts(model, disclosure)
    del model["items"][0]["source"]
    out["F-18"] = (
        json.dumps(model, indent=2, ensure_ascii=False) + "\n",
        md_text,
        html_text,
    )

    # F-20: commentary cut to 90 words.
    model = clean_model(disclosure)
    words = model["items"][0]["commentary"].split()
    model["items"][0]["commentary"] = " ".join(words[:90])
    out["F-20"] = artefacts(model, disclosure)

    # F-21: a number that is not in the excerpt.
    model = clean_model(disclosure)
    model["items"][0]["commentary"] = model["items"][0]["commentary"].replace("0.1 %", "0.9 %")
    out["F-21"] = artefacts(model, disclosure)

    # F-22: retrieval 30 days before the issue date.
    model = clean_model(disclosure)
    model["items"][0]["source"]["retrieved_date"] = "2026-11-02"
    out["F-22"] = artefacts(model, disclosure)

    # S-00: clean issue with a correctly labelled sponsor.
    model = clean_model(disclosure)
    model["issue"]["sponsor"] = "Nordic Steel Group AB"
    out["S-00"] = artefacts(model, disclosure)

    return out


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


def write_fixtures(target: pathlib.Path, disclosure: str) -> int:
    built = build(disclosure)
    for name, (json_text, md_text, html_text) in built.items():
        directory = target / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "issue.json").write_text(json_text, encoding="utf-8")
        (directory / "issue.md").write_text(md_text, encoding="utf-8")
        (directory / "issue.html").write_text(html_text, encoding="utf-8")
    return len(built)


def check_fixtures(target: pathlib.Path, disclosure: str) -> list[str]:
    stale: list[str] = []
    built = build(disclosure)
    for name, texts in built.items():
        for filename, text in zip(("issue.json", "issue.md", "issue.html"), texts):
            path = target / name / filename
            if not path.exists():
                stale.append("%s/%s missing" % (name, filename))
                continue
            if path.read_text(encoding="utf-8") != text:
                stale.append("%s/%s differs" % (name, filename))
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--policy", default=str(REPO_ROOT / "docs" / "editorial-policy.md"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--demo", default=None, help="also write the clean issue to this directory")
    args = parser.parse_args(argv)

    disclosure = canonical_disclosure(pathlib.Path(args.policy))
    target = pathlib.Path(args.out)

    if args.check:
        stale = check_fixtures(target, disclosure)
        if stale:
            for line in stale:
                print("stale: %s" % line, file=sys.stderr)
            return 1
        print("ok: %d fixture issues match the generator" % len(build(disclosure)))
        return 0

    written = write_fixtures(target, disclosure)
    print("wrote %d fixture issues to %s" % (written, target))

    if args.demo:
        out_dir = pathlib.Path(args.demo)
        out_dir.mkdir(parents=True, exist_ok=True)
        json_text, md_text, html_text = artefacts(clean_model(disclosure), disclosure)
        (out_dir / "issue.json").write_text(json_text, encoding="utf-8")
        (out_dir / "issue.md").write_text(md_text, encoding="utf-8")
        (out_dir / "issue.html").write_text(html_text, encoding="utf-8")
        print("wrote demo issue to %s" % out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
