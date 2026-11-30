# Pre-send lint - implementation notes

The normative specification is [`lint-rules.md`](lint-rules.md). This file says
where the code lives, how to run it, how to change it, and the four places where
the implementation had to interpret the specification. Read this before editing
anything under `nmb/lint*`.

```
nmb/lint.py             the engine: preprocessing, segmentation, 22 detectors, output
nmb/lint_rules.py       GENERATED rule registry + config defaults (do not hand-edit)
tools/build_lint_rules.py    regenerates nmb/lint_rules.py from lint-rules.md section 6/12
tools/make_lint_fixtures.py  regenerates the conformance fixtures from one clean model
tests/test_lint.py                     behaviour, CLI, exit codes, determinism
tests/test_lint_spec_conformance.py    spec <-> code mirror, vectors, disclosure guards
tests/fixtures/lint/F-00 .. F-22, S-00 the conformance issues (generated, committed)
```

## Running it

```
# the gate - exit 0 clean, 1 any fail-severity violation, 2 usage/IO/policy error
python -m nmb.lint out/issue.json out/issue.md out/issue.html

# optional
python -m nmb.lint ... --policy docs/editorial-policy.md --config lint.config.json --json
```

From the render pipeline:

```python
from nmb.lint import check

violations = check(issue_json, issue_md, issue_html, policy_path=None, config=None)
blocking = [v for v in violations if v.severity == "fail"]
```

`check()` takes three filesystem paths; `check_texts(json_text, md_text,
html_text)` takes the three artefacts as strings when the renderer has not
written them yet. Both raise `nmb.lint.LintError` for the exit-2 conditions
(missing file, bad artefact set, malformed policy, malformed JSON, bad config) -
never return an empty list, because "not checked" must never read as "passed".
`nmb/lintgate.py` already wraps this contract for the pipeline: `unavailable`
and `error` are both fatal to a real run.

## Adding a rule: one place, then two mirrors

There is exactly one place rule *data* lives: the specification's section 6
registry. `nmb/lint_rules.py` is generated from it, and
`tests/test_lint_spec_conformance.py` fails if the two ever differ. So:

1. **Edit the specification first.** `docs/lint-rules.md`: a section 5 entry
   (description, detection, message template, examples), a row in the section 5
   table, an entry in the section 6 registry with `id`, `severity`, `unit`,
   `surfaces`, `detector`, `message` and at least two `positive` and two
   `negative` vectors, a section 9 fixture row if it is `fail`, and - if it
   introduces a prohibition - a `P-` clause plus a section 7 matrix row.
2. **Regenerate the registry copy:** `python tools/build_lint_rules.py`. If the
   detector `kind` is new, add the branch to `_Checker.run()` in `nmb/lint.py`
   (that is the only code a new *kind* needs; a new rule built on an existing
   kind needs no code at all).
3. **Add the fixture** to `tools/make_lint_fixtures.py` (one seeded change in
   the `build()` function, one row in `EXPECTED`), then
   `python tools/make_lint_fixtures.py` and `python tools/make_lint_fixtures.py --check`.
4. **Run** `python -m unittest discover -s tests -t .`.

Rule ids are append-only; a rule is never renumbered and never weakened to make
a real issue pass - the policy is amended first, deliberately.

The independence guard is part of the test suite: `RuleIndependenceTest` asserts
that all 18 `fail` rules are individually triggerable and that F-01..F-18 each
fire exactly one rule id. If a new lexicon overlaps an old one, that test fails -
which is the signal to make the lexicons disjoint rather than to relax a rule.

## Where the disclosure lives

Only in `docs/editorial-policy.md`, between `<!-- BEGIN DISCLOSURE -->` and
`<!-- END DISCLOSURE -->`. The lint, the renderer and the fixture generator all
call `load_canonical()` / `canonical_disclosure()` at run time; no literal copy
exists in code. `test_no_second_copy_of_the_disclosure` greps the source tree for
the first eight words and fails on any hit outside the policy file (rendered
issues under `out/` and `tests/fixtures/lint/` are exempt: that is output, not a
definition).

## Interpretations (deviations you should know about)

The specification is normative; these four points are places where a literal
reading contradicts another normative statement, so the engine chose the reading
that keeps both true. Each is exercised by a test.

| # | Where | Conflict | Resolution |
|---|-------|----------|------------|
| D-1 | R-14 vs policy 7.4 | The mandatory disclosure contains the sentence "Sponsored placements, where present, are labelled as sponsorship", so an unsponsored issue would fire R-14 on its own required boilerplate. | The artefact's own disclosure text is excluded from the R-14 `Sponsored` scan. An altered disclosure is R-13's finding. `test_clean_fixture_is_silent` and `S-00` pin this. |
| D-2 | R-16 vs R-12 | R-16's vector "html has no disclosure element" is positive, but F-12 deletes the disclosure from all three artefacts and must fire R-12 only. | R-16 reports disclosure *divergence* (present in some artefacts, absent in others) and stays silent on uniform absence. Both fixtures pass. |
| D-3 | R-22 scope | Section 4 makes `source.url`, `source.retrieved_date` and `commentary` required with length bounds, but F-06/F-07/F-18 must fire only R-06/R-07/R-22 respectively. | R-22 validates what section 4 calls normative - types, required fields, patterns - for the issue object and the item shell, and does not re-check fields owned by a presence rule (`source.url` -> R-06, `source.retrieved_date` -> R-07, `bucket` value -> R-15, item id shape -> R-21, disclosure text -> R-12/R-13). Length bounds and enums are R-18/R-15's. |
| D-4 | sentence splitting | `(?<=[.!?])\s+` splits `J. Smith told ...` into two sentences, so R-01's own registry vector could never fire. | A split is refused when the preceding token is a lone capital initial. `test_prose_vectors` runs all 89 registry vectors. |

Two smaller notes, not conflicts:

- The R-13 message in section 5 mentions "476 characters" in prose while the
  canonical paragraph, the message template and section 12 all say 466. The
  engine reports 466 (the registry value).
- Offsets: JSON findings report `@0` as section 8.1 requires; Markdown and HTML
  findings report the character index in the normalised artefact text, with
  Markdown emphasis removed through an index map so offsets survive rule M1.

## Determinism and offline behaviour

Sorted output, no set iteration in the report, no clock and no network:
`DeterminismTest` runs the CLI under three `PYTHONHASHSEED` values and asserts
byte-identical stderr, and runs every fixture with `socket.socket`,
`socket.create_connection` and `socket.getaddrinfo` patched to raise.

## Config

`lint.config.json` is optional; section 12 defaults apply when it is absent.
`aggregator_hosts` and `companies` can only be *extended* - `resolve_config`
unions them with the built-ins, so a config file cannot silently disable R-10 or
narrow the company gazetteer.
