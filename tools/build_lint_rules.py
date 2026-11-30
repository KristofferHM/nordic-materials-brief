"""Generate nmb/lint_rules.py from the normative registry in docs/lint-rules.md.

The specification is the single source of truth: section 6 holds the machine
registry, section 12 the config defaults.  This script transcribes both into a
reviewable Python literal so that the engine (nmb/lint.py) has exactly one code
location for rule data, as required by section 10.

Usage:  python tools/build_lint_rules.py [--spec PATH] [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import pprint
import sys

DEFAULT_SPEC = pathlib.Path("docs/lint-rules.md")
DEFAULT_OUT = pathlib.Path("nmb/lint_rules.py")

HEADER = '''"""Machine-readable rule registry for the Nordic Materials Brief lint.

GENERATED FILE - do not edit by hand.

Source of truth: docs/lint-rules.md, section 6 (rule registry) and section 12
(config defaults).  Regenerate with:

    python tools/build_lint_rules.py

To add or amend a rule, edit the specification first (section 5 prose, section 6
registry, section 9 fixture row), then regenerate.  See
docs/lint-implementation.md, "Adding a rule".
"""

from __future__ import annotations

REGISTRY = '''


def extract_fenced_json(text: str, marker: str, lang: str = "```json") -> dict:
    """Return the first fenced JSON block that follows ``marker``."""
    start = text.index(marker)
    fence_open = text.index(lang, start)
    body_start = text.index("\n", fence_open) + 1
    fence_close = text.index("\n```", body_start)
    return json.loads(text[body_start:fence_close])


def render(spec_path: pathlib.Path) -> str:
    text = spec_path.read_text(encoding="utf-8")
    registry = extract_fenced_json(text, "\n## 6. Machine-readable registry (normative)\n")
    config = extract_fenced_json(text, "\n## 12. Config defaults\n")

    body = pprint.pformat(registry, width=100, sort_dicts=False)
    cfg = pprint.pformat(config, width=100, sort_dicts=False)

    parts = [HEADER, body, "\n\nRULES = REGISTRY[\"rules\"]\n"]
    parts.append("RULE_BY_ID = {rule[\"id\"]: rule for rule in RULES}\n")
    parts.append("LEXICONS = REGISTRY[\"lexicons\"]\n")
    parts.append("STOPLISTS = REGISTRY[\"stoplists\"]\n")
    parts.append("AGGREGATOR_HOSTS = REGISTRY[\"aggregator_hosts\"]\n")
    parts.append("SCOPE_EXCLUSIONS = REGISTRY[\"scope_exclusions\"]\n\n")
    parts.append("# docs/lint-rules.md section 12, minus the policy path (resolved at run time).\n")
    parts.append("CONFIG_DEFAULTS = ")
    parts.append(cfg)
    parts.append("\n")
    return "".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", default=str(DEFAULT_SPEC))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--check", action="store_true", help="exit 1 if the file is stale")
    args = parser.parse_args(argv)

    spec_path = pathlib.Path(args.spec)
    out_path = pathlib.Path(args.out)
    content = render(spec_path)

    if args.check:
        current = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
        if current != content:
            print("stale: %s does not match %s" % (out_path, spec_path), file=sys.stderr)
            return 1
        print("ok: %s matches %s" % (out_path, spec_path))
        return 0

    out_path.write_text(content, encoding="utf-8")
    print("wrote %s (%d bytes)" % (out_path, len(content.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
