"""The gate: call the pre-send lint and refuse to declare success without it.

lint-rules.md §2 gives the programmatic surface:

    from nmb.lint import check
    violations = check(issue_json, issue_md, issue_html, policy_path=..., config=...)

The implementation of that module is a separate task (t_4ac267ef). This adapter
exists so the pipeline can depend on the *contract* now:

* module present, no ``fail`` violation  -> ``pass``
* module present, any ``fail`` violation -> ``fail`` (the build does not go out)
* module absent                          -> ``unavailable``, which is fatal to a
  real run (exit 2) unless the operator passes ``--allow-lint-unavailable``,
  which is recorded in the audit trail as ``releasable: false``
* module raises                          -> ``error`` (also fatal)

Exit code 2 is never a content verdict (lint-rules.md §2), and neither is
``unavailable``: the issue has not been checked, so it has not passed.

Stdlib only, Python 3.10.
"""

from __future__ import annotations

import importlib
import traceback
from typing import NamedTuple

PASS = "pass"
FAIL = "fail"
UNAVAILABLE = "unavailable"
ERROR = "error"


class GateResult(NamedTuple):
    status: str
    blocking: tuple
    warnings: tuple
    detail: str

    @property
    def ok(self) -> bool:
        return self.status in (PASS, FAIL) and not self.blocking

    @property
    def releasable(self) -> bool:
        return self.status == PASS


def _as_rows(violations: object) -> tuple[list, list]:
    blocking: list = []
    warnings: list = []
    for v in violations or ():
        if isinstance(v, dict):
            severity = str(v.get("severity", "fail"))
        else:
            severity = str(getattr(v, "severity", "fail"))
        (blocking if severity == "fail" else warnings).append(v)
    return blocking, warnings


def _call_check(lint, issue_json, issue_md, issue_html, policy_path, config):
    """Call ``lint.check`` with paths, falling back to read-in content."""
    kwargs = {"policy_path": str(policy_path)}
    if config is not None:
        kwargs["config"] = config
    try:
        return lint.check(str(issue_json), str(issue_md), str(issue_html), **kwargs)
    except TypeError:
        import json
        from pathlib import Path

        parsed = json.loads(Path(issue_json).read_text(encoding="utf-8"))
        md_text = Path(issue_md).read_text(encoding="utf-8")
        html_text = Path(issue_html).read_text(encoding="utf-8")
        return lint.check(parsed, md_text, html_text, **kwargs)


def run_gate(
    issue_json,
    issue_md,
    issue_html,
    *,
    policy_path,
    config=None,
) -> GateResult:
    try:
        lint = importlib.import_module("nmb.lint")
    except ImportError as exc:
        return GateResult(
            UNAVAILABLE,
            (),
            (),
            f"nmb.lint is not importable ({exc}); the issue has not been checked",
        )
    if not hasattr(lint, "check"):
        return GateResult(UNAVAILABLE, (), (), "nmb.lint has no check() function")

    try:
        violations = _call_check(lint, issue_json, issue_md, issue_html, policy_path, config)
    except Exception as exc:  # noqa: BLE001 - a crashing lint must not read as a pass
        return GateResult(ERROR, (), (), f"lint raised {type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}")

    blocking, warnings = _as_rows(violations)
    status = FAIL if blocking else PASS
    detail = f"{len(blocking)} fail, {len(warnings)} warn"
    return GateResult(status, tuple(blocking), tuple(warnings), detail)


def describe(violation) -> str:
    if isinstance(violation, dict):
        return " ".join(
            str(violation.get(k, "")) for k in ("rule_id", "severity", "location", "message")
        ).strip()
    parts = [
        getattr(violation, "rule_id", ""),
        getattr(violation, "severity", ""),
        getattr(violation, "location", ""),
        getattr(violation, "message", ""),
    ]
    return " ".join(str(p) for p in parts if p).strip()
