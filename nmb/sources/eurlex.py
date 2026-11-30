"""EUR-Lex / Publications Office Cellar SPARQL — EU legal acts (unauthenticated).

Endpoint: ``POST https://publications.europa.eu/webapi/rdf/sparql`` with
``format=application/sparql-results+json``. No key, no account, no registration.

Verified live 2026-11-30 against the 2026-W48 window (counts are what the
endpoint returned that day): 41 sector-3 works carry a document date inside
2026-11-23..2026-11-29 and 26 of them have an English title expression.

Two requests, not one
---------------------
The obvious single query — date filter plus the English-title join — is what was
written first, and it is unusable in practice: the expression join is evaluated
corpus-wide, so the same query returned in 40 s once and timed out past 240 s on
the next run. Split into a cheap date scan of the works and a second query that
asks for the titles of *named* works (``VALUES ?work { … }``), the same week costs
5 s + 0.2 s. The adapter therefore issues two requests.

Cellar traps found by probing
-----------------------------
* A typed literal in a triple pattern matches nothing
  (``cdm:resource_legal_id_celex "32023R0956"`` → 0 rows); ``FILTER(STR(…) = …)``
  finds the work. Every filter here wraps the value in ``STR()``.
* ``cdm:work_date_publication`` and the OJ resource's
  ``publication_general_date_publication`` are not populated for recently
  published acts. The date used is ``cdm:work_date_document`` — the date printed
  on the act ("… of 25 November 2026 …"). The printed OJ day can be one later:
  2026/2593 was in OJ L of 26.11.2026 while the act carries 25.11.2026.
  ``docs/runbook.md`` Appendix F records the difference rather than hiding it.
* Wrapping the expression join in ``OPTIONAL`` (or matching a CELEX with a
  ``VALUES`` literal) silently returns nothing. The title join is required and is
  keyed on the work URI.

What is kept: acts whose English title carries a materials or substance-control
signal (REACH/SVHC, RoHS, ELV, CBAM, ESPR, chemicals, biocides, metals,
minerals, polymers, batteries, recycling, waste, packaging, …). Foreign-policy
and institutional acts that merely contain a material word ("chemical weapons",
sanctions "restrictive measures") are dropped, and corrigenda are dropped: they
correct a text, they do not change a rule.

The canonical link is the EUR-Lex CELEX page. EUR-Lex answers automated clients
with HTTP 202 and an empty body (a bot wall); this collector never reads that
page, it cites it, and every field comes from the Cellar API above.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime, timezone

from .. import db, taxonomy
from ..http import FetchError, fetch as default_fetch

API_URL = "https://publications.europa.eu/webapi/rdf/sparql"
EURLEX_URL = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"
ENGLISH = "http://publications.europa.eu/resource/authority/language/ENG"
MAX_ROWS = 500
TITLE_BATCH = 120
MAX_TITLE = 300
MAX_SUMMARY = 1200
PREFIXES = (
    "PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>\n"
    "PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n"
)

#: A materials or substance-control signal in the act's English title.
MATERIAL_TERMS = (
    # the five regimes the brief names, plus their base acts
    "reach", "svhc", "rohs", "elv", "cbam", "espr", "ecodesign", "eco-design",
    "carbon border adjustment",
    "1907/2006", "2011/65", "2000/53", "2023/956", "2024/1781", "2023/1542",
    # substance control. "authorisation" and "restriction" are deliberately not
    # terms of their own: they also head GMO, fishing and sanction decisions, and
    # every REACH/RoHS/biocide act names its base regulation in the title anyway.
    "substance", "chemical", "hazardous", "persistent organic pollutant",
    "biocidal", "biocide",
    "plant protection product", "mercury", "cadmium", "creosote", "pfas",
    "asbestos", "endocrine disruptor", "classification, labelling and packaging",
    # materials and the product forms that carry them
    "steel", "aluminium", "aluminum", "copper", "nickel", "zinc", "alloy",
    "cement", "clinker", "gypsum", "glass", "ceramic", "refractory",
    "plastic", "polymer", "rubber", "textile", "leather", "timber", "pulp",
    "paper", "battery", "batteries", "magnet", "rare earth",
    "critical raw material", "raw material", "recycl", "waste", "scrap",
    "packaging", "composite", "insulation", "coating", "fertiliser",
    "fertilizer", "biofuel", "tyre", "construction product", "energy labelling",
    "energy label", "semiconductor", "photovoltaic", "heat pump",
    "end-of-life vehicle", "vehicle type-approval", "motor vehicle",
    "fluorinated", "ozone-depleting", "ship recycling",
)

#: Titles that carry a material word but are not materials regulation.
NOT_MATERIALS = (
    "restrictive measures",
    "common foreign and security policy",
    "military",
    "naval",
    "diplomatic academy",
    "chemical weapons",
    "opcw",
    "terroris",
    "nuclear-test-ban",
    "ctbto",
    "european central bank",
    "rules of procedure",
    "appointment of",
    "staff regulations",
    "privileges and immunities",
    "financial regulation",
    "budget",
)

#: Short names for the regime an act belongs to, matched against its title.
#: These read as the category segment of the item headline ("EU – chemicals
#: regulation – …"), so they are plain noun phrases rather than acronyms: the
#: template drafter lowercases the first character of that segment.
TOPICS = (
    ("carbon border adjustment", ("2023/956", "carbon border adjustment")),
    ("ecodesign", ("2024/1781", "ecodesign", "eco-design", "sustainable products")),
    ("chemicals regulation", ("1907/2006", "reach")),
    ("hazardous substances", ("2011/65", "rohs")),
    ("end-of-life vehicles", ("2000/53", "end-of-life vehicle")),
    ("batteries regulation", ("2023/1542",)),
)

ACT_TYPES = {
    "R": "Regulation",
    "L": "Directive",
    "D": "Decision",
    "H": "Recommendation",
    "M": "Merger decision",
}

_CORRIGENDUM = re.compile(r"^corrigendum\b", re.IGNORECASE)
_CELEX_CORRIGENDUM = re.compile(r"R\(\d{2}\)$")

#: Acronyms and short nouns that must match exactly: "reach" must not match
#: "reaching" (a decision), and "elv" must not match inside another word.
EXACT_TERMS = frozenset({"reach", "svhc", "rohs", "elv", "cbam", "espr"})


def _term_pattern(term: str) -> str:
    """Whole-word (or whole-phrase) matcher, tolerant of plurals and inflections."""
    escaped = re.escape(term).replace(r"\ ", r"[\s\u2011-]+")
    suffix = "" if term in EXACT_TERMS else r"(?:s|es|ed|ing)?"
    return r"(?<![a-z0-9])" + escaped + suffix + r"(?![a-z0-9])"


_MATERIAL_PATTERNS = tuple(re.compile(_term_pattern(t), re.IGNORECASE) for t in MATERIAL_TERMS)
_DENY_PATTERNS = tuple(re.compile(_term_pattern(t), re.IGNORECASE) for t in NOT_MATERIALS)


def build_date_query(start_date: str, end_date: str) -> str:
    """SPARQL for the legislation works dated inside one ISO week.

    Cheap: it touches only the work's CELEX, date and type. Titles come from
    :func:`build_title_query`, which is the part that is expensive to join here
    (see the module docstring). The filters compare ``STR()`` values because the
    endpoint does not match typed literals in a triple pattern.
    """
    return (
        PREFIXES
        + "SELECT ?work ?celex ?date ?type WHERE {\n"
        "  ?work cdm:resource_legal_id_celex ?celex .\n"
        '  FILTER(STRSTARTS(STR(?celex), "3"))\n'
        "  ?work cdm:work_date_document ?date .\n"
        f'  FILTER(STR(?date) >= "{start_date}" && STR(?date) <= "{end_date}")\n'
        "  OPTIONAL { ?work cdm:resource_legal_type ?type }\n"
        "} ORDER BY ?date ?celex\n"
        f"LIMIT {MAX_ROWS}"
    )


def build_title_query(works) -> str:
    """SPARQL for the English titles of the given work URIs (``VALUES`` join)."""
    values = " ".join(f"<{uri}>" for uri in works)
    return (
        PREFIXES
        + "SELECT ?work ?title WHERE {\n"
        f"  VALUES ?work {{ {values} }}\n"
        "  ?expr cdm:expression_belongs_to_work ?work ;\n"
        f"        cdm:expression_uses_language <{ENGLISH}> ;\n"
        "        cdm:expression_title ?title .\n"
        "}"
    )


def is_materials_act(title: str) -> bool:
    """True when the act's own title carries a materials or substance signal."""
    text = (title or "").strip()
    if not text:
        return False
    if any(pattern.search(text) for pattern in _DENY_PATTERNS):
        return False
    return any(pattern.search(text) for pattern in _MATERIAL_PATTERNS)


def is_corrigendum(celex: str, title: str) -> bool:
    return bool(_CORRIGENDUM.match(title or "")) or bool(_CELEX_CORRIGENDUM.search(celex or ""))


def topic_label(title: str) -> str:
    """Short regime name the title names (CBAM, REACH, RoHS, …), else ''."""
    low = (title or "").lower()
    for label, needles in TOPICS:
        for needle in needles:
            if re.fullmatch(r"[a-z]+", needle):
                if re.search(r"(?<![a-z])" + needle + r"(?![a-z])", low):
                    return label
            elif needle in low:
                return label
    return ""


def act_type_label(celex: str, title: str) -> str:
    """``Regulation`` / ``Directive`` / ``Implementing regulation`` / … from CELEX + title."""
    letter = (celex or "")[5:6].upper()
    base = ACT_TYPES.get(letter, "Legal act")
    head = (title or "")[:80].lower()
    for prefix, kind in (
        ("implementing regulation", "Implementing regulation"),
        ("delegated regulation", "Delegated regulation"),
        ("implementing decision", "Implementing decision"),
        ("delegated decision", "Delegated decision"),
        ("implementing directive", "Implementing directive"),
        ("delegated directive", "Delegated directive"),
    ):
        if prefix in head:
            return kind
    return base


def _clean(text: str) -> str:
    # The Cellar titles carry non-breaking spaces around dates and numbers.
    return " ".join((text or "").replace("\xa0", " ").split())


def _value(row: dict, key: str) -> str:
    node = (row or {}).get(key) or {}
    return _clean(str(node.get("value") or ""))


def parse_rows(payload: dict) -> list[dict]:
    """Normalize the date query: ``[{work, celex, date, type}]`` sorted by CELEX."""
    bindings = (((payload or {}).get("results") or {}).get("bindings")) or []
    by_celex: dict[str, dict] = {}
    for row in bindings:
        celex = _value(row, "celex")
        work = _value(row, "work")
        if not celex or not work:
            continue
        by_celex.setdefault(
            celex,
            {
                "work": work,
                "celex": celex,
                "date": _value(row, "date")[:10],
                "type": _value(row, "type"),
            },
        )
    return [by_celex[celex] for celex in sorted(by_celex)]


def parse_titles(payload: dict) -> dict[str, str]:
    """Normalize the title query: ``{work_uri: longest English title}``."""
    bindings = (((payload or {}).get("results") or {}).get("bindings")) or []
    titles: dict[str, str] = {}
    for row in bindings:
        work = _value(row, "work")
        title = _value(row, "title")
        if not work or not title:
            continue
        if len(title) > len(titles.get(work, "")):
            titles[work] = title
    return titles


def merge_acts(rows: list[dict], titles: dict[str, str]) -> list[dict]:
    """Join the date rows and the titles into one record per CELEX, sorted."""
    acts = [
        {
            "celex": row["celex"],
            "date": row["date"],
            "type": row.get("type", ""),
            "title": titles.get(row.get("work", ""), ""),
        }
        for row in rows
    ]
    acts.sort(key=lambda act: act["celex"])
    return acts


def act_to_item(
    act: dict, *, week: str | None = None, retrieved_at: str = ""
) -> dict | None:
    """Normalize one legal act. Returns None when the record is not usable."""
    celex = (act.get("celex") or "").strip()
    title = _clean(act.get("title"))
    published = (act.get("date") or "").strip()[:10]
    if not celex or not title or not published:
        return None

    label = act_type_label(celex, title)
    topic = topic_label(title)
    head = topic or label
    # The engine reads "<country> – <category> – <subject>" out of the title
    # (nmb/candidates.py::parse_title); the subject is the act's own title,
    # verbatim, so nothing is paraphrased on the way in.
    item_title = f"EU \u2013 {head} \u2013 {title}"[:MAX_TITLE]
    # The summary is the act's own English title and nothing else: it is the only
    # verbatim source text the Cellar record carries, and the drafter quotes the
    # first sentence of the summary. Collector metadata here would be published as
    # if the source had said it.
    summary = title[:MAX_SUMMARY]

    return {
        "source": "eurlex",
        "source_id": celex,
        "title": item_title,
        "summary_raw": summary,
        "source_url": EURLEX_URL.format(celex=urllib.parse.quote(celex, safe="()")),
        "published_date": published,
        "country": "EU",
        "category_hint": taxonomy.classify(title, source="eurlex"),
        "retrieved_at": retrieved_at,
        "week": week,
    }


def _post(fetch, query: str, *, timeout: float, retries: int, logger) -> "dict | None":
    """POST one SPARQL query; returns the parsed payload, or None on failure."""
    body = urllib.parse.urlencode(
        {"query": query, "format": "application/sparql-results+json"}
    ).encode("utf-8")
    try:
        result = fetch(
            API_URL,
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/sparql-results+json",
            },
            timeout=timeout,
            retries=retries,
        )
    except FetchError as exc:
        logger(f"ERROR: EUR-Lex SPARQL failed: HTTP {exc.status}: {exc.detail[:200]}")
        return None
    try:
        return json.loads(result.body.decode("utf-8", "replace"))
    except json.JSONDecodeError as exc:
        logger(f"ERROR: EUR-Lex SPARQL returned invalid JSON: {exc}")
        return None


def collect(
    conn,
    *,
    week: str,
    start_date: str,
    end_date: str,
    fetch=None,
    timeout: float = 120.0,
    retries: int = 2,
    fetched_at: str | None = None,
    logger=print,
) -> dict:
    """Fetch one week of EU legal acts into SQLite. Idempotent by design."""
    fetch = fetch or default_fetch
    fetched_at = fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stats = {
        "source": "eurlex",
        "status": "ok",
        "fetched": 0,
        "inserted": 0,
        "duplicates": 0,
        "skipped": 0,
        "not_materials": 0,
        "no_title": 0,
        "corrigenda": 0,
        "error": "",
    }

    dated = _post(
        fetch, build_date_query(start_date, end_date),
        timeout=timeout, retries=retries, logger=logger,
    )
    if dated is None:
        stats["status"] = "error"
        stats["error"] = "the date query failed (see the ERROR line above)"
        return stats

    rows = parse_rows(dated)
    stats["fetched"] = len(rows)
    if len(rows) >= MAX_ROWS:
        logger(
            f"WARNING: EUR-Lex returned the {MAX_ROWS}-row cap for {week}; "
            "later acts in the week may be missing"
        )
    if not rows:
        stats["status"] = "no_acts"
        logger(
            f"NOTE: EUR-Lex has no indexed legal act dated {start_date}..{end_date} yet "
            "(the Official Journal is indexed with a lag); nothing to collect for this week"
        )
        return stats

    titles: dict[str, str] = {}
    works = [row["work"] for row in rows]
    for start in range(0, len(works), TITLE_BATCH):
        payload = _post(
            fetch, build_title_query(works[start : start + TITLE_BATCH]),
            timeout=timeout, retries=retries, logger=logger,
        )
        if payload is None:
            stats["status"] = "error"
            stats["error"] = "the English-title query failed (see the ERROR line above)"
            return stats
        titles.update(parse_titles(payload))
    if not titles:
        # Every work in the week came back without an English title, which is a
        # query problem (language URI, or the endpoint returning an empty result),
        # not a quiet week. Say so instead of reporting a clean zero.
        logger(
            f"WARNING: EUR-Lex returned {len(rows)} works for {week} but no English "
            "title for any of them - check the title query before trusting a zero count"
        )

    for act in merge_acts(rows, titles):
        celex = act["celex"]
        if is_corrigendum(celex, act["title"]):
            stats["corrigenda"] += 1
            stats["skipped"] += 1
            continue
        if not act["title"]:
            stats["no_title"] += 1
            stats["skipped"] += 1
            continue
        if not is_materials_act(act["title"]):
            stats["not_materials"] += 1
            stats["skipped"] += 1
            continue
        item = act_to_item(act, week=week, retrieved_at=fetched_at)
        if item is None:
            stats["skipped"] += 1
            continue
        if not (start_date <= item["published_date"] <= end_date):
            stats["skipped"] += 1
            continue
        db.insert_raw(
            conn,
            source="eurlex",
            source_id=celex,
            payload=act,
            fetched_at=fetched_at,
            week=week,
        )
        outcome = db.insert_item(conn, **item)
        if outcome == "inserted":
            stats["inserted"] += 1
        else:
            stats["duplicates"] += 1

    conn.commit()
    return stats
