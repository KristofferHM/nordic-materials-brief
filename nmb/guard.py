"""Advisory pre-render screen, driven by the normative rule registry.

The pipeline needs to know, *before* it renders, whether a headline or a draft
sentence would be rejected by the pre-send lint - otherwise it would emit an
issue that is guaranteed to fail the gate. This module answers that question for
the prose rules by reading the patterns out of ``docs/lint-rules.md`` section 6.

It is deliberately **not** the lint:

* it implements only the prose detectors (R-01..R-05, R-11, R-17) and the URL
  checks (R-09/R-10) that a *candidate* can be screened for;
* it never decides whether an issue goes out - ``nmb.lint.check`` does that, and
  the pipeline always calls it;
* it contains no lexicon of its own. Every pattern, stoplist and person cue is
  loaded from the registry, so the screen cannot drift from the specification
  (lint-rules.md §3.7: no second copy).

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import re
from typing import Iterable, NamedTuple

SCREEN_RULES = ("R-01", "R-02", "R-03", "R-04", "R-05", "R-11", "R-17")
FAIL_RULES = ("R-01", "R-02", "R-03", "R-04", "R-05", "R-11")

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_URL_RE = re.compile(r"https?://\S+")
_PUBLIC_URL_RE = re.compile(
    r"^https?://[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,}"
    r"(?::\d{1,5})?(?:/[^\s]*)?$"
)
_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "ow.ly", "buff.ly", "goo.gl")
_LOOPBACK = ("localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]")


class Hit(NamedTuple):
    rule_id: str
    severity: str
    match: str
    sentence: str

    def __str__(self) -> str:
        return f"{self.rule_id} '{self.match}' in: {self.sentence}"


def sentences(text: str) -> list[str]:
    """Split into sentences with the same splitter the blocking gate uses.

    Delegated to :func:`nmb.lint.iter_sentences` rather than re-implemented. The two
    used to be separate copies of the same regex, which is a drift bug waiting to
    happen: the screen would pass a sentence the gate then failed, or reject one it
    would have kept. ``lint-rules.md`` §3.6 is normative in one place only, and its
    deviation D-4 (a lone capital initial does not end a sentence, so ``J. Smith``
    stays visible to the named-individual detector) applies to both callers.

    The import is local because ``nmb.lint`` is the heavyweight module and only the
    screen needs it; a module-level import would make every scoring run pay for it.
    """
    from . import lint as _lint

    normalised = _lint.normalise_newlines(text or "")
    return [piece.strip() for piece, _offset in _lint.iter_sentences(normalised) if piece.strip()]


def url_problems(url: str, registry: "dict | None" = None) -> list[str]:
    """Return R-09 style problems for a single URL (empty list = acceptable)."""
    problems: list[str] = []
    token = (url or "").strip()
    if not token:
        return ["no URL"]
    if not _PUBLIC_URL_RE.match(token):
        problems.append("not a well-formed public http(s) URL")
    if "@" in token:
        problems.append("embedded credentials")
    host = ""
    m = re.match(r"^https?://([^/:?#]+)", token)
    if m:
        host = m.group(1).lower()
    if host in _LOOPBACK:
        problems.append(f"loopback host {host}")
    for short in _SHORTENERS:
        if host == short or host.endswith("." + short):
            problems.append(f"URL shortener {host}")
    return problems


def is_aggregator(url: str, registry: "dict | None" = None) -> bool:
    """True when the URL host is on the registry's aggregator list."""
    hosts = tuple((registry or {}).get("aggregator_hosts") or ())
    m = re.match(r"^https?://([^/:?#]+)", (url or "").strip())
    if not m or not hosts:
        return False
    host = m.group(1).lower()
    return any(host == h or host.endswith("." + h) for h in hosts)


class Guard:
    """Prose screen built from the normative registry."""

    def __init__(self, registry: dict):
        self.registry = registry
        self.rules = {r["id"]: r for r in registry.get("rules", [])}
        stoplists = registry.get("stoplists") or {}
        self._suppress_first = {w.lower() for w in stoplists.get("suppress_first") or ()}
        self._suppress_second = {w.lower() for w in stoplists.get("suppress_second") or ()}
        self._head_nouns = {w.lower() for w in stoplists.get("head_nouns") or ()}
        self._person_cues = tuple(w.lower() for w in stoplists.get("person_cues") or ())

        self._regex: dict[str, list[re.Pattern[str]]] = {}
        for rule_id in ("R-02", "R-03", "R-05", "R-11", "R-17"):
            rule = self.rules.get(rule_id) or {}
            patterns = (rule.get("detector") or {}).get("patterns") or []
            self._regex[rule_id] = [re.compile(p, re.IGNORECASE) for p in patterns]

        person = (self.rules.get("R-01") or {}).get("detector") or {}
        subs = {s["name"]: s for s in person.get("subdetectors") or []}
        self._d1 = re.compile(subs["D1_title_prefix"]["pattern"]) if "D1_title_prefix" in subs else None
        self._d2 = re.compile(subs["D2_initials"]["pattern"]) if "D2_initials" in subs else None
        self._d3 = re.compile(subs["D3_bare_pair"]["pattern"]) if "D3_bare_pair" in subs else None
        self._d2_prefixes = tuple(subs.get("D2_initials", {}).get("suppress_prefixes") or ())
        self._d2_roman = set(subs.get("D2_initials", {}).get("suppress_single_initial_in") or ())

        company = (self.rules.get("R-04") or {}).get("detector") or {}
        self._company_re = (
            re.compile(company["company_pattern"]) if company.get("company_pattern") else None
        )
        self._evaluative_re = (
            re.compile(company["evaluative_pattern"], re.IGNORECASE)
            if company.get("evaluative_pattern")
            else None
        )

    # -- individual detectors ------------------------------------------------

    def _person_hits(self, sentence: str) -> list[str]:
        text = _URL_RE.sub(" ", sentence)
        found: list[str] = []

        if self._d1 is not None:
            for m in self._d1.finditer(text):
                found.append(m.group(0))

        if self._d2 is not None:
            for m in self._d2.finditer(text):
                tok = m.group(0).strip()
                if any(tok.startswith(p) for p in self._d2_prefixes):
                    continue
                initials = re.findall(r"[A-Z]\.", tok)
                if len(initials) == 1 and initials[0][0] in self._d2_roman:
                    continue
                before = text[: m.start()]
                if re.search(r"[A-Z][a-z]+\s+$", before):
                    continue
                found.append(tok)

        if self._d3 is not None and any(cue in sentence.lower() for cue in self._person_cues):
            for m in self._d3.finditer(text):
                first = (m.group(1) or "").lower()
                second = (m.group(3) or "").lower()
                if first in self._suppress_first or second in self._suppress_second:
                    continue
                after = text[m.end() :]
                nxt = re.match(r"\s+(\S+)", after)
                if nxt and nxt.group(1)[:1].isupper():
                    continue
                window = after.split()[:3]
                if any(w.strip(".,;:()").lower() in self._head_nouns for w in window):
                    continue
                found.append(m.group(0).strip())

        return found

    # -- public surface ------------------------------------------------------

    def scan(self, text: str, rule_ids: Iterable[str] = SCREEN_RULES) -> list[Hit]:
        """Return every screen hit in ``text``, one per rule per sentence."""
        wanted = tuple(rule_ids)
        hits: list[Hit] = []
        for sentence in sentences(text or ""):
            if "R-01" in wanted:
                for match in self._person_hits(sentence):
                    hits.append(Hit("R-01", "fail", match, sentence))
            if "R-04" in wanted and self._company_re and self._evaluative_re:
                company = self._company_re.search(sentence)
                evaluative = self._evaluative_re.search(sentence)
                if company and evaluative:
                    hits.append(Hit("R-04", "fail", company.group(0), sentence))
            for rule_id in ("R-02", "R-03", "R-05", "R-11", "R-17"):
                if rule_id not in wanted:
                    continue
                for pattern in self._regex.get(rule_id, ()):
                    m = pattern.search(sentence)
                    if m:
                        severity = (self.rules.get(rule_id) or {}).get("severity", "fail")
                        hits.append(Hit(rule_id, severity, m.group(0), sentence))
                        break
        return hits

    def fail_hits(self, text: str) -> list[Hit]:
        return [h for h in self.scan(text) if h.severity == "fail" and h.rule_id in FAIL_RULES]

    def clean(self, text: str) -> bool:
        return not self.fail_hits(text)
