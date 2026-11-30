# Nordic Materials Brief — collector

Data-collection layer for Nordic Materials Brief: pulls open Nordic/EU materials
and manufacturing signals into SQLite and emits a weekly candidate set for the
editorial pipeline.

**Hard constraints (met):** Python 3.10, standard library only
(`urllib.request`, `sqlite3`, `json`, `hashlib`, `html.parser`, `datetime`,
`argparse`). No third-party packages, no paid API subscriptions, no scraping
behind logins.

---

## Licence and what this repository does not contain

Source-available, **all rights reserved** — see [LICENSE](LICENSE). Reading and
reference only; no reuse, modification or redistribution without written permission.

Included: the collectors, the relevance and scoring pipeline, the drafting and render
layer, the 22-rule compliance lint with its specification, the editorial policy and the
weekly runbook.

Not included: the commercial plan and the issue ledger. They are operating documents
maintained in a private repository, and no module here reads them at runtime — the
pipeline runs from `docs/editorial-policy.md` and `docs/lint-rules.md` alone.

---

## Quickstart

```bash
python -m nmb.collect --week 2026-W48
```

Writes `out/candidates.json` (default) and updates `data/nmb.sqlite` (default).
Nothing else is required: TED and EUR-Lex need no credentials, Doffin is skipped
with a warning when its key is absent, and ECHA blocks are queued for manual
review.

Options:

| Flag | Default | Meaning |
| --- | --- | --- |
| `--week YYYY-Www` | required | ISO week (Monday–Sunday) to collect |
| `--db PATH` | `data/nmb.sqlite` | SQLite store |
| `--out PATH` | `out/candidates.json` | candidate file |
| `--sources` | `ted,doffin,echa` | comma-separated subset |
| `--max-pages` | `5` | max API pages per source |
| `--page-size` | `250` | results per page (TED's maximum) |
| `--quiet` | off | suppress per-item logging (warnings still print) |

Exit codes: `0` success, `1` TED (primary source) failed or the week produced no
candidates, `2` bad arguments.

Example output (truncated):

```json
[
  {
    "id": "nmb-3f0f5a1c9d2b7e64",
    "source": "ted",
    "source_url": "https://ted.europa.eu/en/notice/-/detail/824887-2026",
    "published_date": "2026-11-27",
    "title": "Upphandlingen omfattar tillverkning av komponenter för växellåda …",
    "summary_raw": "…",
    "country": "SE",
    "category_hint": "procurement",
    "retrieved_at": "2026-11-30T00:14:07Z"
  }
]
```

`id` is `"nmb-" + sha256(source:source_id)[:16]` — deterministic, so re-running a
week reproduces byte-identical ids. `retrieved_at` is the timestamp of the
**first** insertion, so it is stable across re-runs too.

---

## Storage

`nmb/db.py` creates three tables on first run:

```
raw_items(source, source_id, payload_json, fetched_at, week)
items(id, source, source_id, title, summary_raw, source_url, published_date,
      country, category_hint, content_hash, retrieved_at, week)
manual_review(source, source_url, reason, detail, week, created_at)
```

Dedupe has two independent guards, both enforced with `INSERT OR IGNORE`:

1. `UNIQUE(source, source_id)` — the same notice is never stored twice.
2. `UNIQUE(content_hash)` where `content_hash = sha256(normalize(title) + "|" +
   published_date)` — the same event arriving under two ids (for example a
   Norwegian notice that appears in both TED and Doffin) is stored once.

`normalize()` collapses whitespace and casefolds, so cosmetic differences do not
defeat dedupe. Re-running any week adds **zero** rows; the acceptance test
asserts that with byte comparison of two consecutive `candidates.json` files
(`tests/test_cli.py::test_second_identical_run_is_byte_identical_with_zero_new_rows`).

The candidate set is rebuilt from the database by publication date, not from the
current run's inserts, which is what makes the second run identical rather than
empty.

---

## Sources

### 1. TED — EU Publications Office (primary, no credentials)

`POST https://api.ted.europa.eu/v3/notices/search` — verified live, anonymous,
HTTP 200.

The expert query (see `nmb/sources/ted.py::build_query`):

```
(buyer-country IN (SWE NOR DNK FIN)) AND
(classification-cpv IN (09* 14* 24* 25* 26* 31* 34* 38* 42* 43* 44* 73* 90*)) AND
publication-date>=20261123 AND publication-date<=20261129
SORT BY publication-date DESC
```

Two API behaviours worth knowing, both found by probing:

* **Sorting lives in the query, not the request body.** The body has no sort
  parameter and unknown properties are silently ignored; without the
  `SORT BY … DESC` clause the API returns the oldest notices of the window first.
* **Page-number paging is not stable inside a single day.** With
  `paginationMode: PAGE_NUMBER` a second page can repeat a notice already
  returned by the first (`827016-2026` showed up on pages 1 and 2 when probed).
  Consecutive runs therefore returned different slices — run 1 inserted 348 items,
  run 2 immediately after inserted 6 more. That breaks the idempotency guarantee.

The adapter uses **`paginationMode: "ITERATION"`** instead: the first response
carries an opaque `iterationNextToken`, the next request sends it back, and pages
are disjoint (verified: no overlap between recorded page 1 and page 2). Same week,
same ids, same rows, every run. `limit` is 250, the documented per-page maximum.

`totalNoticeCount` is the API's own count and includes multiple *versions* of a
notice (`onlyLatestVersions: true` lowers it from 367 to 358), so it does not
equal the number of unique publication numbers an iteration yields — 331 unique
for 2026-W48, stable across three consecutive probes. The collector reports both
`fetched` (unique ids seen) and `total_reported`, and never treats them as equal.

A run-level `seen` set also guards against a repeated id, so even a misbehaving
token cannot create a duplicate row.

CPV coverage targets materials and manufacturing: mining and basic metals,
chemical products, rubber and plastics, non-metallic minerals, electrical
machinery, transport equipment, lab equipment, industrial machinery,
construction materials, R&D services and environmental services. `45*`
(construction works) and `71*` (architecture services) are deliberately excluded —
they swamp the week with works contracts that carry no material signal. Override
without touching code:

```bash
NMB_CPV_PREFIXES="24,25,26,31" python -m nmb.collect --week 2026-W48
```

For reference, the default query returned 367 notices for 2026-W48.

### 2. EUR-Lex — EU legal acts (primary, no credentials)

`POST https://publications.europa.eu/webapi/rdf/sparql` (Publications Office
Cellar), `format=application/sparql-results+json` — verified live on 2026-11-30,
HTTP 200, no key, no account. This is the `REG` bucket's source: the tender
databases cannot supply a rule change, and a rule change binds every buyer.

The collector issues **two** queries (`nmb/sources/eurlex.py::build_date_query`
and `::build_title_query`): a cheap date scan of sector-3 works in the week, then
the English titles of exactly those works.

```sparql
# 1. the week's legislation works (cheap: CELEX, date, type only)
?work cdm:resource_legal_id_celex ?celex .
FILTER(STRSTARTS(STR(?celex), "3"))
?work cdm:work_date_document ?date .
FILTER(STR(?date) >= "2026-11-23" && STR(?date) <= "2026-11-29")

# 2. English titles, for the works named in step 1
VALUES ?work { <…cellar/18b4736a…> … }
?expr cdm:expression_belongs_to_work ?work ;
      cdm:expression_uses_language <…/language/ENG> ;
      cdm:expression_title ?title .
```

Four Cellar behaviours worth knowing, all found by probing:

* **Typed literals match nothing.** `cdm:resource_legal_id_celex "32023R0956"`
  returns zero rows; `FILTER(STR(?celex) = "32023R0956")` returns the work. Every
  filter in the adapter therefore wraps the value in `STR()`.
* **`cdm:work_date_publication` is not populated** for recent acts, and the OJ
  resource's `publication_general_date_publication` is missing for them too. The
  date used is `cdm:work_date_document`, the date printed on the act ("… of 25
  November 2026 …"). The printed OJ day can be one day later: 2026/2593 was in
  OJ L of 26.11.2026 while the act carries 25.11.2026. Both are real dates; the
  brief files the act by the one on its face, and `docs/runbook.md` Appendix F
  records the difference.
* **Joining the titles into the date query is a trap.** That single query is
  evaluated corpus-wide and came back in 40 s once, then timed out past 240 s.
  Split into the two queries above, 2026-W48 costs **5 s + 0.2 s**.
* **`OPTIONAL` around the title join, or a literal `VALUES` CELEX, returns
  nothing.** The title join stays required and is keyed on the work URI.

What is kept: acts whose English title carries a materials or substance-control
signal — REACH/SVHC and the base act 1907/2006, RoHS, ELV, CBAM, ESPR/ecodesign,
chemicals, biocides, plant protection, mercury/cadmium/creosote/PFAS, steel and
metals, cement, glass, polymers, batteries, critical raw materials, recycling,
waste, packaging, construction products, semiconductors, end-of-life vehicles.
Dropped on purpose: **corrigenda** (they correct a text, they do not change a
rule), and institutional or foreign-policy acts that merely contain a material
word — "chemical weapons", sanctions "restrictive measures", military missions,
ECB appointments. For 2026-W48 the query returned 26 acts with an English title
out of 41 sector-3 works in the window; 3 matched the materials test before the
GMO-authorisation false positive was removed, 2 after (2026/2593 REACH Annex XVII
creosote restriction, 2026/2626 biocidal-product authorisation).

Every item is `category_hint: "regulation"` by construction
(`nmb/taxonomy.py::LEGAL_INSTRUMENT_SOURCES`), so a title that happens to mention
"standards" or "grant" cannot move an act out of `REG`, and `REG` items are exempt
from the materials scope gate in `nmb/score.py`.

The citation is the EUR-Lex CELEX page,
`https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32026R2593`. EUR-Lex
answers automated clients with HTTP 202 and an empty body (a bot wall at the
portal); the collector never reads that page — every field comes from the Cellar
API above — it only cites it for the reader.

```bash
python -m nmb.collect --week 2026-W48 --sources eurlex
```

A week whose Official Journal is not indexed yet reports `no_acts` with a NOTE
rather than a silent zero: Cellar lags the OJ by hours, and 2026-W49 on
2026-11-30 had no act dated inside the window for that reason.

### 3. Doffin — Norway (free Azure key required)

`GET https://api.doffin.no/public/v2/search` with header
`Ocp-Apim-Subscription-Key`. Verified live: HTTP 401 without a key, so the
endpoint is reachable and gated.

**Getting the free key**

1. Open <https://dof-notices-prod-api.developer.azure-api.net/>.
2. Sign up (a free Azure API Management developer account is enough — no paid
   subscription, no card).
3. Subscribe to the *Doffin public* product; the portal shows a primary and a
   secondary subscription key.
4. Export it for the collector:

   ```bash
   export DOFFIN_AZURE_KEY="your-key-here"        # bash / git-bash
   setx DOFFIN_AZURE_KEY "your-key-here"          # Windows, persistent
   ```

**Without a key** the source is skipped cleanly: one explicit warning on stderr,
no rows written, no crash, and TED/ECHA results are unaffected:

```
WARNING: DOFFIN_AZURE_KEY is not set - skipping the Doffin source. …
```

**With a key** the adapter requests `publishedFrom`/`publishedTo` alongside
`page`/`size`. Those parameter names come from the public v2 summary shape rather
than a published contract: the developer portal is a single-page app and the API
serves no OpenAPI document (`/swagger/v1/swagger.json` is 404), so they stay
unverified until a key exists on this host. The adapter now checks the reply as
well as the status code — if the dated page contains no notice inside the week it
assumes the parameters were ignored, logs a warning and re-runs undated with the
local date filter, so a silent no-op cannot page the whole register. A request
rejected with HTTP 400/422 triggers the same fallback. `DOFFIN_BASE_URL`
overrides the base URL if the API moves. Response parsing accepts the common
envelope spellings (`hits`/`notices`/`results`) and field aliases, so a shape
drift degrades to skipped fields rather than a crash.

`tests/fixtures/doffin_response_2026w48.json` is a **shape fixture** built from
the documented public shape (it is labelled as such inside the file). Replace it
with a recorded response once a key exists.

### 4. ECHA — regulatory watch (blocked by origin, queued for review)

`https://echa.europa.eu/…` answers HTTP 403 to `curl` **and** to `urllib` with a
full browser header set (User-Agent, Accept, Accept-Language) — the block is at
the Azure Application Gateway, not bot-detection JavaScript. Verified 2026-11-30;
the recorded block body is in `tests/fixtures/echa_403_body.txt`.

Behaviour:

1. Each canonical watch page (`newsroom`, REACH candidate list, REACH
   restrictions) is fetched with browser headers and up to 3 attempts with
   exponential backoff.
2. If a page loads, it is stored as a `regulation` item (title, meta description,
   and publication date when the page exposes one).
3. If it stays blocked, the URL is written to `manual_review` with the HTTP status
   as `reason` (`http_403`, `network_error`, …). Nothing is dropped, and no
   placeholder title or summary is invented — **a manual reviewer opens the
   canonical URL and decides**.

```bash
sqlite3 data/nmb.sqlite \
  "SELECT source_url, reason, detail, created_at FROM manual_review ORDER BY created_at DESC;"
```

`manual_review` is deduped on `(source, source_url, reason)`, so a nightly run
does not accumulate the same block hundreds of times.

Because ECHA pages usually carry no reliable publication date, their items stay
out of `candidates.json` (which selects by publication date) unless the page
exposes one. They remain queryable in `items`.

---

## Taxonomy — the six editorial buckets

`category_hint` is always one of the six ids fixed by `docs/editorial-policy.md`
(task t_700d7cfd). Downstream scoring, lint and rendering key off these exact
strings; `nmb/taxonomy.py` is the single source of truth.

| id | bucket |
| --- | --- |
| `regulation` | EU/national materials regulation (REACH/SVHC, RoHS, ELV, CBAM, ESPR) |
| `procurement` | Public procurement of materials and services |
| `capacity_investment` | Capacity and investment decisions |
| `funding` | Funding programmes |
| `standards` | Standards revisions |
| `market_structure` | Market-structure shifts |

Assignment order:

1. ECHA and EUR-Lex items are `regulation` by construction
   (`nmb/taxonomy.py::LEGAL_INSTRUMENT_SOURCES`): no keyword rule may move a legal
   instrument out of `REG`, however its title reads.
2. Otherwise the first matching keyword rule wins (narrowest first):
   `standards` (EN ISO / ISO xxxxx / CEN / CENELEC / harmonised standard /
   standard revision), `funding` (call for proposals, grant scheme, Horizon
   Europe, Innovation Fund, Vinnova, Eureka), `capacity_investment`
   (gigafactory, new plant, production line, capacity expansion, greenfield),
   `market_structure` (merger, acquisition, divestment, joint venture,
   plant closure, restructuring).
3. Anything else from a procurement feed is `procurement`.

It is a **hint**: the editorial scorer re-tags each selected item, and a hint is
never treated as a verdict.

---

## Tests

```bash
python -m unittest discover -s tests -t . -v
```

67 tests, no network access — every source call is served from
`tests/fixtures/` through an injected `fetch` stub:

* `tests/test_ted_source.py` — query shape, language fallback, normalization,
  chunked paging, cross-page duplicates, out-of-week items, idempotent re-run.
* `tests/test_doffin_source.py` — clean skip without a key (with the warning
  asserted), key from env, fixture parsing, date formats, 401 handling.
* `tests/test_echa_source.py` — 403 → `manual_review` with canonical URLs,
  idempotent review rows, browser headers actually sent, partial block, meta
  parsing.
* `tests/test_storage_and_http.py` — id determinism, both dedupe guards, retry
  policy (4xx not retried, 5xx retried, exhaustion → `FetchError`).
* `tests/test_cli.py` — end-to-end run, byte-identical second run with zero new
  rows, week scoping, source subset, exit codes.
* `tests/test_taxonomy.py` — six buckets, keyword rules, defaults.

`tests/fixtures/ted_response_2026w48.json` and `…_page2.json` are **recorded live
TED responses** (5 notices each, 2026-W48). Refresh them with:

```bash
python tools/refresh_fixtures.py
```

---

## Weekly operation

**The operating procedure is [`docs/runbook.md`](docs/runbook.md)** — the timed
Monday build, the Tuesday review, the lint-failure repair loop, the sponsor slot, the
send and the ledger. One-time setup is
[`docs/launch-checklist.md`](docs/launch-checklist.md). This section is the short
version.

Cadence target is a Tuesday draft: run the collector Monday evening so the draft
is built from a complete week.

```bash
python -m nmb.collect --week 2026-W48          # collect + write candidates
python -m nmb.collect --week 2026-W48 --quiet  # second run must be a no-op
```

Housekeeping queries:

```sql
-- what a week produced, by source
SELECT source, COUNT(*) FROM items
WHERE published_date BETWEEN '2026-11-23' AND '2026-11-29'
GROUP BY source;

-- what needs a human
SELECT source, source_url, reason FROM manual_review ORDER BY created_at DESC;
```

---

## Editorial pipeline (score → select → draft → render)

`python -m nmb.pipeline` turns `out/candidates.json` into a review-ready issue and
calls the lint gate before declaring success. Full contract, weights and known
limits: [`PIPELINE.md`](PIPELINE.md).

```bash
python -m nmb.pipeline --candidates out/candidates.json --dry-run   # score, select, draft; write nothing
python -m nmb.pipeline --candidates out/candidates.json --out out   # issue.md / issue.html / issue.json
python -m nmb.pipeline --drafts drafts.json --out out               # agent-written commentary, same validation
python -m nmb.pipeline --drafts drafts.json --out out --exclude nmb-c2a1  # drop one item, refill the slot
```

Two operations live outside the pipeline, because they must not be able to touch the
editorial model:

```bash
python tools/apply_sponsor.py --issue out/issue.json   # merge the slot file, re-render, re-run the gate
python tools/render_text.py                            # plain-text part of the email
```

* `out/scoring.json` is the audit trail: every candidate's score and reason, the
  selection with its cut line, and every rejection with a reason.
* An item that fails the primary-source test is never promoted, whatever it
  scores; a duplicate of an already-selected notice is collapsed.
* An item with **no materials signal** is never promoted either. The scope gate
  (`nmb.relevance.has_materials_signal`) rejects a record whose CPV category and text
  do not make it a materials purchase — a school door-lock tender under a generic
  construction CPV, marine fuel under a petroleum CPV, dental instruments under a
  medical CPV. It is deliberately stricter than the scorer's vocabulary match, which
  reads `pet` out of "Petroleum". Rationale, per-week numbers and how to change the
  vocabulary: `docs/runbook.md` Appendix E.
* `--dry-run` writes nothing. If the lint is missing or crashes, the run exits `2`
  and marks the issue **not releasable** rather than treating silence as a pass.

---

## Pre-send lint (the build gate)

`python -m nmb.lint` enforces the editorial policy's conflict-of-interest and
sourcing rules against the three rendered artefacts. It is a hard gate: a
`fail`-severity violation means the issue does not go out.

```bash
python -m nmb.lint out/issue.json out/issue.md out/issue.html
# R-01 fail issue.md:item:2026-12-02-02@1843 named individual 'Dr Ingrid Almgren' ...
# SUMMARY fail=1 warn=0 artefacts=3 rules=22 exit=1
```

* exit `0` - no `fail` violation (`warn` hits still print)
* exit `1` - at least one `fail` violation
* exit `2` - usage/I/O/policy error; **not** a content verdict, and never `0`

Specification: [`docs/lint-rules.md`](docs/lint-rules.md) (22 rules, 18 `fail`,
4 `warn`, with the normative registry and 89 prose vectors).
Implementation notes, the single place to add a rule, and the four documented
interpretations of the spec: [`docs/lint-implementation.md`](docs/lint-implementation.md).

The clean issue is checked in twice - as the demo `out/issue.*` and as the
conformance fixture `tests/fixtures/lint/F-00/` - and exits `0` with
`SUMMARY fail=0 warn=0 artefacts=3 rules=22 exit=0`. Every `fail` rule has one
fixture seeded with exactly that violation; regenerate them with
`python tools/make_lint_fixtures.py`, verify with `--check`.

---

## Limitations (known, deliberate)

* **Doffin parameter names are unverified** — no key existed at build time. The
  adapter degrades gracefully (and now detects a dated query the API ignores), and
  the fixture is labelled as a shape fixture.
* **ECHA currently yields manual-review rows, not items.** By design: scraping
  around an Application Gateway block would be fragile and against the spirit of
  the sourcing rule. A human opening three URLs is the honest path.
* **TED iteration coverage is not the API's own total.** `totalNoticeCount`
  counts notice versions; an ITERATION sweep of 2026-W48 yields 331 unique
  publication numbers (stable across repeats) against a reported 367. The gap is
  visible in the run summary rather than hidden.
* **No full-text search.** The collector filters by CPV division and country (and,
  for EUR-Lex, by materials terms in the act title); it does not search notice
  bodies for material keywords.
* **Regulation arrives through EUR-Lex, one day behind the printed OJ.** The
  Cellar index lags publication: on 2026-11-30 the newest indexed act was dated
  2026-11-27, so the 2026-W49 run reported `no_acts` for EUR-Lex rather than an
  error. Re-run `--sources eurlex` after the OJ is indexed before signing a week
  off. Only a handful of acts per week carry a materials signal (2 of 26 titled
  acts in 2026-W48), so `REG` coverage is real but thin; `FUND` and `CAPEX` still
  have no source and Doffin still needs its free key. The state of each source is
  tabulated in `docs/runbook.md` Appendix F.
* **The materials scope gate costs recall to buy precision.** Strongly materials-y
  notices filed under a generic or non-industry CPV are dropped, and Nordic compound
  forms are matched only when the material word ends the compound
  (`bromssand` yes, `krossprodukter` only because the category covers it). The
  trade is deliberate: a reader forgives a missing item, not a school locksmith
  tender.
