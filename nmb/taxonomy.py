"""The six-bucket item taxonomy for Nordic Materials Brief.

The bucket identifiers below are the contract between the collector
(``items.category_hint`` / ``candidates.json.category_hint``) and the editorial
pipeline (which tags every selected item). They mirror the six item types
specified in ``docs/editorial-policy.md`` (task t_700d7cfd):

=====================  ==========================================================
bucket id              definition
=====================  ==========================================================
regulation             EU/national materials regulation — REACH/SVHC, RoHS, ELV,
                       CBAM, ESPR
procurement            public procurement of materials and services
capacity_investment    capacity and investment decisions
funding                funding programmes
standards              standards revisions
market_structure       market-structure shifts
=====================  ==========================================================

Keep these ids stable: downstream code, the lint step and rendered issues key
off them. Classification is a *hint* for the scorer — never a verdict.
"""

from __future__ import annotations

import re

BUCKETS = {
    "regulation": "EU/national materials regulation (REACH/SVHC, RoHS, ELV, CBAM, ESPR)",
    "procurement": "Public procurement of materials and services",
    "capacity_investment": "Capacity and investment decisions",
    "funding": "Funding programmes",
    "standards": "Standards revisions",
    "market_structure": "Market-structure shifts",
}

BUCKET_IDS = tuple(BUCKETS)

#: Default bucket for anything pulled from a procurement feed.
DEFAULT_PROCUREMENT = "procurement"
#: Default bucket for anything pulled from a regulatory feed.
DEFAULT_REGULATION = "regulation"

#: Source-level defaults applied before any keyword rule.
SOURCE_DEFAULTS = {
    "ted": DEFAULT_PROCUREMENT,
    "doffin": DEFAULT_PROCUREMENT,
    "echa": DEFAULT_REGULATION,
    "eurlex": DEFAULT_REGULATION,
}

#: Sources whose records are legal instruments by construction. Their bucket is
#: the source default and no keyword rule may override it: an act of the
#: Official Journal is regulation whatever its title happens to mention.
LEGAL_INSTRUMENT_SOURCES = ("echa", "eurlex")

# Ordered keyword rules. First match wins, so put the narrowest pattern first.
# Every pattern is a genuine content signal, not a guess about intent: these
# terms appear in notice titles/summaries when the item really is of that type.
_KEYWORD_RULES = (
    (
        "standards",
        (
            r"\ben\s?iso\s?\d+",
            r"\biso\s?\d{3,5}\b",
            r"\bcen(?:elec)?\b",
            r"\bharmoni[sz]ed standard",
            r"\bstandard(?:s)? (?:revision|update|amendment|draft)\b",
            r"\btechni(?:cal|que) specification",
        ),
    ),
    (
        "funding",
        (
            r"\bcall for proposals?\b",
            r"\bgrant(?:s)? (?:scheme|programme|program|agreement|funding)\b",
            r"\bfunding (?:programme|program|call|round|scheme)\b",
            r"\binnovations?fonden\b",
            r"\bhorizon europe\b",
            r"\binnovation fund\b",
            r"\bvinnova\b",
            r"\beureka\b",
            r"\bsubsid(?:y|ies|ised|ized)\b",
        ),
    ),
    (
        "capacity_investment",
        (
            r"\bgiga\s?factory\b",
            r"\b(?:new|second) (?:plant|factory|production line|production facility)\b",
            r"\bcapacity (?:expansion|increase|investment|build-?out)\b",
            r"\bexpand(?:ing|s)? (?:its |the |production ){0,2}capacity\b",
            r"\bgreenfield\b",
            r"\bbrownfield\b",
            r"\binvestment of (?:eur|sek|nok|dkk|msek|meur)? ?\d",
        ),
    ),
    (
        "market_structure",
        (
            r"\bmerger\b",
            # "acquisition of" alone is not a corporate action: a TED notice for
            # "the acquisition of a Leica LMD7 laser microdissection system" matched
            # the bare phrase and was drafted as a market-structure change, citing a
            # competition-authority case file that did not exist (found 2026-12-05).
            # The object has to name an undertaking's business or a legal-form entity.
            r"\bacquisition of (?:the )?(?:[a-z0-9&.'\-]+ ){0,6}?"
            r"(?:business|operations|shares|stake|subsidiary|division|assets)\b",
            r"\bacquisition of (?:[a-z0-9&.'\-]+ ){0,4}?"
            r"(?:gmbh|ag|ab|asa|oy|oyj|a/s|nv|bv|plc|ltd|limited|inc)\b",
            r"\bdivest(?:ment|s|ing)?\b",
            r"\btakeover\b",
            r"\bjoint venture\b",
            r"\bmarket share\b",
            r"\bplant closure\b",
            r"\brestructuring\b",
            r"\bconsolidation of\b",
        ),
    ),
)

_COMPILED = tuple(
    (bucket, tuple(re.compile(p, re.IGNORECASE) for p in patterns))
    for bucket, patterns in _KEYWORD_RULES
)


def classify(text: str, source: str = "", default: str | None = None) -> str:
    """Return a bucket id for ``text`` (title + summary), never ``None``.

    Source default applies first (ECHA rows are regulatory by construction);
    otherwise the first matching keyword rule wins, and an unmatched item falls
    back to the source default, or to ``procurement`` when the source is unknown.
    """
    fallback = default or SOURCE_DEFAULTS.get(source, DEFAULT_PROCUREMENT)
    if source in LEGAL_INSTRUMENT_SOURCES:
        return DEFAULT_REGULATION
    haystack = (text or "").lower()
    for bucket, patterns in _COMPILED:
        for pattern in patterns:
            if pattern.search(haystack):
                return bucket
    return fallback


def is_valid_bucket(bucket: str) -> bool:
    return bucket in BUCKETS
