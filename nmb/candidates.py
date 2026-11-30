"""Candidate records: validation, title anatomy, headlines and source excerpts.

The input is ``out/candidates.json`` from the collector (task t_eae47670). Each
element carries exactly nine keys::

    {id, source, source_url, published_date, title, summary_raw, country,
     category_hint, retrieved_at}

A TED title has the shape ``"<Country> – <CPV category> – <subject>"``. The
renderer needs the three parts separately: the country for the headline, the CPV
category as the English anchor of the item, and the subject as the filer wrote
it. Everything here is derived from those fields only - nothing is fetched and
nothing is inferred.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import unicodedata
from pathlib import Path

REQUIRED_FIELDS = (
    "id",
    "source",
    "source_url",
    "published_date",
    "title",
    "summary_raw",
    "country",
    "category_hint",
    "retrieved_at",
)

SOURCE_PUBLISHERS = {
    "ted": "Tenders Electronic Daily (TED), EU Publications Office",
    "doffin": "Doffin, Norwegian public procurement portal",
    "echa": "European Chemicals Agency (ECHA)",
    "eurlex": "EUR-Lex, Official Journal of the European Union (Publications Office)",
}

COUNTRY_NAMES = {
    "SE": "Sweden",
    "NO": "Norway",
    "DK": "Denmark",
    "FI": "Finland",
    "EU": "EU",
}

_TITLE_SPLIT = re.compile(r"\s+[\u2013\u2014]\s+|\s+-\s+")
_REF_RE = re.compile(r"/(\d{4,}-\d{4})(?:[/?#]|$)")


class CandidateError(ValueError):
    """A candidate row is missing a field or carries an unusable value."""


def load_candidates(path: "str | Path") -> list[dict]:
    """Read and validate the collector's candidate set."""
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CandidateError(f"cannot read candidates file {p}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise CandidateError(f"candidates file {p} is not valid JSON: {exc}") from exc
    if not isinstance(raw, list):
        raise CandidateError(f"candidates file {p} must hold a JSON array")
    out: list[dict] = []
    for i, row in enumerate(raw):
        if not isinstance(row, dict):
            raise CandidateError(f"candidates[{i}] is not an object")
        missing = [f for f in REQUIRED_FIELDS if f not in row]
        if missing:
            raise CandidateError(f"candidates[{i}] missing fields: {', '.join(missing)}")
        for key in REQUIRED_FIELDS:
            if not isinstance(row[key], str):
                raise CandidateError(f"candidates[{i}].{key} must be a string")
        if not row["title"].strip():
            raise CandidateError(f"candidates[{i}].title is empty")
        out.append(row)
    if not out:
        raise CandidateError(f"candidates file {p} holds no rows")
    return out


def parse_title(title: str) -> tuple[str, str, str]:
    """Split a notice title into (country token, CPV category, subject)."""
    parts = [p.strip() for p in _TITLE_SPLIT.split(title.strip(), maxsplit=2)]
    while len(parts) < 3:
        parts.append("")
    return parts[0], parts[1], parts[2]


def ascii_fold(text: str) -> str:
    """Fold accents for comparison keys only; never for published text."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def country_name(code: str, title: str = "") -> str:
    """English country name for the headline, from the country code."""
    if code in COUNTRY_NAMES:
        return COUNTRY_NAMES[code]
    token = parse_title(title)[0]
    return token or code


def notice_ref(url: str) -> str:
    """The notice reference embedded in the source URL, or '' when absent."""
    m = _REF_RE.search(url or "")
    return m.group(1) if m else ""


def retrieved_date(candidate: dict) -> str:
    """UTC calendar date of retrieval (policy §3.3), as YYYY-MM-DD."""
    raw = (candidate.get("retrieved_at") or "").strip()
    if not raw:
        return ""
    try:
        stamp = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(_dt.timezone.utc)
    return stamp.date().isoformat()


def published_date(candidate: dict) -> str:
    raw = (candidate.get("published_date") or "").strip()
    try:
        return _dt.date.fromisoformat(raw).isoformat()
    except ValueError:
        return ""


def headline(candidate: dict) -> str:
    """An English, ASCII-hyphen headline built only from the notice's own parts.

    ``"<Country> - <CPV category>: <subject>"`` when the subject is English, and
    ``"<Country> - <CPV category> (notice <ref>)"`` when it is filed in a Nordic
    language, so the issue stays English without translating the filer's words.
    """
    country, cpv, subject = parse_title(candidate["title"])
    name = country_name(candidate.get("country", ""), candidate["title"])
    cpv = cpv.replace("\u2013", "-").strip()
    subject = subject.replace("\u2013", "-").strip()
    ref = notice_ref(candidate.get("source_url", ""))
    if not cpv:
        cpv = "public procurement notice"
    if _looks_english(subject) and len(subject) >= 12:
        text = f"{name} - {cpv}: {_truncate(subject, 96)}"
    elif ref:
        text = f"{name} - {cpv} (notice {ref})"
    else:
        text = f"{name} - {cpv}"
    return re.sub(r"\s{2,}", " ", text).strip()


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + " ..."


def _looks_english(text: str) -> bool:
    if not text:
        return False
    low = " " + text.lower() + " "
    cues = (" the ", " and ", " of ", " for ", " with ", " to ", " in ", " a ", " an ", " by ", " on ", " from ")
    return sum(low.count(c) for c in cues) >= 2


def source_excerpt(candidate: dict, limit: int = 1200) -> str:
    """A verbatim excerpt of the cited page for offline numeric traceability.

    ``issue.json`` requires ``source.excerpt`` (lint-rules.md §4) so that R-19 can
    check numbers without a network call. The excerpt is the notice reference and
    publication date as the portal displays them in the notice header, followed by
    the notice title and the filer's summary text verbatim. Nothing is paraphrased
    and nothing is added beyond the separators.
    """
    ref = notice_ref(candidate.get("source_url", ""))
    date = published_date(candidate)
    head = " ".join(x for x in (ref, date) if x)
    body = (candidate.get("summary_raw") or "").strip() or candidate["title"].strip()
    text = f"{head}. {candidate['title'].strip()}. {body}" if head else f"{candidate['title'].strip()}. {body}"
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        cut = text[: limit - 4]
        cut = cut.rsplit(" ", 1)[0]
        text = cut + " ..."
    return text


def publisher(candidate: dict) -> str:
    source = (candidate.get("source") or "").lower()
    if source in SOURCE_PUBLISHERS:
        return SOURCE_PUBLISHERS[source]
    host = re.sub(r"^https?://", "", candidate.get("source_url", "")).split("/")[0]
    return host or source


def dedupe_key(candidate: dict) -> frozenset[str]:
    """Token bag for near-duplicate notices (same subject, re-published).

    TED republishes the same subject as a "second time publication" or under a new
    notice id. Tokens are accent-folded, lowercased, stop-worded and crudely
    stemmed so that those variants collapse to the same bag.
    """
    title = ascii_fold(candidate["title"]).lower()
    tokens = set()
    for token in re.split(r"[^a-z0-9]+", title):
        if len(token) < 3 or token in _DEDUPE_STOP:
            continue
        if token.endswith("s") and len(token) > 4:
            token = token[:-1]
        tokens.add(token)
    return frozenset(tokens)


#: Words that carry no identity in a notice title (they recur across unrelated
#: notices, and TED's republication wording lives entirely in them).
_DEDUPE_STOP = frozenset(
    {
        "and", "the", "for", "with", "part", "second", "time", "publication",
        "procurement", "purchase", "contract", "agreement", "framework",
        "notice", "tender", "service", "services", "supply", "delivery",
        "incl", "including", "associated", "related", "various", "miscellaneous",
    }
)
