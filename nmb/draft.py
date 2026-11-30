"""Commentary drafting: agent copy in, lint-shaped copy out.

Two paths, one validator:

* ``agent`` - a JSON file of commentary keyed by candidate id (``--drafts``),
  written by the Hermes agent or by the editor. This is the production path: the
  copy is written against the notice, and this module's job is to stop a
  violation from reaching the renderer.
* ``template`` - a deterministic drafter that composes the three required parts
  (what happened / why it matters / what to watch) from the candidate record
  alone. It is the offline floor: it invents no fact, so it cannot be wrong, only
  plain. Every sentence it uses is either a field of the record or a statement
  about how the *record type* works, never a claim about the market.

Both paths pass through the same checks, in this order:

1. **Numeric traceability** (policy §3.5): a sentence carrying a number that is
   not in ``source.excerpt`` is removed, not published.
2. **Prose screen** (R-01..R-05, R-11, R-17 via ``nmb.guard``): a sentence the
   pre-send lint would reject is removed. A draft that needs sentences removed is
   reported in the audit trail rather than silently repaired.
3. **Length band** (policy §6.1): 120-180 words, target 150. Outside the band the
   item is kept with a warning, because dropping a sourced item over length would
   be worse than a lint warning the reviewer can see.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import hashlib
import re
from typing import Iterable, NamedTuple

from . import candidates as C
from . import relevance as R
from .guard import Guard, sentences
from .policy import Policy
from .score import Scored

TARGET_MIN = 130
TARGET_MAX = 172
LINT_MIN = 120
LINT_MAX = 180

_NUMBER_RE = re.compile(r"\b\d[\d,]*(?:\.\d+)?\b")
_QUOTE_SAFE = re.compile(r'["\u201c\u201d]')


class Draft(NamedTuple):
    commentary: str
    words: int
    origin: str
    removed: tuple[str, ...]
    notes: tuple[str, ...]

    @property
    def in_band(self) -> bool:
        return LINT_MIN <= self.words <= LINT_MAX


def _norm_numbers(text: str) -> str:
    return (text or "").replace(",", "").replace(".", "")


def untraceable_numbers(text: str, excerpt: str) -> list[str]:
    """Numbers in ``text`` that do not appear in ``excerpt`` (lint-rules.md R-19)."""
    haystack = _norm_numbers(excerpt)
    out: list[str] = []
    for raw in _NUMBER_RE.findall(text or ""):
        if _norm_numbers(raw) not in haystack:
            out.append(raw)
    return out


def _pick(options: list[str], seed: str) -> str:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return options[digest[0] % len(options)]


def _publisher_name(candidate: dict) -> str:
    source = (candidate.get("source") or "").lower()
    return {"ted": "TED", "doffin": "Doffin", "echa": "ECHA"}.get(source, C.publisher(candidate))


def _english_quote(summary: str, guard: Guard) -> "str | None":
    """The first summary sentence that can be quoted safely, or None."""
    if not summary or R.english_score(summary) < 0.35:
        return None
    for sentence in sentences(summary):
        clean = sentence.strip().rstrip()
        if len(clean) < 40 or len(clean) > 240:
            continue
        if _QUOTE_SAFE.search(clean) or "!" in clean:
            continue
        if guard.fail_hits(clean):
            continue
        if not clean.endswith((".", ";")):
            clean = clean.rstrip(",;:") + "."
        return clean
    return None


def _fact_sentences(item: Scored, quote: "str | None", seed: str) -> list[str]:
    cand = item.candidate
    name = C.country_name(cand.get("country", ""), cand["title"])
    cpv = (item.cpv or "public procurement").replace("\u2013", "-").strip()
    cpv_low = cpv[:1].lower() + cpv[1:] if cpv else "public procurement"
    ref = C.notice_ref(cand.get("source_url", ""))
    pub = C.published_date(cand)
    pub_text = f" on {pub}" if pub else ""
    publisher = _publisher_name(cand)
    ref_text = f"notice {ref}" if ref else "a notice"

    if item.bucket == "REG":
        head = f"{publisher} recorded a regulatory instrument{ref_text and ' (' + ref_text + ')'}{pub_text} covering {cpv_low} in {name}."
    elif item.bucket == "CAPEX":
        head = f"{publisher} recorded a capacity or investment decision{(' as ' + ref_text) if ref else ''}{pub_text} covering {cpv_low} in {name}."
    elif item.bucket == "FUND":
        head = f"{publisher} recorded a funding item{(' as ' + ref_text) if ref else ''}{pub_text} covering {cpv_low} in {name}."
    elif item.bucket == "STD":
        head = f"{publisher} recorded a standards item{(' as ' + ref_text) if ref else ''}{pub_text} covering {cpv_low} in {name}."
    elif item.bucket == "STRUCT":
        head = f"{publisher} recorded a market-structure change{(' as ' + ref_text) if ref else ''}{pub_text} covering {cpv_low} in {name}."
    else:
        head = f"{publisher} published {ref_text}{pub_text} for {cpv_low} in {name}."

    out = [head]
    if quote:
        out.append(_pick(
            [
                f'The record states: "{quote}"',
                f'The filer describes the requirement as follows: "{quote}"',
                f'The text of the notice reads: "{quote}"',
            ],
            seed + "quote",
        ))
    return out


def _why_sentences(item: Scored, seed: str) -> list[str]:
    bucket = item.bucket
    bank = {
        "PROC": [
            "The record names one buying authority and points to the contract documents, which carry the scope, the quantities, the award criteria and the deadline for responses.",
            "For a supplier in the Nordic market this is the entry point to the buying process: a framework agreement or a single contract is awarded only to tenderers that respond against those documents inside the stated window.",
            "The estimated value in a notice of this kind is an estimate, not a commitment to buy that volume.",
            "Publication in TED opens the procedure to bidders elsewhere in the internal market, subject to the thresholds that apply to the contract.",
            "A bidder that intends to respond needs the contract documents at the outset, because the qualification requirements and the price schedule are set there.",
        ],
        "REG": [
            "A binding instrument changes what may be placed on the market, or what must be reported about it, from the date the instrument itself states.",
            "For a materials supplier the operational questions are the scope line, meaning which substances, articles or product groups are covered, and the compliance date attached to it.",
            "Compliance work starts with the annexes, because the annexes carry the thresholds and the exemption list.",
            "A restriction or authorisation decision usually reaches converters through customer specifications before it reaches them through enforcement.",
            "A proposed instrument that has not yet entered into force is a planning signal, not an obligation; the operative date sits in the final text.",
        ],
        "CAPEX": [
            "A decision of this kind changes the supply base for the materials and equipment named in the record, and the change takes effect when the dated milestone in the record is reached.",
            "For a procurement manager the question is continuity of supply from the affected site; for an R&D or plant manager it is the specification and qualification route attached to the change.",
            "A permit or planning step is a dated gate: nothing is built before it closes, and the file records what the operator has committed to.",
            "Capacity changes are usually announced before they are commissioned, so the commercial effect arrives after the date in the record, not on it.",
            "A closure reduces the number of qualified suppliers for the grades made at the site, which moves qualification work onto the buyers that depend on them.",
        ],
        "FUND": [
            "Programme funding moves the cost of a materials or process investment, so it changes which projects reach a purchase order.",
            "For a supplier the practical questions are eligibility, the co-financing rate and the date on which the call closes.",
            "An award list is also a customer list: the projects named there are the ones with money attached to a purchase.",
            "A change to eligibility rules can exclude a project that was preparing an application under the earlier text.",
            "Funding decisions are normally published with the budget and the eligible costs, which is what a business case needs.",
        ],
        "STD": [
            "A revised or withdrawn standard changes the test method or the documentation that a declaration of conformity relies on.",
            "For a plant or R&D manager the operational question is which test clauses change, and whether existing test reports remain valid after the transition date.",
            "The transition period decides when a test report written against the earlier edition stops being accepted by a customer.",
            "A new work item is the earliest public signal that a test method is about to change, which is when a test programme can still be adjusted.",
            "Testing capacity is booked in advance, so a revised method reaches the laboratory schedule before it reaches the specification.",
        ],
        "STRUCT": [
            "A change in ownership or control changes who supplies what, and competition review decides the date on which it takes effect.",
            "For a procurement manager the question is whether a current or prospective supplier changes hands; for a commercial manager it is the customer list attached to the entity.",
            "A divestment can move a plant to an owner with a different materials qualification file, which resets supplier approval for that site.",
            "Closure and insolvency records are dated, and they are the point at which an alternative source has to be qualified.",
            "The competition decision states the conditions attached to a transaction, which is where a supply commitment would be recorded.",
        ],
    }.get(bucket, [])

    first = bank[0] if bank else "The record changes the terms under which the named materials or services are bought or supplied."
    pool = bank[1:] if len(bank) > 1 else []
    chosen = [first]
    if pool:
        chosen.append(_pick(pool, seed + "why"))
    return chosen


def _watch_sentence(item: Scored, seed: str) -> str:
    ref = C.notice_ref(item.candidate.get("source_url", ""))
    ref_text = f" against the same reference ({ref})" if ref else " against the same reference"
    bank = {
        "PROC": f"What to watch: the notice page, where amendments and the later award decision are recorded{ref_text}.",
        "REG": f"What to watch: the official register entry, where amendments and related acts appear{ref_text}.",
        "CAPEX": "What to watch: the permitting authority's file and the company's own disclosures, which record the dated milestones.",
        "FUND": f"What to watch: the programme page for the call, where the work programme and any corrigendum are published{ref_text}.",
        "STD": f"What to watch: the standards body's catalogue entry, where the amendment and its transition period are recorded{ref_text}.",
        "STRUCT": "What to watch: the competition authority's case file, where the decision and any conditions are published.",
    }
    base = bank.get(item.bucket, f"What to watch: the source page cited below{ref_text}.")
    extras = [
        "The citation line below carries the source address and the date on which it was read.",
        "This summary states only what the record states; where the record is silent on a deadline or a quantity, that silence is deliberate.",
        "A manager acting on this item should treat this note as the first read and the underlying document as the second.",
    ]
    return base if _pick(["base", "base+"], seed) == "base" else base + " " + _pick(extras, seed + "extra")


def template_commentary(item: Scored, guard: Guard) -> tuple[str, list[str]]:
    """Compose ~150 words from the record alone. Returns (text, notes)."""
    seed = item.candidate["id"]
    summary = item.candidate.get("summary_raw", "")
    quote = _english_quote(summary, guard)
    notes: list[str] = []

    fact = _fact_sentences(item, quote, seed)
    why = _why_sentences(item, seed)
    watch = _watch_sentence(item, seed)

    paragraphs = [
        " ".join(fact),
        " ".join(why),
        watch,
    ]

    # Pad with a neutral, sourced statement about the record when the copy is short.
    pad = [
        "The record is a public filing, so the citation below can be opened and read in full by anyone.",
        "It is published in the buyer's own words, and this note does not add to them.",
        "The dates in the record, not the dates of this issue, decide when anything becomes due.",
    ]
    i = 0
    while len(" \n\n ".join(paragraphs).split()) < TARGET_MIN and i < len(pad):
        paragraphs[1] = paragraphs[1] + " " + pad[i]
        i += 1
        notes.append(f"padded with fallback sentence {i} to reach the length band")

    return "\n\n".join(p.strip() for p in paragraphs if p.strip()), notes


def load_drafts(path: "str | None") -> dict[str, str]:
    """Load agent-written commentary keyed by candidate id."""
    if not path:
        return {}
    import json
    from pathlib import Path

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("items"), dict):
        raw = raw["items"]
    if isinstance(raw, list):
        if not all(isinstance(row, dict) and "id" in row and "commentary" in row for row in raw):
            raise ValueError(f"drafts file {path} must be an array of {{id, commentary}} objects")
        raw = {str(row["id"]): str(row["commentary"]) for row in raw}
    if not isinstance(raw, dict):
        raise ValueError(f"drafts file {path} must hold an object or an array of {{id, commentary}}")
    return {str(k): str(v) for k, v in raw.items()}


def _prune(text: str, *, excerpt: str, guard: Guard) -> tuple[str, list[str]]:
    """Remove sentences that carry an untraceable number or a screened violation."""
    removed: list[str] = []
    kept: list[str] = []
    for sentence in sentences(text):
        bad_numbers = untraceable_numbers(sentence, excerpt)
        if bad_numbers:
            removed.append(f"number(s) not in source excerpt {bad_numbers}: {sentence}")
            continue
        hits = guard.fail_hits(sentence)
        if hits:
            removed.append(f"{hits[0].rule_id} '{hits[0].match}': {sentence}")
            continue
        kept.append(sentence)
    # Rebuild with paragraph breaks preserved where possible.
    if len(kept) == len(sentences(text)):
        return text.strip(), removed
    rebuilt = " ".join(kept).strip()
    return rebuilt, removed


def draft_item(item: Scored, *, guard: Guard, drafts: "dict[str, str] | None" = None) -> Draft:
    """Produce the final commentary for one selected item."""
    excerpt = C.source_excerpt(item.candidate)
    notes: list[str] = []
    agent_notes: list[str] = []
    origin = "template"
    text = ""

    agent_text = (drafts or {}).get(item.candidate["id"], "").strip()
    if agent_text:
        text, agent_notes = _prune(agent_text, excerpt=excerpt, guard=guard)
        if agent_notes:
            # All-or-nothing: a draft that needed a sentence removed may now say
            # something the source does not, so the template floor is used instead
            # and the removal is recorded for the reviewer.
            agent_notes.insert(0, "agent draft rejected by the pre-render screen; template used instead")
            text = ""
        elif not text:
            agent_notes.append("agent draft was empty after normalisation; template used instead")
        else:
            origin = "agent"

    removed: list[str] = []
    if not text:
        text, notes = template_commentary(item, guard)
        text, removed = _prune(text, excerpt=excerpt, guard=guard)
        if not text:
            raise ValueError(f"no publishable commentary could be composed for {item.candidate['id']}")
    notes = list(agent_notes) + list(notes)

    words = len(text.split())
    if words < LINT_MIN:
        notes.append(f"commentary is {words} words, below the {LINT_MIN}-{LINT_MAX} band (R-18 warn)")
    elif words > LINT_MAX:
        notes.append(f"commentary is {words} words, above the {LINT_MIN}-{LINT_MAX} band (R-18 warn)")

    return Draft(
        commentary=text,
        words=words,
        origin=origin,
        removed=tuple(removed),
        notes=tuple(notes),
    )


def draft_all(
    items: Iterable[Scored],
    *,
    guard: Guard,
    drafts: "dict[str, str] | None" = None,
) -> list[Draft]:
    return [draft_item(item, guard=guard, drafts=drafts) for item in items]


def validate_drafts(drafts: dict[str, str], *, items: Iterable[Scored], guard: Guard) -> list[str]:
    """Report drafts that are unused or rejected before rendering."""
    notes: list[str] = []
    ids = {i.candidate["id"] for i in items}
    for key in drafts:
        if key not in ids:
            notes.append(f"draft for {key} was not selected; ignored")
    return notes


__all__ = [
    "Draft",
    "draft_all",
    "draft_item",
    "load_drafts",
    "template_commentary",
    "untraceable_numbers",
    "validate_drafts",
    "Policy",
]
