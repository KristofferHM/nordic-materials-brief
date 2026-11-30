# Editorial pipeline

Turns the weekly candidate set into a review-ready issue: score, select, draft,
render three artefacts, then call the pre-send lint and refuse to succeed unless
it passes.

```bash
# dry run: score, select and draft, write nothing (this is the Tuesday 07:00 sanity check)
python -m nmb.pipeline --candidates out/candidates.json --dry-run

# produce the issue
python -m nmb.pipeline --candidates out/candidates.json --out out --count 8

# drop one item (a review finding) and refill the slot from the next eligible item
python -m nmb.pipeline --candidates out/candidates.json --out out --count 8 \
  --drafts out/drafts.json --exclude <candidate_id>

# then the gate, on its own, if you want to see the violation list
python -m nmb.lint out/issue.json out/issue.md out/issue.html
```

Exit codes: `0` written and gate green (warn-only allowed); `1` a `fail`
violation blocked the build (the artefacts are still on disk, marked `rejected`
in `out/scoring.json`); `2` usage/input error, or the lint was unavailable.

## What is on disk after a run

| File | What it is |
|------|------------|
| `out/issue.md` | Editor's copy. `# Nordic Materials Brief - <date>`, items `## <nn>. <title>`, citation line as each item's last line, `---`, disclosure. |
| `out/issue.html` | The email. Table layout, inline CSS, 600px, no external CSS/JS/fonts, one `data-item-id` per item, disclosure inside `data-disclosure="true"`. |
| `out/issue.json` | The structured issue (lint-rules.md §4), plus audit-only extras (`candidate_id`, `commentary_words`, `commentary_origin`). |
| `out/scoring.json` | Audit trail: every candidate's score, features and problems; the full selection with the cut line; every rejection with a reason; the lint result. Not sent anywhere. |

## Stage by stage

**1. Score (`nmb/score.py`).** Every candidate gets a 0-1 score and a one-line
reason naming the features that paid. Weights: bucket (REG .28 > CAPEX .24 >
FUND/STD/STRUCT .22 > PROC .06), materials vocabulary (.07 per group, cap .28),
CPV category (.04-.24 in-sector, -.20 service), stated value (.12/.08/.04),
recency (.08/.05/.02), English summary (.06), primary source (.05). Ranking is by
score, then publication date, then id - fully deterministic, so a re-run of the
same week reproduces the same issue.

**2. Eligibility (`nmb/score.py`, `nmb/guard.py`).** Before ranking, a candidate is
dropped if it fails the primary-source test: no usable retrieval date, no
publication date, a malformed/private/shortened URL (R-09), an aggregator or wire
host (R-10), a retrieval date after the issue date, or a source title that the
policy screen would force us to repeat (R-01 named individual, R-05 superlative).
A high score never promotes an ineligible item; the rejection is recorded with
its reason.

**3. Select (`nmb/select.py`).** Near-duplicates collapse (accent-folded,
stop-worded, stemmed token overlap >= 0.72, which catches TED "second time
publication" rows). The rest rank by score, with a floor at 55% of the best score
of the week - a short issue beats a padded one. Caps (3 per bucket, 2 per CPV
category by default) shape the first pass; a fill pass then reaches the requested
count. The cut line and the best held-out item are recorded, so every inclusion
and exclusion has a numeric answer in `out/scoring.json`.

**4. Draft (`nmb/draft.py`).** Two paths, one validator:

- `--drafts PATH`: agent- or editor-written commentary, keyed by candidate id
  (`{"<candidate id>": "text"}`), or `{"items": {...}}`, or an array of
  `{"id", "commentary"}`. This is the production path.
- template: a deterministic floor composed only from the candidate record. It
  states what the record says, what the record *type* means procedurally, and
  what to watch. It never asserts a market fact and never translates a
  Nordic-language summary - it quotes a summary sentence only when the summary
  reads as English.

Both paths go through the same checks: numbers not present in `source.excerpt`
are removed (policy §3.5), sentences the pre-send lint would reject are removed,
and an agent draft that loses *any* sentence is rejected wholesale in favour of
the template (a draft with a hole in it may say something the source does not).
Word band 120-180, target 150.

**5. Render (`nmb/render.py`).** One in-memory model, three artefacts. The
disclosure string is passed in from `docs/editorial-policy.md`; it is never
written into code and never edited per issue.

**6. Gate (`nmb/lintgate.py`).** Calls `nmb.lint.check(issue_json, issue_md,
issue_html, policy_path=...)`. Any `fail` violation means the build does not go
out. A missing or crashing lint is **not** a pass: it exits `2` and records
`releasable: false`. `--allow-lint-unavailable` exists for development only; it
writes the artefacts, prints a warning, and records `status:
written_unchecked` with `releasable: false`.

## Flags

| Flag | Default | Notes |
|------|---------|-------|
| `--candidates` | `out/candidates.json` | collector output |
| `--out` | `out` | artefact directory |
| `--issue-date` | Wednesday after the newest notice | derived from the data, not the clock |
| `--count` | 8 | brief says 6-10 |
| `--per-bucket-cap` / `--per-cpv-cap` | 3 / 2 | diversity preference, relaxed by the fill pass |
| `--min-score` | 0.05 | absolute floor; the 55% relative floor also applies |
| `--drafts` | none | agent-written commentary |
| `--sponsor` / `--sponsor-copy` | none | labelled block above item 1, never inside an item |
| `--edition` | 1 | printed in the lead line |
| `--published-at` | now | ISO timestamp with offset, for reproducible runs |
| `--docs` | repo `docs/`, then `~/nordic-materials-brief/docs` | policy documents |
| `--lint-config` | none | JSON passed through to the lint |
| `--dry-run` | off | score, select, draft; write nothing |
| `--allow-lint-unavailable` | off | development only; issue is not releasable |
| `--json` | off | print the full run report |

## Policy documents are read, not copied

`nmb/policy.py` finds `docs/editorial-policy.md` and `docs/lint-rules.md`
(explicit `--docs`, then `$NMB_DOCS_DIR`, then `<repo>/docs`, then
`~/nordic-materials-brief/docs`) and extracts the disclosure between
`<!-- BEGIN DISCLOSURE -->` and `<!-- END DISCLOSURE -->`, asserting 466
characters, 76 words, ASCII, one line. The prose lexicons the screen uses come
from the normative registry (lint-rules.md §6) at runtime, so there is no second
copy of either to drift.

## Known limits

- **The template drafter is a floor, not editorial copy.** It is factual and
  lint-clean, and it reads like a template. A real issue should be sent with
  agent/editor drafts via `--drafts`.
- **The screen is advisory and narrower than the lint.** It implements R-01..R-05,
  R-11, R-17 and the URL checks only, and it never decides whether an issue goes
  out. The lint is authoritative and always runs.
- **English detection is a heuristic.** A summary that mixes languages may be
  quoted or skipped imperfectly; the reviewer reads the rendered issue anyway.
- **Retrieval dates are inherited from the collector.** `retrieved_at` is when the
  source page was first collected, not when this run started. A re-run does not
  re-fetch, so R-20 (`stale_days`) is the reviewer's signal that a page needs
  re-reading.
- **Score weights are editorial judgement.** They are in one table at the top of
  `nmb/score.py` and one term table in `nmb/relevance.py`, so they can be
  reviewed and changed in a single place; changing them changes what the week
  looks like.
