"""Pre-send compliance lint for the Nordic Materials Brief.

Implements docs/lint-rules.md version 1.0: 22 rules (18 ``fail``, 4 ``warn``)
over the three rendered artefacts of one issue (``issue.json``, ``issue.md``,
``issue.html``).  Python 3.10 standard library only, offline, deterministic.

Public surface
--------------
``check(issue_json, issue_md, issue_html, policy_path=None, config=None)``
    -> ``list[Violation]``, the form the render pipeline calls in-process.
``run(...)``
    -> ``Report`` with counts, exit code and the decomposed findings used by
    ``--json``.
``check_texts(json_text, md_text, html_text, ...)``
    -> ``list[Violation]`` for a renderer that holds the artefacts in memory.

CLI::

    python -m nmb.lint [--policy PATH] [--config PATH] [--json] \
        ISSUE_JSON ISSUE_MD ISSUE_HTML

Exit codes: 0 = no ``fail`` violation, 1 = at least one ``fail`` violation,
2 = usage / I/O / policy error (never a content verdict).

Implementation notes that the specification leaves to this file
---------------------------------------------------------------
D-1 (R-14 vs the canonical disclosure).  Policy section 7.4 says the string
``Sponsored`` must not appear when ``issue.sponsor`` is null, while the
mandatory disclosure paragraph itself contains "Sponsored placements, where
present, are labelled as sponsorship".  Both cannot hold for an unsponsored
issue.  The canonical disclosure is therefore excluded from the R-14 scan: an
altered disclosure is R-13's finding, and the disclosure is the one place the
publication must be allowed to mention sponsorship.

D-2 (R-16 disclosure parity).  R-16 compares disclosure *presence* across
artefacts, so it reports divergence (present in one, absent in another) and
stays silent when all three artefacts lack it - that uniform absence is R-12's
finding, which keeps the two rules independently triggerable (section 9).

D-3 (R-22 scope).  Section 4 says the hand-rolled validation is normative for
"type, required fields and patterns".  Length bounds, enums and the contents of
``items[].source`` belong to R-06, R-07, R-08, R-09, R-15, R-18 and R-21, so
R-22 does not duplicate them; that is what makes the section 9 fixtures fire
exactly one rule each.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, NamedTuple, Sequence
from urllib.parse import urlsplit

from .lint_rules import (
    AGGREGATOR_HOSTS,
    CONFIG_DEFAULTS,
    LEXICONS,
    RULE_BY_ID,
    RULES,
    SCOPE_EXCLUSIONS,
    STOPLISTS,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_POLICY = REPO_ROOT / "docs" / "editorial-policy.md"

ARTEFACT_ORDER = {"json": 0, "md": 1, "html": 2}
RULE_ORDER = {rule["id"]: index for index, rule in enumerate(RULES)}
MAX_RENDERED = 60


class Violation(NamedTuple):
    """One violation, as the render pipeline and the CLI see it."""

    rule_id: str
    severity: str
    location: str
    message: str


class LintError(Exception):
    """Usage, I/O or policy error: exit code 2, never 0 or 1."""


# --------------------------------------------------------------------------
# Text handling
# --------------------------------------------------------------------------

_URL = re.compile(r"https?://\S+")
_SENTENCE_SPLIT = re.compile(r"""(?<=[.!?])\s+(?=[A-Z0-9"'([])""")
_PARAGRAPH = re.compile(r"(?:[^\n]|\n(?![ \t]*\n))+")
_EMPHASIS = re.compile(r"(?<=[A-Za-z0-9])[*_`]+|[*_`]+(?=[A-Za-z0-9])")


def normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _mask(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """Blank out spans with spaces, keeping every offset valid."""
    out = list(text)
    for start, end in spans:
        for index in range(start, min(end, len(out))):
            if out[index] != "\n":
                out[index] = " "
    return "".join(out)


def mask_urls(text: str) -> str:
    return _mask(text, [(m.start(), m.end()) for m in _URL.finditer(text)])


def strip_emphasis(text: str) -> tuple[str, list[int]]:
    """Remove Markdown emphasis adjacent to word characters (rule M1).

    Returns the cleaned text plus an index map so match offsets still point at
    the normalised artefact text.
    """
    kept: list[str] = []
    index_map: list[int] = []
    index = 0
    for match in _EMPHASIS.finditer(text):
        while index < match.start():
            kept.append(text[index])
            index_map.append(index)
            index += 1
        index = match.end()
    while index < len(text):
        kept.append(text[index])
        index_map.append(index)
        index += 1
    index_map.append(len(text))
    return "".join(kept), index_map


_DECODE_ORDER = (
    ("&nbsp;", " "),
    ("&apos;", "'"),
    ("&#39;", "'"),
    ("&quot;", '"'),
    ("&lt;", "<"),
    ("&gt;", ">"),
    ("&amp;", "&"),
)


def decode_entities(text: str) -> str:
    for needle, replacement in _DECODE_ORDER:
        text = text.replace(needle, replacement)

    def numeric(match: re.Match[str]) -> str:
        try:
            code = int(match.group(1)) if match.group(1) else int(match.group(2), 16)
            return chr(code)
        except (TypeError, ValueError):
            return match.group(0)

    return re.sub(r"&#(\d+);|&#x([0-9a-fA-F]+);", numeric, text)


_H1 = re.compile(r"<script\b.*?</script\s*>", re.I | re.S)
_H2 = re.compile(r"<style\b.*?</style\s*>", re.I | re.S)
_H3 = re.compile(r"<!--.*?-->", re.S)
_H4 = re.compile(r"<br\s*/?>", re.I)
_H5 = re.compile(
    r"</(?:p|div|td|tr|table|h1|h2|h3|h4|li|ul|ol|blockquote|section|header|footer)\s*>",
    re.I,
)
_H6 = re.compile(r"<[^>]*>")


def _html_body(html: str) -> str:
    """Steps H1, H2 and H6/H7 of section 3.3, without touching offsets."""
    text = _H1.sub("", html)
    text = _H2.sub("", text)
    text = _H3.sub("", text)
    return text


def _html_to_text(html: str) -> str:
    """Full section 3.3 normalisation of a fragment."""
    text = _html_body(html)
    text = _H4.sub("\n", text)
    text = _H5.sub("\n", text)
    text = _H6.sub("", text)
    text = decode_entities(text)
    return "\n".join(
        re.sub(r"[ \t]+", " ", line).rstrip() for line in text.split("\n")
    )


_INITIAL_END = re.compile(r"(?:^|\s)[A-Z]\.$")


def iter_sentences(text: str) -> Iterator[tuple[str, int]]:
    """Yield ``(sentence, offset)`` per section 3.6 unit ``sentence``.

    Deviation D-4: a split is refused when the preceding token is a lone
    capital initial, so ``J. Smith`` stays one sentence.  The section 3.6
    splitter would otherwise cut a name in half before the initials detector
    (R-01 D2) sees it, and the registry vector ``J. Smith told the committee``
    could never fire.
    """
    spans: list[tuple[int, int]] = []
    for paragraph in _PARAGRAPH.finditer(text):
        body = paragraph.group(0)
        base = paragraph.start()
        cursor = 0
        for split in _SENTENCE_SPLIT.finditer(body):
            if split.start() > cursor:
                spans.append((base + cursor, base + split.start()))
            cursor = split.end()
        if cursor < len(body):
            spans.append((base + cursor, base + len(body)))

    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and _INITIAL_END.search(text[merged[-1][0] : merged[-1][1]].rstrip()):
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))

    for start, end in merged:
        sentence = text[start:end]
        if sentence.strip():
            yield sentence, start


# --------------------------------------------------------------------------
# Canonical disclosure
# --------------------------------------------------------------------------

_MARKER_BEGIN = RULE_BY_ID["R-12"]["detector"]["marker_begin"]
_MARKER_END = RULE_BY_ID["R-12"]["detector"]["marker_end"]
_ANCHOR = RULE_BY_ID["R-12"]["detector"]["anchor"]


def load_canonical(policy_path: str | Path | None, config: Mapping[str, Any]) -> str:
    """Extract the canonical disclosure from the policy file (section 3.7)."""
    path = Path(policy_path) if policy_path else Path(config.get("policy_path", DEFAULT_POLICY))
    if not path.is_absolute() and not path.exists():
        path = REPO_ROOT / path
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LintError("cannot read policy %s: %s" % (path, exc)) from exc
    except UnicodeDecodeError as exc:
        raise LintError("policy %s is not valid UTF-8: %s" % (path, exc)) from exc

    text = normalise_newlines(raw)
    begins = [line for line in text.split("\n") if line.strip() == _MARKER_BEGIN]
    line_begin = [index for index, line in enumerate(text.split("\n")) if line.strip() == _MARKER_BEGIN]
    line_end = [index for index, line in enumerate(text.split("\n")) if line.strip() == _MARKER_END]
    if len(begins) != 1 or len(line_end) != 1 or line_end[0] < line_begin[0]:
        raise LintError("policy: disclosure markers missing or duplicated")

    lines = text.split("\n")
    canonical = "\n".join(lines[line_begin[0] + 1 : line_end[0]]).strip()

    if "\n" in canonical:
        raise LintError("policy: canonical disclosure spans more than one line")
    if not canonical.isascii():
        raise LintError("policy: canonical disclosure is not ASCII")
    chars = config.get("disclosure_char_count", CONFIG_DEFAULTS["disclosure_char_count"])
    words = config.get("disclosure_word_count", CONFIG_DEFAULTS["disclosure_word_count"])
    if len(canonical) != chars or len(canonical.split()) != words:
        raise LintError(
            "policy: canonical disclosure is %d characters / %d words, expected %d / %d"
            % (len(canonical), len(canonical.split()), chars, words)
        )
    return canonical


# --------------------------------------------------------------------------
# Surfaces and segments
# --------------------------------------------------------------------------


@dataclass
class Segment:
    id: str
    kind: str  # 'item' | 'lead' | 'footer' | 'meta'
    start: int
    end: int
    text: str
    item_id: str | None = None


@dataclass
class Surface:
    file: str
    kind: str  # 'json' | 'md' | 'html'
    text: str
    segments: list[Segment] = field(default_factory=list)
    disclosure: str = ""
    disclosure_span: tuple[int, int] | None = None
    item_ids: list[str] = field(default_factory=list)

    def item_segments(self) -> list[Segment]:
        return [segment for segment in self.segments if segment.kind == "item"]

    def segment_for(self, segment_id: str) -> Segment | None:
        for segment in self.segments:
            if segment.id == segment_id:
                return segment
        return None


def _json_surface(path: str | Path, raw: str, model: Mapping[str, Any]) -> Surface:
    surface = Surface(file=Path(path).name, kind="json", text=raw)
    issue = model.get("issue") if isinstance(model, Mapping) else None
    subject = issue.get("subject") if isinstance(issue, Mapping) else None
    if isinstance(subject, str):
        surface.segments.append(Segment("meta", "meta", 0, len(subject), subject))
    disclosure = issue.get("disclosure") if isinstance(issue, Mapping) else None
    if isinstance(disclosure, str):
        surface.disclosure = disclosure.strip()
    items = model.get("items") if isinstance(model, Mapping) else None
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, Mapping):
                continue
            item_id = item.get("id")
            if not isinstance(item_id, str):
                continue
            title = item.get("title") if isinstance(item.get("title"), str) else ""
            commentary = item.get("commentary") if isinstance(item.get("commentary"), str) else ""
            text = "%s\n\n%s" % (title, commentary) if title else commentary
            surface.segments.append(Segment("item:" + item_id, "item", 0, len(text), text, item_id))
            surface.item_ids.append(item_id)
    return surface


_MD_ITEM = re.compile(r"^## (\d{2})\.\s+(.*)$", re.M)
_RULE_LINE = re.compile(r"^---[ \t]*$", re.M)


def _md_surface(path: str | Path, raw: str, issue_date: str) -> Surface:
    surface = Surface(file=Path(path).name, kind="md", text=raw)
    rules = list(_RULE_LINE.finditer(raw))
    footer_start = rules[-1].end() if rules else None

    headings = [m for m in _MD_ITEM.finditer(raw) if footer_start is None or m.start() < footer_start]
    first_heading = headings[0].start() if headings else None
    lead_end = first_heading if first_heading is not None else (footer_start if footer_start is not None else len(raw))
    if lead_end > 0:
        surface.segments.append(Segment("lead", "lead", 0, lead_end, raw[:lead_end]))

    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else (
            footer_start if footer_start is not None else len(raw)
        )
        item_id = "%s-%s" % (issue_date, heading.group(1)) if issue_date else heading.group(1)
        text = raw[heading.start() : end]
        surface.segments.append(Segment("item:" + item_id, "item", heading.start(), end, text, item_id))
        surface.item_ids.append(item_id)

    if footer_start is not None:
        footer = raw[footer_start:]
        surface.segments.append(Segment("footer", "footer", footer_start, len(raw), footer))
        surface.disclosure = footer.strip()
    return surface


_HTML_ITEM_TAG = re.compile(r'<\s*([A-Za-z][\w:-]*)\b[^>]*\bdata-item-id\s*=\s*"([^"]*)"[^>]*>', re.S)
_HTML_DISC_TAG = re.compile(r'<\s*([A-Za-z][\w:-]*)\b[^>]*\bdata-disclosure\s*=\s*"true"[^>]*>', re.S)
_HTML_SENTINEL_ITEM = re.compile(r"^\x00ITEM:(.*)\x00$", re.M)
_HTML_SENTINEL_DISC = "\x00DISC\x00"


def _html_surface(path: str | Path, raw: str) -> Surface:
    work = _html_body(raw)

    disclosure_inner: str | None = None
    disclosure_tag = _HTML_DISC_TAG.search(work)
    if disclosure_tag is not None:
        tag = disclosure_tag.group(1).lower()
        closing = re.compile(r"</\s*%s\s*>" % re.escape(tag), re.I)
        close = closing.search(work, disclosure_tag.end())
        inner_end = close.start() if close else len(work)
        disclosure_inner = work[disclosure_tag.end() : inner_end]
        work = work[: disclosure_tag.start()] + "\n" + _HTML_SENTINEL_DISC + "\n" + work[disclosure_tag.end() :]

    work = _HTML_ITEM_TAG.sub(lambda m: "\n\x00ITEM:%s\x00\n" % m.group(2), work)
    text = _html_to_text(work)

    surface = Surface(file=Path(path).name, kind="html", text=text)
    markers: list[tuple[int, str, str]] = []
    for match in _HTML_SENTINEL_ITEM.finditer(text):
        markers.append((match.start(), "item", match.group(1)))
    disc_position = text.find(_HTML_SENTINEL_DISC)
    if disc_position != -1:
        markers.append((disc_position, "disc", ""))
    markers.sort()

    lead_end = markers[0][0] if markers else len(text)
    if lead_end > 0:
        surface.segments.append(Segment("lead", "lead", 0, lead_end, text[:lead_end]))

    for index, (position, kind, payload) in enumerate(markers):
        if position < lead_end and index > 0:
            continue
        following = [m for m in markers if m[0] > position]
        end = following[0][0] if following else len(text)
        body_start = text.find("\n", position)
        body_start = body_start + 1 if body_start != -1 else position
        body_start = min(body_start, end)
        body = text[body_start:end]
        if kind == "item":
            surface.segments.append(Segment("item:" + payload, "item", body_start, end, body, payload))
            surface.item_ids.append(payload)
        else:
            surface.segments.append(Segment("footer", "footer", body_start, end, body))

    if disclosure_inner is not None:
        surface.disclosure = _html_to_text(disclosure_inner).strip()
        surface.disclosure_span = (0, len(surface.disclosure))
    elif disc_position == -1:
        # No disclosure element: the footer is whatever follows the last item.
        surface.disclosure = ""
    return surface


# --------------------------------------------------------------------------
# Configuration and model helpers
# --------------------------------------------------------------------------


def resolve_config(config: Mapping[str, Any] | None, config_path: str | Path | None) -> dict[str, Any]:
    merged = dict(CONFIG_DEFAULTS)
    if config_path:
        path = Path(config_path)
        if not path.exists():
            raise LintError("config file not found: %s" % path)
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LintError("config file %s is not readable JSON: %s" % (path, exc)) from exc
        if not isinstance(loaded, dict):
            raise LintError("config file %s must hold a JSON object" % path)
        for key, value in loaded.items():
            if key in ("aggregator_hosts", "companies"):
                merged[key] = list(merged.get(key) or []) + [v for v in value if v not in (merged.get(key) or [])]
            else:
                merged[key] = value
    if config:
        for key, value in config.items():
            if key in ("aggregator_hosts", "companies"):
                merged[key] = list(merged.get(key) or []) + [v for v in value if v not in (merged.get(key) or [])]
            else:
                merged[key] = value
    return merged


def _get(model: Any, *path: str) -> Any:
    current = model
    for key in path:
        if isinstance(current, Mapping):
            current = current.get(key)
        elif isinstance(current, Sequence) and not isinstance(current, str) and key.isdigit():
            index = int(key)
            current = current[index] if index < len(current) else None
        else:
            return None
    return current


def _items(model: Any) -> list[Mapping[str, Any]]:
    items = _get(model, "items")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, Mapping)]


def _item_id(item: Mapping[str, Any], index: int) -> str:
    value = item.get("id")
    return value if isinstance(value, str) and value else "items[%d]" % index


# --------------------------------------------------------------------------
# Findings
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    file: str
    segment: str
    offset: int
    message: str

    @property
    def location(self) -> str:
        return "%s:%s@%d" % (self.file, self.segment, self.offset)

    @property
    def violation(self) -> Violation:
        return Violation(self.rule_id, self.severity, self.location, self.message)

    @property
    def sort_key(self) -> tuple[Any, ...]:
        return (
            RULE_ORDER.get(self.rule_id, 99),
            ARTEFACT_ORDER.get(Path(self.file).suffix.lstrip("."), 9),
            self.offset,
            self.segment,
            self.message,
        )


def _clip(value: str) -> str:
    value = re.sub(r"[\t\r\n]+", " ", value)
    if len(value) > MAX_RENDERED:
        return value[:MAX_RENDERED] + "..."
    return value


#: Section 8.2 truncates the match and the offending value, not the context.
_CLIPPED = ("match", "value")


def _render(template: str, **values: Any) -> str:
    message = template
    for key, value in values.items():
        rendered = _clip(str(value)) if key in _CLIPPED else re.sub(r"[\t\r\n]+", " ", str(value))
        message = message.replace("{" + key + "}", rendered)
    message = re.sub(r"[\t\r\n]+", " ", message)
    message = re.sub(r" {2,}", " ", message)
    return message.strip()


_CONTEXT = {
    "lead": "the lead",
    "footer": "the footer",
    "meta": "the issue metadata",
}


def _context(segment: Segment) -> str:
    if segment.kind == "item":
        return "item %s" % segment.item_id
    return _CONTEXT.get(segment.kind, "the document")


class _Checker:
    def __init__(
        self,
        surfaces: Mapping[str, Surface],
        model: Mapping[str, Any],
        canonical: str,
        config: Mapping[str, Any],
    ) -> None:
        self.surfaces = surfaces
        self.model = model
        self.canonical = canonical
        self.config = config
        self.findings: list[Finding] = []
        self.excluded = set(SCOPE_EXCLUSIONS["excluded_rules"])

    # -- helpers ---------------------------------------------------------
    def add(
        self,
        rule_id: str,
        file: str,
        segment: str,
        offset: int,
        message: str,
        severity: str | None = None,
    ) -> None:
        rule = RULE_BY_ID[rule_id]
        self.findings.append(
            Finding(
                rule_id=rule_id,
                severity=severity or rule["severity"],
                file=file,
                segment=segment,
                offset=offset,
                message=message,
            )
        )

    def prose_segments(self, surface: Surface, rule_id: str) -> Iterator[Segment]:
        for segment in surface.segments:
            if segment.kind == "footer" and rule_id in self.excluded:
                continue
            yield segment

    def sentence_units(self, segment: Segment, surface: Surface) -> Iterator[tuple[str, str, list[int] | None]]:
        """Yield ``(text_for_matching, original_text, index_map)`` per sentence."""
        for sentence, offset in iter_sentences(segment.text):
            if sentence.lstrip().startswith(self.config.get("sponsor_marker", "Sponsored")):
                continue
            if surface.kind == "md":
                cleaned, index_map = strip_emphasis(sentence)
                yield cleaned, sentence, [offset + index for index in index_map]
            else:
                yield sentence, sentence, None

    # -- prose rules -----------------------------------------------------
    def rule_regex_forbidden(self, rule_id: str) -> None:
        rule = RULE_BY_ID[rule_id]
        patterns = rule["detector"]["patterns"]
        compiled = [re.compile(pattern, re.I) for pattern in patterns]
        for surface in self.surfaces.values():
            for segment in self.prose_segments(surface, rule_id):
                for sentence, original, index_map in self.sentence_units(segment, surface):
                    seen: set[str] = set()
                    for matcher in compiled:
                        for match in matcher.finditer(sentence):
                            matched = match.group(0)
                            folded = matched.lower()
                            if folded in seen:
                                continue
                            seen.add(folded)
                            offset = (
                                index_map[match.start()] if index_map else segment.start + match.start()
                            )
                            self.add(
                                rule_id,
                                surface.file,
                                segment.id,
                                offset,
                                _render(
                                    rule["message"],
                                    match=matched,
                                    location_context=_context(segment),
                                    file=surface.file,
                                    item_id=segment.item_id or "issue",
                                ),
                            )

    def rule_person_name(self) -> None:
        rule = RULE_BY_ID["R-01"]
        template = rule["message"]
        subdetectors = rule["detector"]["subdetectors"]
        d1, d2, d3 = subdetectors[0], subdetectors[1], subdetectors[2]
        d1_pattern = re.compile(d1["pattern"])
        d2_pattern = re.compile(d2["pattern"])
        d3_pattern = re.compile(d3["pattern"])
        prefixes = d2.get("suppress_prefixes", [])
        roman = set(d2.get("suppress_single_initial_in", []))
        preceded_by_capitalised = re.compile(r"[A-Z][a-z]+\s+$")
        suppress_first = {term.lower() for term in d3.get("suppress_if_first_in", [])}
        suppress_second = {term.lower() for term in d3.get("suppress_if_second_in", [])}
        head_nouns = {term.lower() for term in STOPLISTS["head_nouns"]}
        head_within = int(d3.get("suppress_if_head_noun_within", 3))
        cases = STOPLISTS["person_cues"]

        for surface in self.surfaces.values():
            for segment in self.prose_segments(surface, "R-01"):
                for sentence, original, index_map in self.sentence_units(segment, surface):
                    text = mask_urls(sentence)

                    def locate(position: int) -> int:
                        if index_map:
                            return index_map[position]
                        return segment.start + position

                    seen: set[str] = set()
                    for match in d1_pattern.finditer(text):
                        matched = match.group(0).strip()
                        if matched.lower() in seen:
                            continue
                        seen.add(matched.lower())
                        self.add(
                            "R-01",
                            surface.file,
                            segment.id,
                            locate(match.start()),
                            _render(template, match=matched, location_context=_context(segment), item_id=segment.item_id or "issue"),
                        )

                    for match in d2_pattern.finditer(text):
                        matched = match.group(0)
                        if any(matched.startswith(prefix) for prefix in prefixes):
                            continue
                        initials = re.findall(r"[A-Z]\.", matched)
                        if len(initials) == 1 and initials[0][0] in roman:
                            continue
                        if preceded_by_capitalised.search(text[: match.start()]):
                            continue
                        folded = matched.lower()
                        if folded in seen:
                            continue
                        seen.add(folded)
                        self.add(
                            "R-01",
                            surface.file,
                            segment.id,
                            locate(match.start()),
                            _render(template, match=matched.strip(), location_context=_context(segment), item_id=segment.item_id or "issue"),
                        )

                    if not self._has_cue(text, cases):
                        continue
                    for match in d3_pattern.finditer(text):
                        first = (match.group(1) or "").lower()
                        second = (match.group(3) or "").lower()
                        if first in suppress_first or second in suppress_second:
                            continue
                        rest = text[match.end() :]
                        following = re.match(r"\s+([A-Za-z][\w'-]*)", rest)
                        if following and following.group(1)[0].isupper():
                            continue
                        tokens = re.findall(r"[A-Za-z][\w'-]*", rest)[:head_within]
                        if any(token.lower() in head_nouns for token in tokens):
                            continue
                        folded = match.group(0).lower()
                        if folded in seen:
                            continue
                        seen.add(folded)
                        self.add(
                            "R-01",
                            surface.file,
                            segment.id,
                            locate(match.start()),
                            _render(template, match=match.group(0), location_context=_context(segment), item_id=segment.item_id or "issue"),
                        )

    @staticmethod
    def _has_cue(text: str, cues: Sequence[str]) -> bool:
        lowered = text.lower()
        for cue in cues:
            if re.search(r"(?<![a-z])" + re.escape(cue) + r"(?![a-z])", lowered):
                return True
        return False

    def rule_company_evaluative(self) -> None:
        rule = RULE_BY_ID["R-04"]
        detector = rule["detector"]
        company = re.compile(detector["company_pattern"])
        evaluative = re.compile(detector["evaluative_pattern"], re.I)
        gazetteer = [name for name in self.config.get("companies") or [] if isinstance(name, str) and name]
        for surface in self.surfaces.values():
            for segment in self.prose_segments(surface, "R-04"):
                for sentence, original, index_map in self.sentence_units(segment, surface):
                    if not evaluative.search(sentence):
                        continue
                    names: list[tuple[str, int]] = []
                    for match in company.finditer(sentence):
                        names.append((match.group(0).strip(), match.start()))
                    for name in gazetteer:
                        for match in re.finditer(re.escape(name), sentence, re.I):
                            names.append((match.group(0), match.start()))
                    for matched, position in names:
                        offset = index_map[position] if index_map else segment.start + position
                        self.add(
                            "R-04",
                            surface.file,
                            segment.id,
                            offset,
                            _render(rule["message"], match=matched, location_context=_context(segment), item_id=segment.item_id or "issue"),
                        )

    # -- citation rules --------------------------------------------------
    def _item_units(self, surface: Surface) -> Iterator[Segment]:
        for segment in surface.item_segments():
            yield segment

    def rule_missing_source_url(self) -> None:
        rule = RULE_BY_ID["R-06"]
        detector = rule["detector"]
        pattern = re.compile(detector["pattern"])
        for surface in self.surfaces.values():
            if surface.kind == "json":
                continue
            for segment in self._item_units(surface):
                if pattern.search(segment.text):
                    continue
                self.add(
                    "R-06",
                    surface.file,
                    segment.id,
                    segment.start,
                    _render(rule["message"], item_id=segment.item_id or "issue", file=surface.file),
                )
        for index, item in enumerate(_items(self.model)):
            source = item.get("source")
            if not isinstance(source, Mapping):
                continue  # structural absence is R-22's finding
            url = source.get("url")
            if isinstance(url, str) and url.strip():
                continue
            self.add(
                "R-06",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(rule["message"], item_id=_item_id(item, index), file=self.surfaces["json"].file),
            )

    def rule_missing_retrieval_date(self) -> None:
        rule = RULE_BY_ID["R-07"]
        detector = rule["detector"]
        pattern = re.compile(detector["pattern"])
        gate = re.compile(detector["gate_pattern"])
        for surface in self.surfaces.values():
            if surface.kind == "json":
                continue
            for segment in self._item_units(surface):
                if not gate.search(segment.text):
                    continue
                if pattern.search(segment.text):
                    continue
                self.add(
                    "R-07",
                    surface.file,
                    segment.id,
                    segment.start,
                    _render(rule["message"], item_id=segment.item_id or "issue", file=surface.file),
                )
        for index, item in enumerate(_items(self.model)):
            source = item.get("source")
            if not isinstance(source, Mapping):
                continue
            value = source.get("retrieved_date")
            if isinstance(value, str) and value.strip():
                continue
            self.add(
                "R-07",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(rule["message"], item_id=_item_id(item, index), file=self.surfaces["json"].file),
            )

    def rule_invalid_retrieval_date(self) -> None:
        rule = RULE_BY_ID["R-08"]
        detector = rule["detector"]
        extract = re.compile(detector["extract_pattern"])
        accept = re.compile(detector["accept_pattern"])
        for surface in self.surfaces.values():
            if surface.kind == "json":
                continue
            for segment in self._item_units(surface):
                for match in extract.finditer(segment.text):
                    value = match.group(1).strip()
                    if accept.match(value) and _is_calendar_date(value):
                        continue
                    self.add(
                        "R-08",
                        surface.file,
                        segment.id,
                        segment.start + match.start(),
                        _render(rule["message"], value=value, item_id=segment.item_id or "issue", file=surface.file),
                    )
        for index, item in enumerate(_items(self.model)):
            source = item.get("source")
            if not isinstance(source, Mapping):
                continue
            value = source.get("retrieved_date")
            if value is None:
                continue
            if isinstance(value, str) and accept.match(value) and _is_calendar_date(value):
                continue
            self.add(
                "R-08",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(
                    rule["message"],
                    value=value if isinstance(value, str) else json.dumps(value),
                    item_id=_item_id(item, index),
                    file=self.surfaces["json"].file,
                ),
            )

    def rule_invalid_source_url(self) -> None:
        rule = RULE_BY_ID["R-09"]
        detector = rule["detector"]
        extract = re.compile(detector["extract_pattern"])
        accept = re.compile(detector["accept_pattern"])
        deny_hosts = {host.lower() for host in detector.get("deny_hosts", [])}
        deny_suffixes = [host.lower() for host in detector.get("deny_host_suffixes", [])]

        def problem(value: str) -> bool:
            token = value.rstrip(".,;)\"'\u2019\u201d")
            if not accept.match(token):
                return True
            if detector.get("deny_userinfo") and "@" in token:
                return True
            host = _host(token)
            if host is None:
                return True
            if host in deny_hosts:
                return True
            for suffix in deny_suffixes:
                if host == suffix or host.endswith("." + suffix):
                    return True
            return False

        for surface in self.surfaces.values():
            if surface.kind == "json":
                continue
            for segment in self._item_units(surface):
                for match in extract.finditer(segment.text):
                    value = match.group(1)
                    if not problem(value):
                        continue
                    self.add(
                        "R-09",
                        surface.file,
                        segment.id,
                        segment.start + match.start(),
                        _render(rule["message"], value=value, item_id=segment.item_id or "issue", file=surface.file),
                    )
        for index, item in enumerate(_items(self.model)):
            source = item.get("source")
            if not isinstance(source, Mapping):
                continue
            url = source.get("url")
            if isinstance(url, str) and url.strip() and not problem(url.strip()):
                continue
            if not isinstance(url, str) or not url.strip():
                continue  # R-06 owns absence
            self.add(
                "R-09",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(rule["message"], value=url.strip(), item_id=_item_id(item, index), file=self.surfaces["json"].file),
            )

    def rule_aggregator_only(self) -> None:
        rule = RULE_BY_ID["R-10"]
        hosts = [host.lower() for host in (list(AGGREGATOR_HOSTS) + list(self.config.get("aggregator_hosts") or []))]
        seen: set[str] = set()
        for index, item in enumerate(_items(self.model)):
            urls: list[str] = []
            source = item.get("source")
            if isinstance(source, Mapping) and isinstance(source.get("url"), str) and source["url"].strip():
                urls.append(source["url"].strip())
            for text_field in ("title", "commentary"):
                value = item.get(text_field)
                if isinstance(value, str):
                    urls.extend(_URL.findall(value))
            if not urls:
                continue
            hosts_found = [_host(url) for url in urls]
            if any(host is None for host in hosts_found):
                continue
            if any(host in seen for host in hosts_found):
                continue
            if not all(
                any(host == agg or host.endswith("." + agg) for agg in hosts) for host in hosts_found
            ):
                continue
            seen.update(hosts_found)
            self.add(
                "R-10",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(rule["message"], value=urls[0], item_id=_item_id(item, index), file=self.surfaces["json"].file),
            )

    # -- disclosure ------------------------------------------------------
    def disclosure_text(self, surface: Surface) -> str:
        return surface.disclosure.strip()

    def rule_disclosure_missing(self) -> None:
        rule = RULE_BY_ID["R-12"]
        for surface in self.surfaces.values():
            text = self.disclosure_text(surface)
            if self.canonical and self.canonical in text:
                continue
            if _ANCHOR in text:
                continue
            self.add(
                "R-12",
                surface.file,
                "footer" if surface.kind != "json" else "issue",
                0,
                _render(rule["message"], file=surface.file),
            )

    def rule_disclosure_altered(self) -> None:
        rule = RULE_BY_ID["R-13"]
        for surface in self.surfaces.values():
            text = self.disclosure_text(surface)
            if not text:
                continue  # absence is R-12's finding
            if text == self.canonical:
                continue
            self.add(
                "R-13",
                surface.file,
                "footer" if surface.kind != "json" else "issue",
                0,
                _render(rule["message"], file=surface.file),
            )

    # -- sponsorship -----------------------------------------------------
    def rule_sponsor_mislabel(self) -> None:
        rule = RULE_BY_ID["R-14"]
        marker = self.config.get("sponsor_marker", "Sponsored")
        sponsor = _get(self.model, "issue", "sponsor")
        md = self.surfaces.get("md")
        html = self.surfaces.get("html")

        if sponsor is None:
            for surface in (md, html):
                if surface is None:
                    continue
                masked = self._mask_disclosure(surface)
                for match in re.finditer(re.escape(marker), masked):
                    self.add(
                        "R-14",
                        surface.file,
                        "doc",
                        match.start(),
                        _render(rule["message"], file=surface.file, detail="unlabelled '%s' string with issue.sponsor null" % marker),
                    )
            return

        if not isinstance(sponsor, str) or not sponsor.strip():
            return
        label = "%s: %s" % (marker, sponsor)
        for surface in (md, html):
            if surface is None:
                continue
            outside = 0
            inside_items = 0
            for match in re.finditer(re.escape(label), surface.text):
                if any(segment.start <= match.start() < segment.end for segment in surface.item_segments()):
                    inside_items += 1
                else:
                    outside += 1
            if outside == 0:
                detail = "label '%s' missing outside the items" % label
                if inside_items:
                    detail = "label '%s' appears inside an item" % label
                self.add("R-14", surface.file, "doc", 0, _render(rule["message"], file=surface.file, detail=detail))
            elif outside > 1:
                self.add(
                    "R-14",
                    surface.file,
                    "doc",
                    0,
                    _render(rule["message"], file=surface.file, detail="label '%s' appears %d times" % (label, outside)),
                )
            remaining = _mask(surface.text, [
                (match.start(), match.end()) for match in re.finditer(re.escape(label), surface.text)
            ])
            for match in re.finditer(re.escape(sponsor), remaining, re.I):
                segment = next(
                    (s for s in surface.segments if s.start <= match.start() < s.end and s.kind == "item"),
                    None,
                )
                detail = "sponsor name appears inside item %s" % (segment.item_id if segment else "?")
                if segment is None:
                    detail = "sponsor name appears outside a labelled block"
                self.add(
                    "R-14",
                    surface.file,
                    segment.id if segment else "lead",
                    match.start(),
                    _render(rule["message"], file=surface.file, detail=detail),
                )

        subject = _get(self.model, "issue", "subject")
        if isinstance(subject, str) and sponsor.lower() in subject.lower():
            self.add(
                "R-14",
                self.surfaces["json"].file,
                "meta",
                0,
                _render(rule["message"], file=self.surfaces["json"].file, detail="sponsor name appears in the subject"),
            )
        disclosure = self.disclosure_text(self.surfaces["json"])
        if sponsor.lower() in disclosure.lower():
            self.add(
                "R-14",
                self.surfaces["json"].file,
                "issue",
                0,
                _render(rule["message"], file=self.surfaces["json"].file, detail="sponsor name appears in the disclosure"),
            )

    def _mask_disclosure(self, surface: Surface) -> str:
        """Surface text with the artefact's own disclosure blanked out (note D-1)."""
        text = surface.text
        candidates = [surface.disclosure, self.canonical]
        spans: list[tuple[int, int]] = []
        for candidate in candidates:
            if not candidate:
                continue
            found = [(m.start(), m.end()) for m in re.finditer(re.escape(candidate), text)]
            if found:
                spans = found
                break
        return _mask(text, spans)

    # -- structural ------------------------------------------------------
    def rule_bucket_enum(self) -> None:
        rule = RULE_BY_ID["R-15"]
        allowed = list(rule["detector"]["allowed"])
        for index, item in enumerate(_items(self.model)):
            value = item.get("bucket")
            if isinstance(value, str) and value in allowed:
                continue
            rendered = value if isinstance(value, str) else json.dumps(value)
            self.add(
                "R-15",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(rule["message"], item_id=_item_id(item, index), value=rendered),
            )

    def rule_artefact_parity(self) -> None:
        rule = RULE_BY_ID["R-16"]
        json_ids = list(self.surfaces["json"].item_ids)
        md_ids = list(self.surfaces["md"].item_ids) if "md" in self.surfaces else []
        html_ids = list(self.surfaces["html"].item_ids) if "html" in self.surfaces else []
        json_set, md_set, html_set = set(json_ids), set(md_ids), set(html_ids)

        for item_id in sorted(json_set - md_set):
            self.add("R-16", self.surfaces["md"].file, "issue", 0, _render(rule["message"], detail="item '%s' is in issue.json but missing from issue.md" % item_id))
        for item_id in sorted(md_set - json_set):
            self.add("R-16", self.surfaces["md"].file, "issue", 0, _render(rule["message"], detail="item '%s' is in issue.md but missing from issue.json" % item_id))
        for item_id in sorted(json_set - html_set):
            self.add("R-16", self.surfaces["html"].file, "issue", 0, _render(rule["message"], detail="item '%s' is in issue.json but missing from issue.html" % item_id))
        for item_id in sorted(html_set - json_set):
            self.add("R-16", self.surfaces["html"].file, "issue", 0, _render(rule["message"], detail="item '%s' is in issue.html but missing from issue.json" % item_id))

        if not (json_set == md_set == html_set):
            return
        if not json_ids:
            self.add("R-16", self.surfaces["json"].file, "issue", 0, _render(rule["message"], detail="no items in any artefact"))
            return
        if not (len(json_ids) == len(md_ids) == len(html_ids)):
            self.add(
                "R-16",
                self.surfaces["json"].file,
                "issue",
                0,
                _render(rule["message"], detail="item counts differ: json=%d md=%d html=%d" % (len(json_ids), len(md_ids), len(html_ids))),
            )
            return

        present = {name: bool(self.disclosure_text(surface)) for name, surface in self.surfaces.items()}
        if len(set(present.values())) > 1:
            missing = sorted(name for name, has in present.items() if not has)
            self.add(
                "R-16",
                self.surfaces[missing[0]].file,
                "issue",
                0,
                _render(rule["message"], detail="disclosure present in %s but absent from %s" % (
                    ", ".join(sorted(name for name, has in present.items() if has)),
                    ", ".join(missing),
                )),
            )

    def rule_commentary_length(self) -> None:
        rule = RULE_BY_ID["R-18"]
        detector = rule["detector"]
        low = int(self.config.get("commentary_min_words", detector["min"]))
        high = int(self.config.get("commentary_max_words", detector["max"]))
        for index, item in enumerate(_items(self.model)):
            commentary = item.get("commentary")
            words = len(commentary.split()) if isinstance(commentary, str) else 0
            if low <= words <= high:
                continue
            self.add(
                "R-18",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(rule["message"], item_id=_item_id(item, index), value=words),
            )

    def rule_numeric_traceability(self) -> None:
        rule = RULE_BY_ID["R-19"]
        detector = rule["detector"]
        number = re.compile(detector["number_pattern"])
        for index, item in enumerate(_items(self.model)):
            commentary = item.get("commentary")
            source = item.get("source")
            excerpt = source.get("excerpt") if isinstance(source, Mapping) else None
            if not isinstance(commentary, str) or not isinstance(excerpt, str):
                continue
            haystack = excerpt.replace(",", "").replace(".", "")
            reported: set[str] = set()
            for match in number.finditer(commentary):
                value = match.group(0)
                normalised = value.replace(",", "").replace(".", "")
                if not normalised or normalised in reported:
                    continue
                if normalised in haystack:
                    continue
                reported.add(normalised)
                self.add(
                    "R-19",
                    self.surfaces["json"].file,
                    "item:" + _item_id(item, index),
                    0,
                    _render(rule["message"], item_id=_item_id(item, index), value=value),
                )

    def rule_retrieval_date_stale(self) -> None:
        rule = RULE_BY_ID["R-20"]
        issue_date = _get(self.model, "issue", "issue_date")
        if not isinstance(issue_date, str) or not _is_calendar_date(issue_date):
            return
        issue_day = date.fromisoformat(issue_date)
        max_age = int(self.config.get("stale_days", rule["detector"]["max_age_days"]))
        for index, item in enumerate(_items(self.model)):
            source = item.get("source")
            value = source.get("retrieved_date") if isinstance(source, Mapping) else None
            if not isinstance(value, str) or not _is_calendar_date(value):
                continue
            retrieved = date.fromisoformat(value)
            age = (issue_day - retrieved).days
            if retrieved <= issue_day and age <= max_age:
                continue
            self.add(
                "R-20",
                self.surfaces["json"].file,
                "item:" + _item_id(item, index),
                0,
                _render(
                    rule["message"],
                    item_id=_item_id(item, index),
                    value=value,
                    detail=issue_date,
                ),
            )

    def rule_unique_ids(self) -> None:
        rule = RULE_BY_ID["R-21"]
        detector = rule["detector"]
        pattern = re.compile(detector["id_pattern"])
        sequence_from = int(detector.get("sequence_from", 1))
        seen: set[str] = set()
        expected = sequence_from
        for index, item in enumerate(_items(self.model)):
            value = item.get("id")
            rendered = value if isinstance(value, str) else json.dumps(value)
            duplicate = isinstance(value, str) and value in seen
            if duplicate:
                self.add("R-21", self.surfaces["json"].file, "issue", 0, _render(rule["message"], value=rendered))
                continue
            if not isinstance(value, str):
                self.add("R-21", self.surfaces["json"].file, "issue", 0, _render(rule["message"], value=rendered))
                continue
            seen.add(value)
            if not pattern.match(value):
                self.add("R-21", self.surfaces["json"].file, "issue", 0, _render(rule["message"], value=value))
                continue
            suffix = int(value.rsplit("-", 1)[1])
            if suffix != expected:
                self.add(
                    "R-21",
                    self.surfaces["json"].file,
                    "issue",
                    0,
                    _render(rule["message"], value=value),
                )
            expected = suffix + 1

    def rule_schema(self) -> None:
        rule = RULE_BY_ID["R-22"]
        model = self.model
        problems: list[str] = []

        if not isinstance(model, Mapping):
            problems.append("root must be a JSON object")
            self.add("R-22", self.surfaces["json"].file, "issue", 0, _render(rule["message"], detail=problems[0]))
            return

        def require(container: Any, key: str, path: str, types: tuple[type, ...], nullable: bool = False) -> Any:
            if not isinstance(container, Mapping):
                problems.append("%s: parent is not an object" % path)
                return None
            if key not in container:
                problems.append("%s: required field missing" % path)
                return None
            value = container[key]
            if value is None:
                if nullable:
                    return None
                problems.append("%s: must not be null" % path)
                return None
            if not isinstance(value, types) or isinstance(value, bool) and bool not in types:
                problems.append("%s: wrong type %s" % (path, type(value).__name__))
                return None
            return value

        def pattern(value: Any, regex: str, path: str) -> None:
            if isinstance(value, str) and not re.match(regex, value):
                problems.append("%s: does not match %s" % (path, regex))

        require(model, "schema_version", "schema_version", (str,))
        if model.get("schema_version") not in (None, "1.0"):
            problems.append("schema_version: must be '1.0'")
        issue = model.get("issue")
        require(model, "issue", "issue", (Mapping,))
        if isinstance(issue, Mapping):
            issue_id = require(issue, "id", "issue.id", (str,))
            issue_date = require(issue, "issue_date", "issue.issue_date", (str,))
            published = require(issue, "published_at", "issue.published_at", (str,))
            require(issue, "language", "issue.language", (str,))
            if issue.get("language") not in (None, "en"):
                problems.append("issue.language: must be 'en'")
            require(issue, "subject", "issue.subject", (str,))
            require(issue, "disclosure", "issue.disclosure", (str,))
            require(issue, "sponsor", "issue.sponsor", (str,), nullable=True)
            pattern(issue_id, r"^\d{4}-\d{2}-\d{2}$", "issue.id")
            pattern(issue_date, r"^\d{4}-\d{2}-\d{2}$", "issue.issue_date")
            pattern(published, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$", "issue.published_at")

        items = model.get("items")
        require(model, "items", "items", (list,))
        if isinstance(items, list):
            for index, item in enumerate(items):
                path = "items[%d]" % index
                if not isinstance(item, Mapping):
                    problems.append("%s: must be an object" % path)
                    continue
                require(item, "id", path + ".id", (str,))
                require(item, "title", path + ".title", (str,))
                require(item, "bucket", path + ".bucket", (str,))
                require(item, "commentary", path + ".commentary", (str,))
                require(item, "source", path + ".source", (Mapping,))
                score = require(item, "score", path + ".score", (int, float))
                require(item, "score_reason", path + ".score_reason", (str,))
                if isinstance(score, (int, float)) and not isinstance(score, bool):
                    if not 0 <= float(score) <= 1:
                        problems.append("%s.score: outside 0..1" % path)

        for detail in problems:
            self.add("R-22", self.surfaces["json"].file, "issue", 0, _render(rule["message"], detail=detail))

    # -- driver ----------------------------------------------------------
    def run(self) -> list[Finding]:
        for rule in RULES:
            rule_id = rule["id"]
            kind = rule["detector"]["kind"]
            if kind == "regex_forbidden":
                self.rule_regex_forbidden(rule_id)
            elif kind == "person_name":
                self.rule_person_name()
            elif kind == "company_evaluative":
                self.rule_company_evaluative()
            elif kind == "required_match":
                if rule_id == "R-06":
                    self.rule_missing_source_url()
                else:
                    self.rule_missing_retrieval_date()
            elif kind == "retrieval_date_valid":
                self.rule_invalid_retrieval_date()
            elif kind == "url_valid":
                self.rule_invalid_source_url()
            elif kind == "aggregator_only":
                self.rule_aggregator_only()
            elif kind == "disclosure_present":
                self.rule_disclosure_missing()
            elif kind == "disclosure_exact":
                self.rule_disclosure_altered()
            elif kind == "sponsor_rules":
                self.rule_sponsor_mislabel()
            elif kind == "field_enum":
                self.rule_bucket_enum()
            elif kind == "cross_artefact":
                self.rule_artefact_parity()
            elif kind == "length_band":
                self.rule_commentary_length()
            elif kind == "numeric_traceability":
                self.rule_numeric_traceability()
            elif kind == "date_relative":
                self.rule_retrieval_date_stale()
            elif kind == "unique_ids":
                self.rule_unique_ids()
            elif kind == "schema":
                self.rule_schema()
            else:  # pragma: no cover - a new kind without an implementation
                raise LintError("rule %s uses unknown detector kind %r" % (rule_id, kind))
        return self._finalise(self.findings)

    @staticmethod
    def _finalise(findings: Sequence[Finding]) -> list[Finding]:
        deduped: dict[tuple[str, str, str, str], Finding] = {}
        for finding in findings:
            key = (finding.rule_id, finding.file, finding.segment, _fold_match(finding.message))
            deduped.setdefault(key, finding)
        return sorted(deduped.values(), key=lambda finding: finding.sort_key)


def _fold_match(message: str) -> str:
    match = re.search(r"'([^']*)'", message)
    return match.group(1).lower() if match else message.lower()


def _host(url: str) -> str | None:
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    return host.lower() if host else None


def _is_calendar_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


# --------------------------------------------------------------------------
# Report and entry points
# --------------------------------------------------------------------------


@dataclass
class Report:
    findings: list[Finding]
    rules: int
    artefacts: int

    @property
    def violations(self) -> list[Violation]:
        return [finding.violation for finding in self.findings]

    @property
    def fail(self) -> int:
        return sum(1 for finding in self.findings if finding.severity == "fail")

    @property
    def warn(self) -> int:
        return sum(1 for finding in self.findings if finding.severity == "warn")

    @property
    def exit_code(self) -> int:
        return 1 if self.fail else 0

    def lines(self) -> list[str]:
        out = [f"{v.rule_id} {v.severity} {v.location} {v.message}" for v in self.violations]
        out.append(
            "SUMMARY fail=%d warn=%d artefacts=%d rules=%d exit=%d"
            % (self.fail, self.warn, self.artefacts, self.rules, self.exit_code)
        )
        return out

    def as_json(self) -> list[dict[str, Any]]:
        return [
            {
                "rule_id": finding.rule_id,
                "severity": finding.severity,
                "file": finding.file,
                "segment": finding.segment,
                "offset": finding.offset,
                "message": finding.message,
            }
            for finding in self.findings
        ]


def _read(path: str | Path) -> str:
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise LintError("cannot read %s: %s" % (path, exc)) from exc
    try:
        return normalise_newlines(data.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise LintError("%s is not valid UTF-8: %s" % (path, exc)) from exc


def _classify(paths: Sequence[str | Path]) -> tuple[str | Path, str | Path, str | Path]:
    if len(paths) != 3:
        raise LintError("expected exactly three artefact paths (issue.json, issue.md, issue.html)")
    buckets: dict[str, str | Path] = {}
    for path in paths:
        suffix = Path(path).suffix.lower().lstrip(".")
        if suffix not in ARTEFACT_ORDER:
            raise LintError("unrecognised artefact suffix: %s" % path)
        if suffix in buckets:
            raise LintError("duplicate artefact suffix: %s" % path)
        buckets[suffix] = path
    missing = sorted(set(ARTEFACT_ORDER) - set(buckets))
    if missing:
        raise LintError("artefact set is missing: %s" % ", ".join("." + suffix for suffix in missing))
    return buckets["json"], buckets["md"], buckets["html"]


def run(
    issue_json: str | Path,
    issue_md: str | Path,
    issue_html: str | Path,
    *,
    policy_path: str | Path | None = None,
    config: Mapping[str, Any] | None = None,
    config_path: str | Path | None = None,
) -> Report:
    """Run every rule over one issue and return the full report."""
    resolved = resolve_config(config, config_path)
    canonical = load_canonical(policy_path, resolved)

    json_text = _read(issue_json)
    md_text = _read(issue_md)
    html_text = _read(issue_html)

    try:
        model = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise LintError("%s is not valid JSON: %s" % (issue_json, exc)) from exc

    issue_date = _get(model, "issue", "issue_date")
    issue_date = issue_date if isinstance(issue_date, str) else ""

    surfaces = {
        "json": _json_surface(issue_json, json_text, model if isinstance(model, Mapping) else {}),
        "md": _md_surface(issue_md, md_text, issue_date),
        "html": _html_surface(issue_html, html_text),
    }

    checker = _Checker(surfaces, model if isinstance(model, Mapping) else {}, canonical, resolved)
    findings = checker.run()
    return Report(findings=findings, rules=len(RULES), artefacts=len(surfaces))


def check(
    issue_json: str | Path,
    issue_md: str | Path,
    issue_html: str | Path,
    *,
    policy_path: str | Path | None = None,
    config: Mapping[str, Any] | None = None,
    config_path: str | Path | None = None,
) -> list[Violation]:
    """Return the violations for one issue; raise ``LintError`` on exit-2 errors."""
    return run(
        issue_json,
        issue_md,
        issue_html,
        policy_path=policy_path,
        config=config,
        config_path=config_path,
    ).violations


def check_texts(
    json_text: str,
    md_text: str,
    html_text: str,
    *,
    policy_path: str | Path | None = None,
    config: Mapping[str, Any] | None = None,
) -> list[Violation]:
    """Lint three in-memory artefacts (for a renderer that has not written files)."""
    resolved = resolve_config(config, None)
    canonical = load_canonical(policy_path, resolved)
    json_text = normalise_newlines(json_text)
    md_text = normalise_newlines(md_text)
    html_text = normalise_newlines(html_text)
    try:
        model = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise LintError("issue.json is not valid JSON: %s" % exc) from exc
    issue_date = _get(model, "issue", "issue_date")
    issue_date = issue_date if isinstance(issue_date, str) else ""
    surfaces = {
        "json": _json_surface("issue.json", json_text, model if isinstance(model, Mapping) else {}),
        "md": _md_surface("issue.md", md_text, issue_date),
        "html": _html_surface("issue.html", html_text),
    }
    checker = _Checker(surfaces, model if isinstance(model, Mapping) else {}, canonical, resolved)
    return [finding.violation for finding in checker.run()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m nmb.lint",
        description="Pre-send compliance lint for the Nordic Materials Brief.",
    )
    parser.add_argument("paths", nargs="*", help="ISSUE_JSON ISSUE_MD ISSUE_HTML")
    parser.add_argument("--policy", default=None, help="policy file holding the canonical disclosure")
    parser.add_argument("--config", default=None, help="optional lint.config.json")
    parser.add_argument("--json", action="store_true", help="also emit violations as JSON on stdout")
    args = parser.parse_args(argv)

    try:
        json_path, md_path, html_path = _classify(args.paths)
        report = run(
            json_path,
            md_path,
            html_path,
            policy_path=args.policy,
            config_path=args.config,
        )
    except LintError as exc:
        print("lint: %s" % exc, file=sys.stderr)
        return 2

    for line in report.lines():
        print(line, file=sys.stderr)
    if args.json:
        print(json.dumps(report.as_json(), indent=2))
    return report.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
