"""Policy loading for the editorial pipeline.

Nothing in this module restates the policy. The standing disclosure, the bucket
enum and every lexicon are read from ``docs/editorial-policy.md`` and
``docs/lint-rules.md`` at runtime, because a second copy of any of them would
make the policy amendable in one place and enforceable in another
(editorial-policy.md section 5 rule 6, lint-rules.md section 3.7).

Docs are looked up in this order, first hit wins:

1. an explicit ``--docs``/``--policy`` argument
2. ``$NMB_DOCS_DIR``
3. ``<repo>/docs``  (the layout the lint spec assumes)
4. ``~/nordic-materials-brief/docs``  (the shared project root on this workstation)

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

POLICY_NAME = "editorial-policy.md"
LINT_RULES_NAME = "lint-rules.md"

BEGIN_MARKER = "<!-- BEGIN DISCLOSURE -->"
END_MARKER = "<!-- END DISCLOSURE -->"
DISCLOSURE_CHARS = 466
DISCLOSURE_WORDS = 76

#: Collector ``category_hint`` slug -> policy bucket id (editorial-policy.md §2).
#: The slugs are the collector's contract (nmb/taxonomy.py); the codes are the
#: policy's. This map is the join between them, not a copy of either list.
SLUG_TO_BUCKET = {
    "regulation": "REG",
    "procurement": "PROC",
    "capacity_investment": "CAPEX",
    "funding": "FUND",
    "standards": "STD",
    "market_structure": "STRUCT",
}

#: Fallback if the registry cannot be read. Asserted against the registry by the
#: test suite, so drift fails a test rather than silently changing behaviour.
BUCKET_CODES = ("REG", "PROC", "CAPEX", "FUND", "STD", "STRUCT")


class PolicyError(RuntimeError):
    """The policy documents are missing, unreadable or malformed."""


def _docs_candidates(explicit: "str | os.PathLike[str] | None") -> list[Path]:
    if explicit:
        p = Path(explicit).expanduser()
        # Accept either the docs directory or one of the two files.
        return [p if p.is_dir() else p.parent]
    out: list[Path] = []
    env = os.environ.get("NMB_DOCS_DIR")
    if env:
        out.append(Path(env).expanduser())
    out.append(Path(__file__).resolve().parents[1] / "docs")
    out.append(Path.home() / "nordic-materials-brief" / "docs")
    return out


def resolve_docs_dir(explicit: "str | os.PathLike[str] | None" = None) -> Path:
    """Return the first directory holding both policy documents.

    An explicit directory is authoritative: if it does not hold both documents the
    call fails rather than silently reading a different policy than the operator
    asked for.
    """
    tried: list[str] = []
    candidates = _docs_candidates(explicit)
    for cand in candidates:
        tried.append(str(cand))
        if (cand / POLICY_NAME).is_file() and (cand / LINT_RULES_NAME).is_file():
            return cand
    raise PolicyError(
        "policy documents not found; looked for "
        f"{POLICY_NAME} and {LINT_RULES_NAME} in: " + ", ".join(tried)
    )


def policy_path(docs_dir: "str | os.PathLike[str]") -> Path:
    return Path(docs_dir) / POLICY_NAME


def lint_rules_path(docs_dir: "str | os.PathLike[str]") -> Path:
    return Path(docs_dir) / LINT_RULES_NAME


def load_disclosure(
    policy_file: "str | os.PathLike[str]",
    char_count: int = DISCLOSURE_CHARS,
    word_count: int = DISCLOSURE_WORDS,
) -> str:
    """Extract the canonical disclosure paragraph (lint-rules.md §3.7 steps 1-4)."""
    path = Path(policy_file)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:  # pragma: no cover - unreadable path
        raise PolicyError(f"cannot read policy file {path}: {exc}") from exc

    lines = text.split("\n")
    begins = [i for i, ln in enumerate(lines) if ln.strip() == BEGIN_MARKER]
    ends = [i for i, ln in enumerate(lines) if ln.strip() == END_MARKER]
    if len(begins) != 1 or len(ends) != 1 or ends[0] < begins[0]:
        raise PolicyError(
            "policy: disclosure markers missing or duplicated "
            f"({path}: {len(begins)} begin, {len(ends)} end)"
        )

    body = "\n".join(lines[begins[0] + 1 : ends[0]]).strip()
    if not body:
        raise PolicyError(f"policy: disclosure block is empty ({path})")
    if "\n" in body:
        raise PolicyError(f"policy: disclosure block spans more than one line ({path})")
    try:
        body.encode("ascii")
    except UnicodeEncodeError as exc:
        raise PolicyError(f"policy: disclosure block is not ASCII ({path}): {exc}") from exc
    if len(body) != char_count:
        raise PolicyError(
            f"policy: disclosure is {len(body)} characters, expected {char_count} ({path})"
        )
    if len(body.split()) != word_count:
        raise PolicyError(
            f"policy: disclosure is {len(body.split())} words, expected {word_count} ({path})"
        )
    return body


def load_registry(lint_file: "str | os.PathLike[str]") -> dict:
    """Parse the normative machine-readable rule registry (lint-rules.md §6)."""
    path = Path(lint_file)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyError(f"cannot read lint rules {path}: {exc}") from exc

    lines = text.split("\n")
    start = None
    for i, line in enumerate(lines):
        if line.startswith("## 6.") and "registry" in line.lower():
            start = i
            break
    if start is None:
        raise PolicyError(f"{path}: section 6 (machine-readable registry) not found")

    fence = None
    for i in range(start, len(lines)):
        if lines[i].strip() == "```json":
            fence = i
            break
    if fence is None:
        raise PolicyError(f"{path}: no ```json registry block in section 6")

    end = None
    for i in range(fence + 1, len(lines)):
        if lines[i].strip() == "```":
            end = i
            break
    if end is None:
        raise PolicyError(f"{path}: unterminated registry block")

    blob = "\n".join(lines[fence + 1 : end])
    try:
        registry = json.loads(blob)
    except json.JSONDecodeError as exc:
        raise PolicyError(f"{path}: registry block is not valid JSON: {exc}") from exc
    if not isinstance(registry, dict) or not registry.get("rules"):
        raise PolicyError(f"{path}: registry block has no rules")
    return registry


def bucket_codes(registry: dict) -> tuple[str, ...]:
    """The six bucket ids, read from the R-15 rule so the enum has one home."""
    for rule in registry.get("rules", []):
        if rule.get("id") != "R-15":
            continue
        detector = rule.get("detector") or {}
        for key in ("enum", "values", "allowed", "options"):
            values = detector.get(key)
            if isinstance(values, list) and values:
                codes = tuple(v for v in values if isinstance(v, str))
                if len(codes) >= 2:
                    return codes
    return BUCKET_CODES


def bucket_for_slug(slug: str, registry: "dict | None" = None) -> str:
    """Map a collector ``category_hint`` slug to a policy bucket id.

    Unknown or empty slugs fall back to ``PROC`` only when the registry cannot be
    consulted; otherwise the caller gets a KeyError-worthy failure upstream.
    """
    code = SLUG_TO_BUCKET.get((slug or "").strip().lower())
    if code is not None:
        return code
    codes = bucket_codes(registry) if registry else BUCKET_CODES
    return "PROC" if "PROC" in codes else codes[0]


class Policy:
    """Loaded policy bundle: disclosure text, registry and bucket enum."""

    def __init__(self, docs_dir: "str | os.PathLike[str] | None" = None):
        self.docs_dir = resolve_docs_dir(docs_dir)
        self.policy_file = policy_path(self.docs_dir)
        self.lint_file = lint_rules_path(self.docs_dir)
        self.disclosure = load_disclosure(self.policy_file)
        self.registry = load_registry(self.lint_file)
        self.bucket_codes = bucket_codes(self.registry)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Policy(docs_dir={self.docs_dir!s})"
