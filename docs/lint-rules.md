# Lint rules - Nordic Materials Brief

**Version:** 1.0  
**Status:** normative and machine-checkable. Companion to `docs/editorial-policy.md`.  
**Runtime:** Python 3.10, standard library only, offline, deterministic.  
**Scope:** the three rendered artefacts of one issue: `issue.json`, `issue.md`, `issue.html`.

---

## 1. Purpose and how to use this document

This is the complete specification of the pre-send compliance lint. An implementer
holding this document and the three artefacts must be able to build and test the
lint without asking a question. Each rule states:

- a stable **id** (`R-nn`, never renumbered once shipped);
- the **clause** it enforces in the editorial policy;
- its **severity**: `fail` blocks the build, `warn` is printed only;
- its **unit** of judgement (sentence, item, document, issue);
- the concrete **detection method** - regex patterns, closed lexicons, required
  blocks, structural checks - with the exact semantics spelled out;
- the **exact failure message** template;
- **test vectors** that must fire and must not fire, in section 6.

Two properties matter more than elegance:

1. **Fail closed.** The lint is a floor, not a ceiling. Where a detector is
   uncertain it reports, because a false positive costs an editor 20 seconds and
   a false negative costs the publication its credibility.
2. **Rule independence.** Every `fail` rule must be triggerable *alone*: no
   seeded violation may fire a second rule. This is why the lexicons are
   disjoint and why presence checks are gated (section 3.6). The acceptance
   fixtures in section 9 depend on it.

## 2. Invocation and exit codes

```
python -m nmb.lint [--policy PATH] [--config PATH] ISSUE_JSON ISSUE_MD ISSUE_HTML
```

- Exactly three positional artefact paths. Artefacts are identified by suffix
  (`.json`, `.md`, `.html`); the implementation MUST reject a set that does not
  contain one of each.
- `--policy PATH`: file holding the canonical disclosure (default
  `docs/editorial-policy.md`, read from the repository root).
- `--config PATH`: optional JSON config (default `lint.config.json`, built-in
  defaults in section 12 when absent).
- `--json`: also emit the violations as a JSON array on stdout. The stderr format
  is unchanged, and stderr remains the authoritative human output.

Exit codes:

| code | meaning |
|------|---------|
| `0` | no `fail`-severity violation (any `warn` hits allowed) |
| `1` | at least one `fail`-severity violation |
| `2` | usage or I/O error: missing file, unreadable or malformed policy, invalid config, bad artefact set. **Not a content verdict** - never treat 2 as `0`. |

Programmatic surface (the render pipeline calls the lint in-process and must
abort the build on any `fail`):

```python
from nmb.lint import check        # -> list[Violation]
violations = check(issue_json, issue_md, issue_html, policy_path=..., config=...)
blocking = [v for v in violations if v.severity == 'fail']
```
`Violation` is a `NamedTuple(rule_id: str, severity: str, location: str, message: str)`.

## 3. Preprocessing and segmentation (normative)

Everything below is deterministic: the same three files must produce the same
violation list, in the same order, on any machine.

### 3.1 Artefact roles

| Artefact | Role | Used for |
|----------|------|----------|
| `issue.json` | structured issue, normative schema in section 4 | all structural rules; item commentary is a text surface for prose rules |
| `issue.md` | the editor's copy, Markdown | prose rules, citation lines, disclosure block |
| `issue.html` | what subscribers receive | prose rules, citation lines, disclosure block |

Prose rules therefore run on **three** text surfaces for the same item. The same
sentence can be clean in `issue.json` and dirty in `issue.html`; both are checked,
because that is how a violation reaches a subscriber.

### 3.2 Decoding and newlines (both artefacts)

N1. Decode as UTF-8. A decode error is exit code `2`.
N2. Replace `\r\n` and lone `\r` with `\n`.

### 3.3 HTML normalisation (`issue.html` only, in this order)

H1. Remove `<script ...>...</script>` and `<style ...>...</style>` blocks
    (case-insensitive, dot-all). They carry no editorial text.
H2. Remove HTML comments `<!-- ... -->`.
H3. Replace `<br>`, `<br/>`, `<br />` (case-insensitive) with `\n`.
H4. Replace each of `</p> </div> </td> </tr> </table> </h1> </h2> </h3> </h4>`,
    `</li> </ul> </ol> </blockquote> </section> </header> </footer>` with `\n`.
H5. Remove every remaining tag matching `<[^>]*>`.
H6. Decode entities, in this order: `&nbsp;` -> space, `&apos;` and `&#39;` -> `'`,
    `&quot;` -> `"`, `&lt;` -> `<`, `&gt;` -> `>`, `&amp;` -> `&`; then numeric
    `&#(\d+);` and `&#x([0-9a-fA-F]+);`.
H7. Within each line, collapse runs of spaces/tabs to one space and strip
    trailing whitespace. Do not collapse blank lines.

`&nbsp;` decoding to a space is mandatory: a non-breaking space inside the
disclosure block is an alteration (R-13), and it must be *detectable as text*,
not silently equal to a space.

### 3.4 Markdown normalisation (`issue.md`)

M1. For prose rules only, remove inline emphasis markers (`*`, `_`, backtick)
    that are adjacent to word characters. Keep the words.
M2. Do **not** modify the text used by R-12 and R-13 (disclosure). Those rules
    compare the raw normalised text.

### 3.5 Segmentation

Segments are the named regions a violation can be attributed to. The `location`
field in the output is built from them (section 8).

**`issue.json`**: one segment per item, `item:<items[i].id>`, containing that
item's `title` and `commentary` joined by `\n\n`; plus segment `meta` for the
`issue` object (only `subject` and `disclosure` are text-checked).

**`issue.md`**:

1. An item block starts at a line matching `^## (\d{2})\.\s+(.*)$`. The item id
   is `<issue_date>-<nn>` from the captured two-digit number.
2. Text before the first item block is segment `lead`.
3. Text after the last line that consists solely of `---` is segment `footer`.
   If there is no such line, there is no footer segment (R-12 will fire).
4. Each item block runs from its heading line to the start of the next item
   block, or to the `---` line for the last item. Its segment id is `item:<id>`.
5. `doc` means the whole normalised text.

**`issue.html`**:

1. An item block starts at the element carrying `data-item-id="<id>"` and runs
   to the next such marker, the disclosure element, or end of file.
2. The element carrying `data-disclosure="true"` is the disclosure container;
   its text content (tags stripped, entities decoded, whitespace trimmed) is
   `html_disclosure_text`, and the text from that element to end of file is
   segment `footer`.
3. If no element carries `data-disclosure`, the footer segment is the text
   after the last item marker, and R-12 fires.

Segment ids are matched against `issue.json` item ids for R-16; a Markdown item
whose computed id is absent from `issue.json` is a parity violation, not an
unknown segment.

**The `meta` segment.** `issue.subject` is text and is checked: every prose rule
whose surfaces include `json` also runs on it, because a person's name or a
superlative in a subject line reaches every subscriber's inbox. The disclosure
field of the `issue` object belongs to R-12/R-13 only.

### 3.6 Units and the gate rule

| unit | the detector is applied to |
|------|---------------------------|
| `sentence` | each sentence of the paragraph; sentences split with `(?<=[.!?])\s+(?=[A-Z0-9"'(\[])`, paragraphs split on blank lines |
| `paragraph` | each paragraph |
| `item` | the whole item segment |
| `document` | the whole normalised artefact |
| `issue` | the issue as a whole, across all three artefacts |

**Gating (required for rule independence).** A presence rule that would
otherwise double-report another rule's finding is gated:

- R-07 evaluates only when a `Source: <token>` line is present. With no
  citation line at all, R-06 is the single finding.
- R-08 evaluates only where a `(retrieved ...)` group exists. With no group at
  all, R-07 is the single finding.
- R-06 accepts any `Source: <token>` line, including a malformed scheme, so
  that R-09 owns URL validity alone.

### 3.7 Scope exclusions (the footer) and canonical disclosure extraction

The footer cannot be judged by the lexicons, because the standing disclosure
necessarily names the employer. Therefore:

**Excluded from** R-02, R-03, R-04, R-05, R-11, R-17 and R-19: the Markdown
`footer` segment, `html_disclosure_text`, and `issue.disclosure`.
**Included in** R-01 (no person may hide in the footer), R-12, R-13 and R-16.

This exclusion is a convenience, not a licence: the canonical paragraph is
written so that it contains no lexicon term at all, and a test asserts that
(section 9). If the disclosure is ever amended into promotional language, the
amendment is the defect - not the exclusion.

**Canonical extraction (the same steps in code, in tests, and in review):**

1. Read `--policy` as UTF-8. On failure: exit `2`.
2. Find exactly one line equal to `<!-- BEGIN DISCLOSURE -->` and exactly one
   line equal to `<!-- END DISCLOSURE -->`, in that order. Otherwise exit `2`
   with `policy: disclosure markers missing or duplicated`.
3. Take the text strictly between them, strip leading and trailing whitespace.
4. Assert it contains no newline, is ASCII, and matches the character and word
   counts in the config (466 and 76). A mismatch is exit `2`: the policy is
   malformed, and every downstream disclosure comparison would be meaningless.

**No second copy of the text exists anywhere.** The lint never embeds the
paragraph, and neither does the renderer: both read it from the policy file. A
literal copy in code is a defect, because it makes the policy amendable in one
place and enforceable in another.

## 4. Issue data contract (`issue.json`)

Normative JSON Schema (draft 2020-12 subset). The implementation validates this
by hand - no third-party library is permitted - but the schema is normative for
type, required fields and patterns. `additionalProperties` is unconstrained:
extra keys are ignored, never an error.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://nordicmaterialsbrief.example/schema/issue-1.0.json",
  "title": "Nordic Materials Brief issue",
  "type": "object",
  "required": [
    "schema_version",
    "issue",
    "items"
  ],
  "properties": {
    "schema_version": {
      "const": "1.0"
    },
    "issue": {
      "type": "object",
      "required": [
        "id",
        "issue_date",
        "published_at",
        "language",
        "subject",
        "disclosure",
        "sponsor"
      ],
      "properties": {
        "id": {
          "type": "string",
          "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
        },
        "issue_date": {
          "type": "string",
          "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
        },
        "published_at": {
          "type": "string",
          "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}$"
        },
        "language": {
          "const": "en"
        },
        "subject": {
          "type": "string",
          "minLength": 8
        },
        "disclosure": {
          "type": "string",
          "minLength": 400
        },
        "sponsor": {
          "type": [
            "string",
            "null"
          ],
          "minLength": 1
        },
        "edition": {
          "type": "integer",
          "minimum": 1
        }
      }
    },
    "items": {
      "type": "array",
      "minItems": 1,
      "maxItems": 20,
      "items": {
        "type": "object",
        "required": [
          "id",
          "title",
          "bucket",
          "commentary",
          "source",
          "score",
          "score_reason"
        ],
        "properties": {
          "id": {
            "type": "string",
            "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2}$"
          },
          "title": {
            "type": "string",
            "minLength": 8
          },
          "bucket": {
            "enum": [
              "REG",
              "PROC",
              "CAPEX",
              "FUND",
              "STD",
              "STRUCT"
            ]
          },
          "commentary": {
            "type": "string",
            "minLength": 200
          },
          "source": {
            "type": "object",
            "required": [
              "url",
              "publisher",
              "retrieved_date",
              "excerpt"
            ],
            "properties": {
              "url": {
                "type": "string",
                "minLength": 12
              },
              "publisher": {
                "type": "string",
                "minLength": 2
              },
              "published_date": {
                "type": [
                  "string",
                  "null"
                ],
                "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
              },
              "retrieved_date": {
                "type": "string",
                "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
              },
              "excerpt": {
                "type": "string",
                "minLength": 20,
                "maxLength": 1200
              }
            }
          },
          "score": {
            "type": "number",
            "minimum": 0,
            "maximum": 1
          },
          "score_reason": {
            "type": "string",
            "minLength": 8
          }
        }
      }
    }
  }
}
```

Validation notes that are easy to get wrong:

- `pattern` is checked on the whole string (implicit anchors).
- `issue.id` equals `issue.issue_date`; they are not independent.
- Item ids are `<issue_date>-<nn>` with a two-digit sequence starting at `01`
  (R-21 enforces shape, uniqueness and the starting sequence).
- `commentary` excludes the title and the citation line; the citation line is a
  *rendering* of `source.url` and `source.retrieved_date`, not a JSON field.
- `source.excerpt` is a verbatim quote from the cited page (20-1200 characters).
  It exists so R-19 can check numbers offline. It is not published.
- `issue.disclosure` must equal the canonical paragraph extracted from the
  policy (R-13).

## 5. Rule catalogue

22 rules: 18 `fail`, 4 `warn`.

| id | title | clause | severity | unit | surfaces |
|----|-------|--------|----------|------|----------|
| R-01 | NAMED_INDIVIDUAL | P-1 | **fail** | sentence | json, md, html |
| R-02 | COMPARISON_RANKING | P-2 | **fail** | sentence | json, md, html |
| R-03 | ENDORSEMENT | P-3 | **fail** | sentence | json, md, html |
| R-04 | COMPANY_EVALUATIVE | P-4 | **fail** | sentence | json, md, html |
| R-05 | SUPERLATIVE | P-5 | **fail** | sentence | json, md, html |
| R-06 | MISSING_SOURCE_URL | P-6 | **fail** | item | json, md, html |
| R-07 | MISSING_RETRIEVAL_DATE | P-7 | **fail** | item | json, md, html |
| R-08 | INVALID_RETRIEVAL_DATE | P-7 | **fail** | item | json, md, html |
| R-09 | INVALID_SOURCE_URL | P-6 | **fail** | item | json, md, html |
| R-10 | AGGREGATOR_ONLY | P-9 | **fail** | item | json |
| R-11 | RUMOUR_LEXICON | P-9 | **fail** | sentence | json, md, html |
| R-12 | DISCLOSURE_MISSING | P-8 | **fail** | document | json, md, html |
| R-13 | DISCLOSURE_ALTERED | P-8 | **fail** | document | json, md, html |
| R-14 | SPONSOR_MISLABEL | P-13 | **fail** | issue | json, md, html |
| R-15 | BUCKET_ENUM | P-14 | **fail** | issue | json |
| R-16 | ARTEFACT_PARITY | P-8, P-14 | **fail** | issue | json, md, html |
| R-17 | HYPE_LEXICON | P-11 | **warn** | sentence | json, md, html |
| R-18 | COMMENTARY_LENGTH | P-12 | **warn** | item | json |
| R-19 | NUMERIC_TRACEABILITY | P-10 | **warn** | item | json |
| R-20 | RETRIEVAL_DATE_STALE | P-7 | **warn** | item | json |
| R-21 | DUPLICATE_ITEM_ID | P-14 | **fail** | issue | json |
| R-22 | SCHEMA_MISSING_FIELD | P-14 | **fail** | issue | json |

### R-01 NAMED_INDIVIDUAL

**Clause:** P-1  |  **Severity:** `fail`  |  **Unit:** `sentence`  |  **Surfaces:** json, md, html

**What it catches.** Fires when the text names a person. Protects against personal reputational exposure and is the strictest rule in the set: there is no permitted way to name a person in this publication.

**Detection.**

Detector `person_name`. Strip every `https?://\S+` URL from the text first,
then run three sub-detectors over the remaining text; any hit is a violation.

- **D1_title_prefix** - `\b(?:Mr|Mrs|Ms|Miss|Dr|Drs|Prof|Professor|President|Vice President|Commissioner|Minister|Director-General|Secretary-General|Secretary General|Chairman|Chairwoman|Chairperson|Chair|CEO|CFO|CTO|COO|Spokesperson|Spokesman|Spokeswoman|Ambassador|Judge|Sir|Dame)\.?\s+[A-Z][a-z]{1,15}(?:[-'’][A-Z][a-z]{1,15})?(?:\s+[A-Z][a-z]{1,15}(?:[-'’][A-Z][a-z]{1,15})?)?`
  - rationale: Title followed by one or two capitalised name tokens. A title followed by a lower-case word ('the President of the Commission') does not fire, because no person is named.
- **D2_initials** - `(?<![A-Za-z])(?:[A-Z]\.\s?){1,3}[A-Z][a-z]{1,20}(?![a-z])`
  - suppress if the match starts with one of: `U.S.`, `U.K.`, `E.U.`, `U.N.`
  - suppress if there is exactly one initial and it is one of: I, V, X, L, C, D, M (roman-numeral use)
  - suppress if the match is immediately preceded by a capitalised word
    (`[A-Z][a-z]+\s+$`), which marks an annex or section reference
  - rationale: Initials followed by a capitalised word ('J. Smith', 'A. B. Nilsson'). Suppressed when the initials are a country or organisation acronym prefix ('U.S. Steel'); when the only initial is a roman-numeral letter used alone ('Annex I. Importers must ...'); and when the match is preceded by a capitalised word, which marks a section or annex reference ('Annex I.', 'Plan B.') rather than a name.
- **D3_bare_pair** - `(?<![A-Za-z])([A-Z][a-z]{1,15})\s+((?:van|von|de|der|da|di|bin|al)\s+)?([A-Z][a-z]{1,15})(?![a-z])`
  - require the containing sentence to hold at least one person cue from
    the `person_cues` list in the registry (`said`, `appointed`, `analyst`,
    `minister`, `according to`, ...); a bare pair of capitalised words in
    a sentence with no human context is not a person
  - suppress if the first token is in `suppress_first` (131 entries: institutions, countries,
    materials, industries, sentence-initial determiners)
  - suppress if the second token is in `suppress_second` (168 entries: institution head nouns,
    place names, materials, document types)
  - suppress if the token following the match is capitalised (a multi-word
    organisation or document title such as `Carbon Border Adjustment`)
  - suppress if any of the next 3 tokens is a company or institution head noun (`head_nouns` list: `AB`, `Oy`, `Commission`, `Daily`, ...)
  - rationale: Two adjacent capitalised tokens with no intervening particle, when the sentence carries a human cue word (said, appointed, analyst, ...). Suppressed when either token is an institutional, geographic, material or industry word; when the next token is also capitalised (multi-word organisation or title, e.g. 'Carbon Border Adjustment Mechanism'); and when a company or institution head noun (AB, Commission, Daily, ...) follows within three tokens.

The stoplists and the person-cue list are normative and are reproduced verbatim in
the registry (`stoplists.suppress_first`, `stoplists.suppress_second`,
`stoplists.head_nouns`, `stoplists.person_cues`). Implement them as data, not
as inline regex, so they can be reviewed and extended.

**Message template.**

```
R-01 named individual '{match}' in {location_context} - no person may be named anywhere in the issue
```

**Examples that must fire.**

- `Commissioner Kadri Simson announced the delegated act.`
- `Dr Ingrid Almgren said the deadline stands.`

**Examples that must not fire.**

- `The President of the Commission signed the act on 2026-11-19.`
- `The Minister for Climate and Environment issued the order.`
- `ECHA added two substances to the candidate list.`

The complete normative vector set is in the registry (section 6).

### R-02 COMPARISON_RANKING

**Clause:** P-2  |  **Severity:** `fail`  |  **Unit:** `sentence`  |  **Surfaces:** json, md, html

**What it catches.** Fires on any comparison between companies, products, materials, processes, bids or countries, and on any ranking or ordering. The publication reports rules and dates, never a league table.

**Detection.**

Detector `regex_forbidden`. Case-insensitive search; **any** match is a
violation. Patterns:

- `\b(?:more expensive than|more efficient than|the better material|the better supplier|more reliable than|more durable than|the better option|the better choice|the better system|which is better|underperformed|preferred over|compared with|outperforming|underperforms|cheaper than|outperformed|underperform|head-to-head|compared to|better than|outperforms|superior to|worse than|outperform|versus|vs\.)\b`
- `\b(?:second only to|market leader|market-leader|award-winning|award winning|top supplier|first choice|number one|top ranked|top choice|top player|top tier|top-tier|top pick|ranking|ranked|winner|ranks|no\. 1|rank|no 1|#1)\b`

Closed lexicon (49 entries), reproduced in the registry as
`terms`. Terms are matched against the whole normalised text of the unit, so a
term spanning a line break does not match - the renderer must not hard-wrap
mid-phrase, and the lexicons are written as single-line patterns.

**Message template.**

```
R-02 comparison or ranking phrasing '{match}' in {location_context} - report the fact and the number, never a comparison
```

**Examples that must fire.**

- `Prices are now cheaper than imported equivalents.`
- `The new line outperforms the older process on yield.`

**Examples that must not fire.**

- `The restriction applies to articles containing more than 0.1 % of the substance.`
- `The Commission cleared the acquisition without conditions.`
- `Capacity rose to 120,000 t/yr from 95,000 t/yr, per the statement.`

The complete normative vector set is in the registry (section 6).

### R-03 ENDORSEMENT

**Clause:** P-3  |  **Severity:** `fail`  |  **Unit:** `sentence`  |  **Surfaces:** json, md, html

**What it catches.** Fires on recommending, endorsing, or telling the reader which option to pick. A sourcing recommendation is a commercial act and is out of scope for this publication.

**Detection.**

Detector `regex_forbidden`. Case-insensitive search; **any** match is a
violation. Patterns:

- `\b(?:proven track record|our recommendation|worth investing in|worth considering|proven technology|highly recommend|should switch to|tried and tested|ought to choose|proven solution|worth pursuing|go-to supplier|go-to material|go-to solution|should specify|go-to partner|should choose|should select|we recommend|worth buying|i recommend|should buy|must-have|must have|endorses|endorsed|endorse)\b`

Closed lexicon (27 entries), reproduced in the registry as
`terms`. Terms are matched against the whole normalised text of the unit, so a
term spanning a line break does not match - the renderer must not hard-wrap
mid-phrase, and the lexicons are written as single-line patterns.

**Message template.**

```
R-03 endorsement phrasing '{match}' in {location_context} - the briefing does not recommend or endorse
```

**Examples that must fire.**

- `We recommend the low-carbon grade for structural use.`
- `This supplier is the go-to partner for the sector.`

**Examples that must not fire.**

- `ECHA recommended adding the substance to the candidate list on 2026-11-25.`
- `The Commission recommended that Member States transpose the directive by 2027.`
- `The committee's opinion supports the proposed restriction.`

The complete normative vector set is in the registry (section 6).

### R-04 COMPANY_EVALUATIVE

**Clause:** P-4  |  **Severity:** `fail`  |  **Unit:** `sentence`  |  **Surfaces:** json, md, html

**What it catches.** Fires when a company name appears in a sentence that also carries an evaluative frame (judgement, characterisation, prediction of standing). A company may be named only where a specific public fact is reported.

**Detection.**

Detector `company_evaluative`. Two conditions must hold **in the same
sentence**:

1. a company token matches `\b[A-Z][A-Za-z&.\-]*(?:\s+[A-Z][A-Za-z&.\-]*){0,4}\s(?:AB|AS|ASA|Oy|OyJ|GmbH|Inc|Ltd|PLC|plc|AG|BV|NV|A/S|ApS|SA|SAS)\b` - a capitalised run
   ending in a legal-form suffix - or equals a name in the optional
   `companies` gazetteer in the config;
2. an evaluative term matches `\b(?:solid track record|aggressive pricing|ahead of the pack|cost-competitive|behind the curve|in pole position|well-positioned|well positioned|strong position|trusted partner|under pressure|weak offering|struggling|reputable|respected|dominant|credible|lagging)\b`.

The evaluative lexicon is deliberately disjoint from the R-02, R-03 and R-05
lexicons, so a sentence that fires one does not fire the others.

**Message template.**

```
R-04 company '{match}' appears in an evaluative sentence in {location_context} - name a company only to report a specific public fact
```

**Examples that must fire.**

- `Acme AB is struggling with its Gavle line, per the notice.`
- `Nordic Metals AB is well-positioned for the new threshold.`

**Examples that must not fire.**

- `Acme AB reported a 40 % capacity increase at its Gavle plant, per its 2026-02-03 statement.`
- `Acme AB reported a 40 % capacity increase at its Gävle plant, per its 2026-02-03 statement.`
- `The Commission cleared the acquisition of Company Y by Company Z without conditions.`

The complete normative vector set is in the registry (section 6).

### R-05 SUPERLATIVE

**Clause:** P-5  |  **Severity:** `fail`  |  **Unit:** `sentence`  |  **Surfaces:** json, md, html

**What it catches.** Fires on any superlative applied to a company, product, material, process or the publication itself, even when the source uses it. The replacement is always a number from the source.

**Detection.**

Detector `regex_forbidden`. Case-insensitive search; **any** match is a
violation. Patterns:

- `\b(?:highest performance|state-of-the-art|state of the art|industry-leading|industry leading|next-generation|next generation|highest quality|market-leading|market leading|most efficient|most advanced|most reliable|gold standard|only supplier|cutting-edge|cutting edge|unparalleled|most capable|world-class|world class|unsurpassed|outstanding|unrivalled|unrivaled|unmatched|excellent|strongest|ultimate|greatest|premier|premium|fastest|largest|biggest|best)\b`
- `\bmost\s+(?:advanced|efficient|reliable|capable|important|significant)\b`

Closed lexicon (36 entries), reproduced in the registry as
`terms`. Terms are matched against the whole normalised text of the unit, so a
term spanning a line break does not match - the renderer must not hard-wrap
mid-phrase, and the lexicons are written as single-line patterns.

**Message template.**

```
R-05 superlative '{match}' in {location_context} - replace it with the quantified fact from the source
```

**Examples that must fire.**

- `The plant is the largest in the Nordic region.`
- `Acme AB offers a world-class testing service.`

**Examples that must not fire.**

- `The plant has a capacity of 120,000 t/yr, per the statement of 2026-11-12.`
- `The restriction applies from 2027-01-01.`
- `The company reported 3,400 employees and 2 production sites.`

The complete normative vector set is in the registry (section 6).

### R-06 MISSING_SOURCE_URL

**Clause:** P-6  |  **Severity:** `fail`  |  **Unit:** `item`  |  **Surfaces:** json, md, html

**What it catches.** Every item must carry a primary source URL as visible text. Fires when the citation line is absent from an item, or when items[].source.url is empty in issue.json.

**Detection.**

Detector `required_match`. Search the unit for `(?m)^Source:\s+\S+`; the rule
fires when the pattern is **absent**.
For `issue.json`, the same rule fires when the field `items[].source.url` is missing, `null` or an empty string.

**Message template.**

```
R-06 item {item_id}: no primary source URL - every item must cite 'Source: <url> (retrieved YYYY-MM-DD)'
```

**Examples that must fire.**

- `Acme AB reported a capacity increase at its Gavle plant.`
- `See the notice at example.org/notice/123 for details.`

**Examples that must not fire.**

- `Acme AB reported a capacity increase at its Gavle plant. /  / Source: https://example.org/notice/123 (retrieved 2026-11-30)`
- `Source: https://ted.europa.eu/notice/123-2026 (retrieved 2026-11-30)`
- `Source: ftp://example.org/notice/123 (retrieved 2026-11-30)`

The complete normative vector set is in the registry (section 6).

### R-07 MISSING_RETRIEVAL_DATE

**Clause:** P-7  |  **Severity:** `fail`  |  **Unit:** `item`  |  **Surfaces:** json, md, html

**What it catches.** Every item must carry the UTC date on which the source URL was fetched. Fires when no '(retrieved ...)' group is present at all, or when items[].source.retrieved_date is null or empty. A group that is present but malformed is R-08, not this rule.

**Detection.**

Detector `required_match`. Search the unit for `\(retrieved\b`; the rule
fires when the pattern is **absent**.
Gate: evaluate only when `(?m)^Source:\s+\S+` is present in the unit
(section 3.6).
For `issue.json`, the same rule fires when the field `items[].source.retrieved_date` is missing, `null` or an empty string.

**Message template.**

```
R-07 item {item_id}: retrieval date missing - the citation must read '(retrieved YYYY-MM-DD)'
```

**Examples that must fire.**

- `Source: https://example.org/notice/123`
- `Source: https://ted.europa.eu/notice/123-2026 `

**Examples that must not fire.**

- `Source: https://example.org/notice/123 (retrieved 2026-11-30)`
- `Source: https://ted.europa.eu/notice/123-2026 (retrieved 2026-11-24)`
- `Source: https://example.org/notice/123 (retrieved last week)`

The complete normative vector set is in the registry (section 6).

### R-08 INVALID_RETRIEVAL_DATE

**Clause:** P-7  |  **Severity:** `fail`  |  **Unit:** `item`  |  **Surfaces:** json, md, html

**What it catches.** Fires when a retrieval date is present but is not a real ISO 8601 calendar date (wrong shape, or a date that does not exist such as 2026-02-30).

**Detection.**

Detector `retrieval_date_valid`. For every match of
`\(retrieved\s+([^)]*)\)`, take capture group 1, trim it, and require it to
match `^\d{4}-\d{2}-\d{2}$` **and** to be a real calendar date
(`datetime.date(year, month, day)` must succeed). For `issue.json`, apply the
same test to the raw string in `items[].source.retrieved_date`.

**Message template.**

```
R-08 item {item_id}: retrieval date '{value}' is not a valid YYYY-MM-DD calendar date
```

**Examples that must fire.**

- `(retrieved 30 November 2026)`
- `(retrieved 2026-02-30)`

**Examples that must not fire.**

- `(retrieved 2026-11-30)`
- `(retrieved 2024-02-29)`

The complete normative vector set is in the registry (section 6).

### R-09 INVALID_SOURCE_URL

**Clause:** P-6  |  **Severity:** `fail`  |  **Unit:** `item`  |  **Surfaces:** json, md, html

**What it catches.** Fires when the cited URL is not a well-formed public http(s) URL: wrong scheme, no public host, a loopback or private host, embedded credentials, or a shortening/redirect wrapper.

**Detection.**

Detector `url_valid`. Extract the URL token with `(?m)^Source:\s+(\S+)`
(capture group 1; for `issue.json`, `items[].source.url`). The URL is valid
only if all of the following hold:

1. it matches `^https?://[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,}(?::\d{1,5})?(?:/[^\s]*)?$` - the scheme is http or https, the
   host has at least one dot and a 2+ letter TLD;
2. the host is not one of localhost, 127.0.0.1, 0.0.0.0, ::1, [::1];
3. the host is not, or does not end with, one of bit.ly, tinyurl.com, t.co, ow.ly, buff.ly, goo.gl (shorteners hide the primary source);
4. there is no `@` in the URL (no embedded credentials).

A trailing `.`, `,`, `;`, `)` or closing quote is stripped from the token
before validation, because the citation line ends with `)`.

**Message template.**

```
R-09 item {item_id}: source URL '{value}' is not a public http(s) URL - cite the full primary URL with no redirect wrapper
```

**Examples that must fire.**

- `Source: ftp://example.org/notice/123 (retrieved 2026-11-30)`
- `Source: https://localhost:8080/notice/123 (retrieved 2026-11-30)`

**Examples that must not fire.**

- `Source: https://example.org/notice/123 (retrieved 2026-11-30)`
- `Source: https://ted.europa.eu/en/notice/-/detail/123456-2026 (retrieved 2026-11-30)`
- `Source: https://echa.europa.eu/candidate-list-table (retrieved 2026-11-30)`

The complete normative vector set is in the registry (section 6).

### R-10 AGGREGATOR_ONLY

**Clause:** P-9  |  **Severity:** `fail`  |  **Unit:** `item`  |  **Surfaces:** json

**What it catches.** Fires when every URL cited for an item is on the aggregator list (social networks, user-generated and wiki pages, press-release wires, news aggregators). A wire or social link is permitted alongside a primary source, never as the only source. The contract carries one source URL per item, so in practice this is that single URL; the rule is written for the general case.

**Detection.**

Detector `aggregator_only`. Collect every URL of the item. The rule fires
only when **all** of them resolve to a host on the aggregator list
(`28 entries`, registry key `aggregator_hosts`),
matching by registrable-domain suffix (`linkedin.com` matches
`www.linkedin.com` and `no.linkedin.com`). One primary URL alongside a wire
link passes: that is the permitted 'wire copy plus primary source' case.

**Message template.**

```
R-10 item {item_id}: only aggregator or wire source '{value}' - cite the primary publisher instead
```

**Examples that must fire.**

- `https://www.linkedin.com/posts/acme_capacity-123`
- `https://en.wikipedia.org/wiki/Carbon_Border_Adjustment_Mechanism`

**Examples that must not fire.**

- `https://www.regeringen.se/artiklar/2026/11/forordning`
- `https://ted.europa.eu/en/notice/-/detail/123456-2026`
- `https://www.acme.se/press/capacity-increase`

The complete normative vector set is in the registry (section 6).

### R-11 RUMOUR_LEXICON

**Clause:** P-9  |  **Severity:** `fail`  |  **Unit:** `sentence`  |  **Surfaces:** json, md, html

**What it catches.** Fires on hedged, unattributed or speculative reporting. If a fact is not stated by the cited source, it is not published - including the fact that someone else reported it.

**Detection.**

Detector `regex_forbidden`. Case-insensitive search; **any** match is a
violation. Patterns:

- `\b(?:expected to be announced|people familiar with|industry insiders|sources close to|industry insider|it is understood|understood to be|are believed to|is believed to|we understand|sources said|unconfirmed|sources say|reportedly|allegedly|rumoured|rumours|rumored|we hear|rumour)\b`

Closed lexicon (20 entries), reproduced in the registry as
`terms`. Terms are matched against the whole normalised text of the unit, so a
term spanning a line break does not match - the renderer must not hard-wrap
mid-phrase, and the lexicons are written as single-line patterns.

**Message template.**

```
R-11 rumour or speculative phrasing '{match}' in {location_context} - publish only what the cited source states
```

**Examples that must fire.**

- `The plant will reportedly close in 2027.`
- `Sources say the merger is imminent.`

**Examples that must not fire.**

- `The company announced the closure on 2026-11-02.`
- `The consultation closes on 2026-12-18, per the notice.`
- `The Commission stated that the act enters into force on 2027-01-01.`

The complete normative vector set is in the registry (section 6).

### R-12 DISCLOSURE_MISSING

**Clause:** P-8  |  **Severity:** `fail`  |  **Unit:** `document`  |  **Surfaces:** json, md, html

**What it catches.** Fires when the standing disclosure paragraph is absent from an artefact, or when its first eight words are absent (nothing disclosure-like was emitted). The canonical text is read from docs/editorial-policy.md between the HTML-comment markers.

**Detection.**

Detector `disclosure_present`. Load the canonical string from the policy
file (between `<!-- BEGIN DISCLOSURE -->` and `<!-- END DISCLOSURE -->`, markers
excluded, stripped). The rule fires when the artefact's disclosure text does
not contain the canonical string **and** does not contain the anchor phrase
`This briefing is published by an editor` - nothing disclosure-like was emitted. A block that carries
the anchor but not the exact text is R-13's finding, not this one.

Where the disclosure text comes from: Markdown -> the `footer` segment,
stripped; HTML -> `html_disclosure_text` (section 3.5); JSON ->
`issue.disclosure`.

**Message template.**

```
R-12 {file}: standing disclosure block missing - append the canonical paragraph from docs/editorial-policy.md section 5, verbatim
```

The complete normative vector set is in the registry (section 6).

### R-13 DISCLOSURE_ALTERED

**Clause:** P-8  |  **Severity:** `fail`  |  **Unit:** `document`  |  **Surfaces:** json, md, html

**What it catches.** Fires when a disclosure block is present but does not equal the canonical string byte for byte - edited, re-wrapped, re-ordered, translated, or containing a non-ASCII substitute such as an en dash. In HTML the check is applied to the text of the element carrying data-disclosure="true"; in Markdown to the final paragraph after the last '---' rule; in JSON to issue.disclosure.

**Detection.**

Detector `disclosure_exact`. The artefact's disclosure text must equal the
canonical string **codepoint for codepoint**. Method:

1. extract per artefact as in R-12;
2. `if text.strip() != canonical: violation`.

Because the Markdown footer is compared after `.strip()`, a trailing newline
is tolerated; every interior character, every space, and the ASCII-ness of
the paragraph are not. This is what makes 'byte-identical in md and html'
testable: both surfaces must reduce to the same 476-character string.

**Message template.**

```
R-13 {file}: standing disclosure block altered - the paragraph must match docs/editorial-policy.md section 5 byte for byte (466 characters, 76 words, ASCII only)
```

The complete normative vector set is in the registry (section 6).

### R-14 SPONSOR_MISLABEL

**Clause:** P-13  |  **Severity:** `fail`  |  **Unit:** `issue`  |  **Surfaces:** json, md, html

**What it catches.** Fires when the sponsor block is unlabelled, when a sponsor name appears inside an editorial item, or when the string 'Sponsored' appears although issue.sponsor is null.

**Detection.**

Detector `sponsor_rules`. Let `sponsor = issue.sponsor`.

1. If `sponsor` is non-null: the string `Sponsored: <sponsor>` must
   appear in `issue.md` and `issue.html` (once, outside every item), and
   `sponsor` must not appear in any item segment or in the disclosure or
   subject;
2. If `sponsor` is null: the string `Sponsored` must not appear anywhere in
   the Markdown or the HTML.

Substitution is exact (case-sensitive). The sponsored block itself is exempt
from the lexicon rules; it is advertising and is labelled as such.

**Message template.**

```
R-14 {file}: sponsorship labelling violation ({detail}) - label the slot 'Sponsored: <name>' outside every item, or remove it
```

The complete normative vector set is in the registry (section 6).

### R-15 BUCKET_ENUM

**Clause:** P-14  |  **Severity:** `fail`  |  **Unit:** `issue`  |  **Surfaces:** json

**What it catches.** Every item must be tagged with exactly one of the six taxonomy ids. Fires on a missing, empty, lower-case or unknown bucket value.

**Detection.**

Detector `field_enum`. `items[].bucket` must be exactly one of
`REG`, `PROC`, `CAPEX`, `FUND`, `STD`, `STRUCT`.
Case-sensitive; an empty string is a violation.

**Message template.**

```
R-15 item {item_id}: bucket '{value}' is not one of REG, PROC, CAPEX, FUND, STD, STRUCT
```

The complete normative vector set is in the registry (section 6).

### R-16 ARTEFACT_PARITY

**Clause:** P-8, P-14  |  **Severity:** `fail`  |  **Unit:** `issue`  |  **Surfaces:** json, md, html

**What it catches.** The three artefacts must describe the same issue: identical item-id sets and counts, the same canonical disclosure in each, and at least one item. Prevents an item (or a footer) existing in one rendering and not another, which is how a violation slips past a single-format check.

**Detection.**

Detector `cross_artefact`, evaluated once per build:

1. the set of item ids in `issue.json` equals the set of Markdown item
   blocks equals the set of `data-item-id` markers in the HTML;
2. the three counts are equal and at least 1;
3. each artefact yields a non-empty disclosure (R-12 precondition).

Report one violation per mismatch, naming the artefact and the missing or
extra id.

**Message template.**

```
R-16 artefact parity: {detail}
```

The complete normative vector set is in the registry (section 6).

### R-17 HYPE_LEXICON

**Clause:** P-11  |  **Severity:** `warn`  |  **Unit:** `sentence`  |  **Surfaces:** json, md, html

**What it catches.** Flags promotional register and exclamation marks. Warn-level: it does not block the build, but every hit should be rewritten before send.

**Detection.**

Detector `regex_forbidden`. Case-insensitive search; **any** match is a
violation. Patterns:

- `\b(?:groundbreaking|paradigm shift|transformative|revolutionary|revolutionise|revolutionize|game-changing|game changing|unprecedented|game changer|breakthrough|skyrocketing|future-proof|future proof|skyrocketed|disruptive|remarkable|seamlessly|skyrocket|explosive|exciting|seamless|soaring|booming|massive|soared|boomed|huge)\b`
- `!{1,}`

Closed lexicon (28 entries), reproduced in the registry as
`terms`. Terms are matched against the whole normalised text of the unit, so a
term spanning a line break does not match - the renderer must not hard-wrap
mid-phrase, and the lexicons are written as single-line patterns.

**Message template.**

```
R-17 hype register '{match}' in {location_context} - state the quantity or the date instead
```

**Examples that must fire.**

- `The funding is a game-changing moment for the region.`
- `Demand for the alloy is booming!`

**Examples that must not fire.**

- `The call has a budget of 120 MEUR, per the work programme.`
- `Registrations rose 12 % year on year, per the statistics release.`
- `The plant will close on 2027-03-31.`

The complete normative vector set is in the registry (section 6).

### R-18 COMMENTARY_LENGTH

**Clause:** P-12  |  **Severity:** `warn`  |  **Unit:** `item`  |  **Surfaces:** json

**What it catches.** Flags commentary outside the 120-180 word band (target 150). The count is whitespace tokens in items[].commentary, excluding the title and the citation line.

**Detection.**

Detector `length_band`. Words = `len(text.split())` over
`items[].commentary`; a value outside 120-180 inclusive
is a hit. Empty commentary is a hit with value `0`.

**Message template.**

```
R-18 item {item_id}: commentary is {value} words, outside the 120-180 band (target 150)
```

The complete normative vector set is in the registry (section 6).

### R-19 NUMERIC_TRACEABILITY

**Clause:** P-10  |  **Severity:** `warn`  |  **Unit:** `item`  |  **Surfaces:** json

**What it catches.** Flags a number in the commentary that does not appear in the item's verbatim source excerpt. Warn-level because the excerpt is a sample, not the whole page; a hit means 're-open the source and check', not 'wrong'.

**Detection.**

Detector `numeric_traceability`. Extract every match of
`\b\d[\d,]*(?:\.\d+)?\b` from `items[].commentary`; normalise both the
number and `items[].source.excerpt` by deleting every `,` and `.`; a number
whose normalised form is not a substring of the normalised excerpt is a hit.
Warn-level: the excerpt is a sample, so a hit means 're-open the source'.

**Message template.**

```
R-19 item {item_id}: number '{value}' in commentary not found in source excerpt - re-open the source and confirm
```

The complete normative vector set is in the registry (section 6).

### R-20 RETRIEVAL_DATE_STALE

**Clause:** P-7  |  **Severity:** `warn`  |  **Unit:** `item`  |  **Surfaces:** json

**What it catches.** Flags a retrieval date later than the issue date, or more than 14 days before it. Warn-level; the reviewer decides whether the page was actually re-checked.

**Detection.**

Detector `date_relative`. Compare `items[].source.retrieved_date` with
`issue.issue_date`: a retrieval date after the issue date, or more than
14 days before it, is a hit.

**Message template.**

```
R-20 item {item_id}: retrieval date {value} is stale or in the future relative to issue date {detail} - re-retrieve the page
```

The complete normative vector set is in the registry (section 6).

### R-21 DUPLICATE_ITEM_ID

**Clause:** P-14  |  **Severity:** `fail`  |  **Unit:** `issue`  |  **Surfaces:** json

**What it catches.** Item ids must be unique within an issue and well formed ('<issue_date>-<nn>', two-digit sequence starting at 01). Duplicate or malformed ids make every downstream per-item check ambiguous.

**Detection.**

Detector `unique_ids`. All `items[].id` values must be unique,
each must match `^\d{4}-\d{2}-\d{2}-\d{2}$`, and the two-digit sequence must run
from `01` upward without gaps.

**Message template.**

```
R-21 item id '{value}': duplicate or malformed item id - ids must be unique and shaped '<issue_date>-<nn>' starting at 01
```

The complete normative vector set is in the registry (section 6).

### R-22 SCHEMA_MISSING_FIELD

**Clause:** P-14  |  **Severity:** `fail`  |  **Unit:** `issue`  |  **Surfaces:** json

**What it catches.** issue.json must conform to the contract in section 4. Fires on any missing required field or wrong type, so that the other checks can rely on the structure.

**Detection.**

Detector `schema`. Validate `issue.json` against section 4: every required
field present, every type correct, every `pattern` matched. Report the first
violation per object, naming the JSON path.

**Message template.**

```
R-22 schema: {detail}
```

The complete normative vector set is in the registry (section 6).

## 6. Machine-readable registry (normative)

This block is the normative rule table. The implementation transcribes it into a
single Python table (`nmb/lint_rules.py`), and a test asserts that the two are
identical field for field (section 10). Fields:

- `id`, `title`, `clause`, `severity`, `unit`, `surfaces`, `description`,
  `message` - as in section 5;
- `detector` - the detection method; `kind` selects the algorithm in section 5;
- `vectors` - `positive` entries must fire the rule, `negative` entries must not.
  Structural rules carry `kind: structural` and prose vectors instead of
  regex-testable strings.

```json
{
  "registry_version": "1.0",
  "issue_schema": "docs/lint-rules.md section 4",
  "policy": "docs/editorial-policy.md",
  "rules": [
    {
      "id": "R-01",
      "title": "NAMED_INDIVIDUAL",
      "clause": [
        "P-1"
      ],
      "severity": "fail",
      "unit": "sentence",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires when the text names a person. Protects against personal reputational exposure and is the strictest rule in the set: there is no permitted way to name a person in this publication.",
      "detector": {
        "kind": "person_name",
        "subdetectors": [
          {
            "name": "D1_title_prefix",
            "pattern": "\\b(?:Mr|Mrs|Ms|Miss|Dr|Drs|Prof|Professor|President|Vice President|Commissioner|Minister|Director-General|Secretary-General|Secretary General|Chairman|Chairwoman|Chairperson|Chair|CEO|CFO|CTO|COO|Spokesperson|Spokesman|Spokeswoman|Ambassador|Judge|Sir|Dame)\\.?\\s+[A-Z][a-z]{1,15}(?:[-'’][A-Z][a-z]{1,15})?(?:\\s+[A-Z][a-z]{1,15}(?:[-'’][A-Z][a-z]{1,15})?)?",
            "note": "Title followed by one or two capitalised name tokens. A title followed by a lower-case word ('the President of the Commission') does not fire, because no person is named."
          },
          {
            "name": "D2_initials",
            "pattern": "(?<![A-Za-z])(?:[A-Z]\\.\\s?){1,3}[A-Z][a-z]{1,20}(?![a-z])",
            "suppress_prefixes": [
              "U.S.",
              "U.K.",
              "E.U.",
              "U.N."
            ],
            "suppress_single_initial_in": [
              "I",
              "V",
              "X",
              "L",
              "C",
              "D",
              "M"
            ],
            "suppress_if_preceded_by_capitalised_word": true,
            "note": "Initials followed by a capitalised word ('J. Smith', 'A. B. Nilsson'). Suppressed when the initials are a country or organisation acronym prefix ('U.S. Steel'); when the only initial is a roman-numeral letter used alone ('Annex I. Importers must ...'); and when the match is preceded by a capitalised word, which marks a section or annex reference ('Annex I.', 'Plan B.') rather than a name."
          },
          {
            "name": "D3_bare_pair",
            "pattern": "(?<![A-Za-z])([A-Z][a-z]{1,15})\\s+((?:van|von|de|der|da|di|bin|al)\\s+)?([A-Z][a-z]{1,15})(?![a-z])",
            "require_sentence_cue": true,
            "suppress_if_first_in": [
              "the",
              "this",
              "that",
              "these",
              "those",
              "a",
              "an",
              "its",
              "their",
              "our",
              "european",
              "nordic",
              "national",
              "international",
              "global",
              "regional",
              "central",
              "northern",
              "southern",
              "eastern",
              "western",
              "united",
              "member",
              "joint",
              "federal",
              "executive",
              "general",
              "swedish",
              "norwegian",
              "danish",
              "finnish",
              "german",
              "dutch",
              "french",
              "italian",
              "spanish",
              "polish",
              "czech",
              "austrian",
              "belgian",
              "swiss",
              "chinese",
              "japanese",
              "korean",
              "american",
              "irish",
              "baltic",
              "atlantic",
              "arctic",
              "honourable",
              "annual",
              "weekly",
              "monthly",
              "quarterly",
              "new",
              "old",
              "north",
              "south",
              "east",
              "west",
              "great",
              "little",
              "smart",
              "tenders",
              "electronic",
              "official",
              "court",
              "council",
              "union",
              "state",
              "states",
              "republic",
              "kingdom",
              "city",
              "port",
              "lake",
              "mount",
              "saint",
              "st",
              "climate",
              "renewable",
              "circular",
              "carbon",
              "critical",
              "raw",
              "green",
              "clean",
              "industrial",
              "energy",
              "metal",
              "metals",
              "steel",
              "chemical",
              "chemicals",
              "plastic",
              "plastics",
              "composite",
              "composites",
              "mining",
              "mineral",
              "minerals",
              "battery",
              "batteries",
              "public",
              "private",
              "internal",
              "external",
              "market",
              "trade",
              "industry",
              "business",
              "material",
              "materials",
              "product",
              "products",
              "process",
              "processes",
              "safety",
              "quality",
              "environment",
              "environmental",
              "innovation",
              "research",
              "science",
              "technology",
              "investment",
              "capital",
              "growth",
              "europe",
              "nordics",
              "scandinavia"
            ],
            "suppress_if_second_in": [
              "norway",
              "sweden",
              "denmark",
              "finland",
              "iceland",
              "estonia",
              "germany",
              "netherlands",
              "belgium",
              "france",
              "italy",
              "spain",
              "poland",
              "china",
              "japan",
              "korea",
              "india",
              "brazil",
              "turkey",
              "europe",
              "eu",
              "eea",
              "gothenburg",
              "stockholm",
              "oslo",
              "copenhagen",
              "helsinki",
              "malmo",
              "bergen",
              "tampere",
              "espoo",
              "uppsala",
              "eskilstuna",
              "gavle",
              "boras",
              "aluminium",
              "aluminum",
              "copper",
              "zinc",
              "nickel",
              "titanium",
              "cobalt",
              "lithium",
              "silicon",
              "graphite",
              "cement",
              "glass",
              "timber",
              "wood",
              "pulp",
              "paper",
              "textile",
              "fibre",
              "fiber",
              "commission",
              "council",
              "union",
              "parliament",
              "agency",
              "authority",
              "board",
              "committee",
              "directorate",
              "ministry",
              "government",
              "states",
              "republic",
              "court",
              "justice",
              "bank",
              "fund",
              "programme",
              "program",
              "office",
              "register",
              "journal",
              "bulletin",
              "daily",
              "monitor",
              "portal",
              "institute",
              "association",
              "federation",
              "administration",
              "secretariat",
              "assembly",
              "tribunal",
              "ombudsman",
              "executive",
              "college",
              "summit",
              "regulation",
              "directive",
              "decision",
              "act",
              "law",
              "code",
              "standard",
              "standards",
              "report",
              "review",
              "brief",
              "briefing",
              "materials",
              "metals",
              "steel",
              "chemicals",
              "plastics",
              "composites",
              "industry",
              "industries",
              "manufacturing",
              "group",
              "holdings",
              "partners",
              "solutions",
              "systems",
              "technologies",
              "technology",
              "energy",
              "power",
              "works",
              "mills",
              "plant",
              "site",
              "division",
              "sector",
              "market",
              "trade",
              "economy",
              "policy",
              "data",
              "statistics",
              "trends",
              "outlook",
              "watch",
              "radar",
              "notice",
              "notices",
              "tender",
              "tenders",
              "award",
              "awards",
              "contract",
              "contracts",
              "framework",
              "agreement",
              "scheme",
              "programmes",
              "programs",
              "call",
              "calls",
              "directive",
              "annex",
              "annexes",
              "amendment",
              "amendment",
              "consultation",
              "enquiry",
              "inquiry",
              "applications",
              "application",
              "authorisation",
              "authorization",
              "restriction",
              "restrictions",
              "substance",
              "substances"
            ],
            "suppress_if_next_token_capitalised": true,
            "suppress_if_head_noun_within": 3,
            "note": "Two adjacent capitalised tokens with no intervening particle, when the sentence carries a human cue word (said, appointed, analyst, ...). Suppressed when either token is an institutional, geographic, material or industry word; when the next token is also capitalised (multi-word organisation or title, e.g. 'Carbon Border Adjustment Mechanism'); and when a company or institution head noun (AB, Commission, Daily, ...) follows within three tokens."
          }
        ],
        "preprocessing": "Strip every http(s) URL from the text before matching."
      },
      "message": "R-01 named individual '{match}' in {location_context} - no person may be named anywhere in the issue",
      "vectors": {
        "positive": [
          "Commissioner Kadri Simson announced the delegated act.",
          "Dr Ingrid Almgren said the deadline stands.",
          "J. Smith told the committee that the file was closed.",
          "Anna Lindqvist said the restriction applies from 2027.",
          "The notice was prepared by Maria Berg, according to ECHA.",
          "ECHA said the dossier was submitted by Per-Olof Nilsson.",
          "The file was prepared by A. Nilsson, per the notice."
        ],
        "negative": [
          "The President of the Commission signed the act on 2026-11-19.",
          "The Minister for Climate and Environment issued the order.",
          "ECHA added two substances to the candidate list.",
          "Imports are listed in Annex I. Importers must register from 2027-01-01.",
          "The plan is Plan B. Companies must file by March.",
          "The Carbon Border Adjustment Mechanism applies from 2026, the Commission said.",
          "Tenders Electronic Daily published the notice, according to the authority.",
          "European Commission said the register would be updated.",
          "Member States said the deadline was tight.",
          "Nordic Council of Ministers said the programme would continue.",
          "The Swedish Chemicals Agency said the list would change.",
          "Smart High Tech AB said the plant would expand in Gothenburg.",
          "U.S. Steel reported a capacity increase at its plant.",
          "Renewable Energy Directive said the scope was unchanged.",
          "The Commission's Directorate-General for Environment confirmed the date.",
          "Konkurrensverket said the merger review would continue."
        ]
      }
    },
    {
      "id": "R-02",
      "title": "COMPARISON_RANKING",
      "clause": [
        "P-2"
      ],
      "severity": "fail",
      "unit": "sentence",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires on any comparison between companies, products, materials, processes, bids or countries, and on any ranking or ordering. The publication reports rules and dates, never a league table.",
      "detector": {
        "kind": "regex_forbidden",
        "patterns": [
          "\\b(?:more expensive than|more efficient than|the better material|the better supplier|more reliable than|more durable than|the better option|the better choice|the better system|which is better|underperformed|preferred over|compared with|outperforming|underperforms|cheaper than|outperformed|underperform|head-to-head|compared to|better than|outperforms|superior to|worse than|outperform|versus|vs\\.)\\b",
          "\\b(?:second only to|market leader|market-leader|award-winning|award winning|top supplier|first choice|number one|top ranked|top choice|top player|top tier|top-tier|top pick|ranking|ranked|winner|ranks|no\\. 1|rank|no 1|#1)\\b"
        ],
        "terms": [
          "compared with",
          "compared to",
          "better than",
          "worse than",
          "cheaper than",
          "more expensive than",
          "more durable than",
          "more efficient than",
          "more reliable than",
          "outperforms",
          "outperform",
          "outperformed",
          "outperforming",
          "underperforms",
          "underperform",
          "underperformed",
          "superior to",
          "preferred over",
          "head-to-head",
          "versus",
          "vs.",
          "which is better",
          "the better option",
          "the better choice",
          "the better material",
          "the better supplier",
          "the better system",
          "ranked",
          "ranks",
          "rank",
          "ranking",
          "number one",
          "no. 1",
          "no 1",
          "#1",
          "top tier",
          "top-tier",
          "top ranked",
          "top choice",
          "top pick",
          "top supplier",
          "top player",
          "market leader",
          "market-leader",
          "winner",
          "award-winning",
          "award winning",
          "first choice",
          "second only to"
        ]
      },
      "message": "R-02 comparison or ranking phrasing '{match}' in {location_context} - report the fact and the number, never a comparison",
      "vectors": {
        "positive": [
          "Prices are now cheaper than imported equivalents.",
          "The new line outperforms the older process on yield.",
          "The suppliers were ranked by delivery volume.",
          "This material is superior to the incumbent grade.",
          "The authority compared with last year's notice.",
          "The framework is the market leader in its segment.",
          "The bid was award-winning in scope."
        ],
        "negative": [
          "The restriction applies to articles containing more than 0.1 % of the substance.",
          "The Commission cleared the acquisition without conditions.",
          "Capacity rose to 120,000 t/yr from 95,000 t/yr, per the statement.",
          "The consultation closes on 2026-12-18.",
          "The threshold applies from 2027-01-01 to all imports covered by Annex I.",
          "The award notice lists three lots with a total value of 40 MSEK."
        ]
      }
    },
    {
      "id": "R-03",
      "title": "ENDORSEMENT",
      "clause": [
        "P-3"
      ],
      "severity": "fail",
      "unit": "sentence",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires on recommending, endorsing, or telling the reader which option to pick. A sourcing recommendation is a commercial act and is out of scope for this publication.",
      "detector": {
        "kind": "regex_forbidden",
        "patterns": [
          "\\b(?:proven track record|our recommendation|worth investing in|worth considering|proven technology|highly recommend|should switch to|tried and tested|ought to choose|proven solution|worth pursuing|go-to supplier|go-to material|go-to solution|should specify|go-to partner|should choose|should select|we recommend|worth buying|i recommend|should buy|must-have|must have|endorses|endorsed|endorse)\\b"
        ],
        "terms": [
          "we recommend",
          "i recommend",
          "highly recommend",
          "our recommendation",
          "endorses",
          "endorse",
          "endorsed",
          "worth buying",
          "worth considering",
          "worth investing in",
          "worth pursuing",
          "must-have",
          "must have",
          "go-to supplier",
          "go-to partner",
          "go-to material",
          "go-to solution",
          "should choose",
          "should select",
          "should buy",
          "should switch to",
          "should specify",
          "ought to choose",
          "tried and tested",
          "proven track record",
          "proven solution",
          "proven technology"
        ]
      },
      "message": "R-03 endorsement phrasing '{match}' in {location_context} - the briefing does not recommend or endorse",
      "vectors": {
        "positive": [
          "We recommend the low-carbon grade for structural use.",
          "This supplier is the go-to partner for the sector.",
          "Buyers should choose a compliant alloy before the deadline.",
          "The material is worth considering for cold-formed parts.",
          "The system has a proven track record in Nordic plants.",
          "Specifiers should specify the certified grade."
        ],
        "negative": [
          "ECHA recommended adding the substance to the candidate list on 2026-11-25.",
          "The Commission recommended that Member States transpose the directive by 2027.",
          "The committee's opinion supports the proposed restriction.",
          "The agency published its recommendation in the register.",
          "EFSA's scientific opinion was published alongside the draft act."
        ]
      }
    },
    {
      "id": "R-04",
      "title": "COMPANY_EVALUATIVE",
      "clause": [
        "P-4"
      ],
      "severity": "fail",
      "unit": "sentence",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires when a company name appears in a sentence that also carries an evaluative frame (judgement, characterisation, prediction of standing). A company may be named only where a specific public fact is reported.",
      "detector": {
        "kind": "company_evaluative",
        "company_pattern": "\\b[A-Z][A-Za-z&.\\-]*(?:\\s+[A-Z][A-Za-z&.\\-]*){0,4}\\s(?:AB|AS|ASA|Oy|OyJ|GmbH|Inc|Ltd|PLC|plc|AG|BV|NV|A/S|ApS|SA|SAS)\\b",
        "evaluative_pattern": "\\b(?:solid track record|aggressive pricing|ahead of the pack|cost-competitive|behind the curve|in pole position|well-positioned|well positioned|strong position|trusted partner|under pressure|weak offering|struggling|reputable|respected|dominant|credible|lagging)\\b",
        "terms": [
          "well-positioned",
          "well positioned",
          "strong position",
          "struggling",
          "under pressure",
          "dominant",
          "lagging",
          "credible",
          "reputable",
          "solid track record",
          "weak offering",
          "aggressive pricing",
          "cost-competitive",
          "trusted partner",
          "respected",
          "ahead of the pack",
          "behind the curve",
          "in pole position"
        ],
        "gazetteer_key": "companies"
      },
      "message": "R-04 company '{match}' appears in an evaluative sentence in {location_context} - name a company only to report a specific public fact",
      "vectors": {
        "positive": [
          "Acme AB is struggling with its Gavle line, per the notice.",
          "Nordic Metals AB is well-positioned for the new threshold.",
          "The supplier Boliden AB is dominant in the region.",
          "Stena Aluminium AB remains under pressure on margins.",
          "Outokumpu Oy is lagging its peers on the filing."
        ],
        "negative": [
          "Acme AB reported a 40 % capacity increase at its Gavle plant, per its 2026-02-03 statement.",
          "Acme AB reported a 40 % capacity increase at its Gävle plant, per its 2026-02-03 statement.",
          "The Commission cleared the acquisition of Company Y by Company Z without conditions.",
          "Boliden AB filed its environmental permit application on 2026-11-14.",
          "Outokumpu Oy announced the closure of its mill in Degerfors, per the notice of 2026-11-02.",
          "The award notice names Stena Aluminium AB as the supplier for lot 2.",
          "The company reported a 40 % capacity increase at its Gavle plant."
        ]
      }
    },
    {
      "id": "R-05",
      "title": "SUPERLATIVE",
      "clause": [
        "P-5"
      ],
      "severity": "fail",
      "unit": "sentence",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires on any superlative applied to a company, product, material, process or the publication itself, even when the source uses it. The replacement is always a number from the source.",
      "detector": {
        "kind": "regex_forbidden",
        "patterns": [
          "\\b(?:highest performance|state-of-the-art|state of the art|industry-leading|industry leading|next-generation|next generation|highest quality|market-leading|market leading|most efficient|most advanced|most reliable|gold standard|only supplier|cutting-edge|cutting edge|unparalleled|most capable|world-class|world class|unsurpassed|outstanding|unrivalled|unrivaled|unmatched|excellent|strongest|ultimate|greatest|premier|premium|fastest|largest|biggest|best)\\b",
          "\\bmost\\s+(?:advanced|efficient|reliable|capable|important|significant)\\b"
        ],
        "terms": [
          "world-class",
          "world class",
          "state-of-the-art",
          "state of the art",
          "cutting-edge",
          "cutting edge",
          "industry-leading",
          "industry leading",
          "market-leading",
          "market leading",
          "premier",
          "premium",
          "ultimate",
          "unrivalled",
          "unrivaled",
          "unmatched",
          "unparalleled",
          "unsurpassed",
          "excellent",
          "outstanding",
          "best",
          "greatest",
          "fastest",
          "largest",
          "biggest",
          "strongest",
          "most advanced",
          "most efficient",
          "most reliable",
          "most capable",
          "gold standard",
          "next-generation",
          "next generation",
          "only supplier",
          "highest quality",
          "highest performance"
        ]
      },
      "message": "R-05 superlative '{match}' in {location_context} - replace it with the quantified fact from the source",
      "vectors": {
        "positive": [
          "The plant is the largest in the Nordic region.",
          "Acme AB offers a world-class testing service.",
          "The new grade is state-of-the-art for cold forming.",
          "The company is the biggest importer of the alloy.",
          "This is the best available route for compliance.",
          "The process is the most advanced in the sector."
        ],
        "negative": [
          "The plant has a capacity of 120,000 t/yr, per the statement of 2026-11-12.",
          "The restriction applies from 2027-01-01.",
          "The company reported 3,400 employees and 2 production sites.",
          "The consultation received 148 responses, per the summary.",
          "The framework covers 40 MSEK over four years."
        ]
      }
    },
    {
      "id": "R-06",
      "title": "MISSING_SOURCE_URL",
      "clause": [
        "P-6"
      ],
      "severity": "fail",
      "unit": "item",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Every item must carry a primary source URL as visible text. Fires when the citation line is absent from an item, or when items[].source.url is empty in issue.json.",
      "detector": {
        "kind": "required_match",
        "pattern": "(?m)^Source:\\s+\\S+",
        "prose_pattern": "(?m)^Source:\\s+\\S+",
        "json_field": "items[].source.url"
      },
      "message": "R-06 item {item_id}: no primary source URL - every item must cite 'Source: <url> (retrieved YYYY-MM-DD)'",
      "vectors": {
        "positive": [
          "Acme AB reported a capacity increase at its Gavle plant.",
          "See the notice at example.org/notice/123 for details."
        ],
        "negative": [
          "Acme AB reported a capacity increase at its Gavle plant.\n\nSource: https://example.org/notice/123 (retrieved 2026-11-30)",
          "Source: https://ted.europa.eu/notice/123-2026 (retrieved 2026-11-30)",
          "Source: ftp://example.org/notice/123 (retrieved 2026-11-30)"
        ]
      }
    },
    {
      "id": "R-07",
      "title": "MISSING_RETRIEVAL_DATE",
      "clause": [
        "P-7"
      ],
      "severity": "fail",
      "unit": "item",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Every item must carry the UTC date on which the source URL was fetched. Fires when no '(retrieved ...)' group is present at all, or when items[].source.retrieved_date is null or empty. A group that is present but malformed is R-08, not this rule.",
      "detector": {
        "kind": "required_match",
        "pattern": "\\(retrieved\\b",
        "gate_pattern": "(?m)^Source:\\s+\\S+",
        "json_field": "items[].source.retrieved_date"
      },
      "message": "R-07 item {item_id}: retrieval date missing - the citation must read '(retrieved YYYY-MM-DD)'",
      "vectors": {
        "positive": [
          "Source: https://example.org/notice/123",
          "Source: https://ted.europa.eu/notice/123-2026 "
        ],
        "negative": [
          "Source: https://example.org/notice/123 (retrieved 2026-11-30)",
          "Source: https://ted.europa.eu/notice/123-2026 (retrieved 2026-11-24)",
          "Source: https://example.org/notice/123 (retrieved last week)",
          "The directive applies from 2027-01-01 to the listed articles."
        ]
      }
    },
    {
      "id": "R-08",
      "title": "INVALID_RETRIEVAL_DATE",
      "clause": [
        "P-7"
      ],
      "severity": "fail",
      "unit": "item",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires when a retrieval date is present but is not a real ISO 8601 calendar date (wrong shape, or a date that does not exist such as 2026-02-30).",
      "detector": {
        "kind": "retrieval_date_valid",
        "extract_pattern": "\\(retrieved\\s+([^)]*)\\)",
        "accept_pattern": "^\\d{4}-\\d{2}-\\d{2}$",
        "json_field": "items[].source.retrieved_date"
      },
      "message": "R-08 item {item_id}: retrieval date '{value}' is not a valid YYYY-MM-DD calendar date",
      "vectors": {
        "positive": [
          "(retrieved 30 November 2026)",
          "(retrieved 2026-02-30)",
          "(retrieved 26-11-30)",
          "(retrieved 2026-13-01)"
        ],
        "negative": [
          "(retrieved 2026-11-30)",
          "(retrieved 2024-02-29)"
        ]
      }
    },
    {
      "id": "R-09",
      "title": "INVALID_SOURCE_URL",
      "clause": [
        "P-6"
      ],
      "severity": "fail",
      "unit": "item",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires when the cited URL is not a well-formed public http(s) URL: wrong scheme, no public host, a loopback or private host, embedded credentials, or a shortening/redirect wrapper.",
      "detector": {
        "kind": "url_valid",
        "extract_pattern": "(?m)^Source:\\s+(\\S+)",
        "accept_pattern": "^https?://[A-Za-z0-9](?:[A-Za-z0-9\\-]*[A-Za-z0-9])?(?:\\.[A-Za-z0-9](?:[A-Za-z0-9\\-]*[A-Za-z0-9])?)*\\.[A-Za-z]{2,}(?::\\d{1,5})?(?:/[^\\s]*)?$",
        "deny_hosts": [
          "localhost",
          "127.0.0.1",
          "0.0.0.0",
          "::1",
          "[::1]"
        ],
        "deny_host_suffixes": [
          "bit.ly",
          "tinyurl.com",
          "t.co",
          "ow.ly",
          "buff.ly",
          "goo.gl"
        ],
        "deny_userinfo": true,
        "json_field": "items[].source.url"
      },
      "message": "R-09 item {item_id}: source URL '{value}' is not a public http(s) URL - cite the full primary URL with no redirect wrapper",
      "vectors": {
        "positive": [
          "Source: ftp://example.org/notice/123 (retrieved 2026-11-30)",
          "Source: https://localhost:8080/notice/123 (retrieved 2026-11-30)",
          "Source: https://user:pass@example.org/notice (retrieved 2026-11-30)",
          "Source: https://bit.ly/3xYzAbC (retrieved 2026-11-30)",
          "Source: example.org/notice/123 (retrieved 2026-11-30)",
          "Source: https://intranet/notice/123 (retrieved 2026-11-30)"
        ],
        "negative": [
          "Source: https://example.org/notice/123 (retrieved 2026-11-30)",
          "Source: https://ted.europa.eu/en/notice/-/detail/123456-2026 (retrieved 2026-11-30)",
          "Source: https://echa.europa.eu/candidate-list-table (retrieved 2026-11-30)",
          "Source: https://www.regeringen.se/artiklar/2026/11/forordning (retrieved 2026-11-30)",
          "Source: https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=OJ:L_20260234 (retrieved 2026-11-30)"
        ]
      }
    },
    {
      "id": "R-10",
      "title": "AGGREGATOR_ONLY",
      "clause": [
        "P-9"
      ],
      "severity": "fail",
      "unit": "item",
      "surfaces": [
        "json"
      ],
      "description": "Fires when every URL cited for an item is on the aggregator list (social networks, user-generated and wiki pages, press-release wires, news aggregators). A wire or social link is permitted alongside a primary source, never as the only source. The contract carries one source URL per item, so in practice this is that single URL; the rule is written for the general case.",
      "detector": {
        "kind": "aggregator_only",
        "host_list_key": "aggregator_hosts",
        "json_field": "items[].source.url",
        "host_match": "registrable_domain_suffix"
      },
      "message": "R-10 item {item_id}: only aggregator or wire source '{value}' - cite the primary publisher instead",
      "vectors": {
        "positive": [
          "https://www.linkedin.com/posts/acme_capacity-123",
          "https://en.wikipedia.org/wiki/Carbon_Border_Adjustment_Mechanism",
          "https://www.prnewswire.com/news-releases/acme-expands-301234.html",
          "https://x.com/echamedia/status/123456"
        ],
        "negative": [
          "https://www.regeringen.se/artiklar/2026/11/forordning",
          "https://ted.europa.eu/en/notice/-/detail/123456-2026",
          "https://www.acme.se/press/capacity-increase"
        ]
      }
    },
    {
      "id": "R-11",
      "title": "RUMOUR_LEXICON",
      "clause": [
        "P-9"
      ],
      "severity": "fail",
      "unit": "sentence",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires on hedged, unattributed or speculative reporting. If a fact is not stated by the cited source, it is not published - including the fact that someone else reported it.",
      "detector": {
        "kind": "regex_forbidden",
        "patterns": [
          "\\b(?:expected to be announced|people familiar with|industry insiders|sources close to|industry insider|it is understood|understood to be|are believed to|is believed to|we understand|sources said|unconfirmed|sources say|reportedly|allegedly|rumoured|rumours|rumored|we hear|rumour)\\b"
        ],
        "terms": [
          "reportedly",
          "rumour",
          "rumours",
          "rumored",
          "rumoured",
          "allegedly",
          "unconfirmed",
          "sources say",
          "sources said",
          "sources close to",
          "people familiar with",
          "industry insiders",
          "industry insider",
          "it is understood",
          "understood to be",
          "we understand",
          "we hear",
          "is believed to",
          "are believed to",
          "expected to be announced"
        ]
      },
      "message": "R-11 rumour or speculative phrasing '{match}' in {location_context} - publish only what the cited source states",
      "vectors": {
        "positive": [
          "The plant will reportedly close in 2027.",
          "Sources say the merger is imminent.",
          "The substance is allegedly already restricted.",
          "The call is expected to be announced in December.",
          "Industry insiders expect a consolidation.",
          "The decision is understood to be imminent."
        ],
        "negative": [
          "The company announced the closure on 2026-11-02.",
          "The consultation closes on 2026-12-18, per the notice.",
          "The Commission stated that the act enters into force on 2027-01-01.",
          "The register lists 242 substances as of 2026-11-25."
        ]
      }
    },
    {
      "id": "R-12",
      "title": "DISCLOSURE_MISSING",
      "clause": [
        "P-8"
      ],
      "severity": "fail",
      "unit": "document",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires when the standing disclosure paragraph is absent from an artefact, or when its first eight words are absent (nothing disclosure-like was emitted). The canonical text is read from docs/editorial-policy.md between the HTML-comment markers.",
      "detector": {
        "kind": "disclosure_present",
        "marker_begin": "<!-- BEGIN DISCLOSURE -->",
        "marker_end": "<!-- END DISCLOSURE -->",
        "anchor": "This briefing is published by an editor",
        "json_field": "issue.disclosure"
      },
      "message": "R-12 {file}: standing disclosure block missing - append the canonical paragraph from docs/editorial-policy.md section 5, verbatim",
      "vectors": {
        "kind": "structural",
        "positive": [
          "no footer at all"
        ],
        "negative": [
          "footer with canonical paragraph"
        ]
      }
    },
    {
      "id": "R-13",
      "title": "DISCLOSURE_ALTERED",
      "clause": [
        "P-8"
      ],
      "severity": "fail",
      "unit": "document",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires when a disclosure block is present but does not equal the canonical string byte for byte - edited, re-wrapped, re-ordered, translated, or containing a non-ASCII substitute such as an en dash. In HTML the check is applied to the text of the element carrying data-disclosure=\"true\"; in Markdown to the final paragraph after the last '---' rule; in JSON to issue.disclosure.",
      "detector": {
        "kind": "disclosure_exact",
        "marker_begin": "<!-- BEGIN DISCLOSURE -->",
        "marker_end": "<!-- END DISCLOSURE -->",
        "anchor": "This briefing is published by an editor",
        "json_field": "issue.disclosure",
        "compare": "exact_codepoint"
      },
      "message": "R-13 {file}: standing disclosure block altered - the paragraph must match docs/editorial-policy.md section 5 byte for byte (466 characters, 76 words, ASCII only)",
      "vectors": {
        "kind": "structural",
        "positive": [
          "canonical text with 'Gothenburg - an' replaced by 'Gothenburg – an' (en dash)",
          "canonical text re-wrapped across two lines",
          "canonical text with the AI-assistance sentence removed"
        ],
        "negative": [
          "canonical text, unmodified"
        ]
      }
    },
    {
      "id": "R-14",
      "title": "SPONSOR_MISLABEL",
      "clause": [
        "P-13"
      ],
      "severity": "fail",
      "unit": "issue",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Fires when the sponsor block is unlabelled, when a sponsor name appears inside an editorial item, or when the string 'Sponsored' appears although issue.sponsor is null.",
      "detector": {
        "kind": "sponsor_rules",
        "marker": "Sponsored",
        "json_field": "issue.sponsor",
        "text_surfaces": [
          "md",
          "html"
        ]
      },
      "message": "R-14 {file}: sponsorship labelling violation ({detail}) - label the slot 'Sponsored: <name>' outside every item, or remove it",
      "vectors": {
        "kind": "structural",
        "positive": [
          "issue.sponsor = 'Acme AB' and no 'Sponsored' string in md/html",
          "issue.sponsor = 'Acme AB' and 'Acme AB' appears inside item 2 commentary",
          "issue.sponsor = null and 'Sponsored' appears in md"
        ],
        "negative": [
          "issue.sponsor = 'Acme AB' and md/html carry 'Sponsored: Acme AB' before item 1 only",
          "issue.sponsor = null and no 'Sponsored' string anywhere"
        ]
      }
    },
    {
      "id": "R-15",
      "title": "BUCKET_ENUM",
      "clause": [
        "P-14"
      ],
      "severity": "fail",
      "unit": "issue",
      "surfaces": [
        "json"
      ],
      "description": "Every item must be tagged with exactly one of the six taxonomy ids. Fires on a missing, empty, lower-case or unknown bucket value.",
      "detector": {
        "kind": "field_enum",
        "json_field": "items[].bucket",
        "allowed": [
          "REG",
          "PROC",
          "CAPEX",
          "FUND",
          "STD",
          "STRUCT"
        ],
        "case_sensitive": true
      },
      "message": "R-15 item {item_id}: bucket '{value}' is not one of REG, PROC, CAPEX, FUND, STD, STRUCT",
      "vectors": {
        "kind": "structural",
        "positive": [
          "items[0].bucket = 'reg'",
          "items[0].bucket = 'MARKET'",
          "items[0].bucket = ''"
        ],
        "negative": [
          "items[0].bucket = 'REG'",
          "items[0].bucket = 'STRUCT'"
        ]
      }
    },
    {
      "id": "R-16",
      "title": "ARTEFACT_PARITY",
      "clause": [
        "P-8",
        "P-14"
      ],
      "severity": "fail",
      "unit": "issue",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "The three artefacts must describe the same issue: identical item-id sets and counts, the same canonical disclosure in each, and at least one item. Prevents an item (or a footer) existing in one rendering and not another, which is how a violation slips past a single-format check.",
      "detector": {
        "kind": "cross_artefact",
        "compare": [
          "item_id_set",
          "item_count",
          "disclosure_presence"
        ]
      },
      "message": "R-16 artefact parity: {detail}",
      "vectors": {
        "kind": "structural",
        "positive": [
          "md has items 01-06, html has items 01-05",
          "json item id '2026-12-02-03' missing from md",
          "html has no disclosure element"
        ],
        "negative": [
          "all three artefacts carry items 01-06 and the canonical disclosure"
        ]
      }
    },
    {
      "id": "R-17",
      "title": "HYPE_LEXICON",
      "clause": [
        "P-11"
      ],
      "severity": "warn",
      "unit": "sentence",
      "surfaces": [
        "json",
        "md",
        "html"
      ],
      "description": "Flags promotional register and exclamation marks. Warn-level: it does not block the build, but every hit should be rewritten before send.",
      "detector": {
        "kind": "regex_forbidden",
        "patterns": [
          "\\b(?:groundbreaking|paradigm shift|transformative|revolutionary|revolutionise|revolutionize|game-changing|game changing|unprecedented|game changer|breakthrough|skyrocketing|future-proof|future proof|skyrocketed|disruptive|remarkable|seamlessly|skyrocket|explosive|exciting|seamless|soaring|booming|massive|soared|boomed|huge)\\b",
          "!{1,}"
        ],
        "terms": [
          "revolutionary",
          "revolutionise",
          "revolutionize",
          "game-changing",
          "game changing",
          "game changer",
          "groundbreaking",
          "breakthrough",
          "disruptive",
          "skyrocketing",
          "skyrocketed",
          "skyrocket",
          "soaring",
          "soared",
          "booming",
          "boomed",
          "explosive",
          "massive",
          "huge",
          "exciting",
          "remarkable",
          "unprecedented",
          "paradigm shift",
          "transformative",
          "future-proof",
          "future proof",
          "seamless",
          "seamlessly"
        ]
      },
      "message": "R-17 hype register '{match}' in {location_context} - state the quantity or the date instead",
      "vectors": {
        "positive": [
          "The funding is a game-changing moment for the region.",
          "Demand for the alloy is booming!",
          "The new line is a breakthrough for the plant.",
          "The programme was described as transformative.",
          "This is an exciting development for the sector."
        ],
        "negative": [
          "The call has a budget of 120 MEUR, per the work programme.",
          "Registrations rose 12 % year on year, per the statistics release.",
          "The plant will close on 2027-03-31.",
          "The directive enters into force on 2026-12-01."
        ]
      }
    },
    {
      "id": "R-18",
      "title": "COMMENTARY_LENGTH",
      "clause": [
        "P-12"
      ],
      "severity": "warn",
      "unit": "item",
      "surfaces": [
        "json"
      ],
      "description": "Flags commentary outside the 120-180 word band (target 150). The count is whitespace tokens in items[].commentary, excluding the title and the citation line.",
      "detector": {
        "kind": "length_band",
        "json_field": "items[].commentary",
        "min": 120,
        "max": 180,
        "count": "whitespace_tokens"
      },
      "message": "R-18 item {item_id}: commentary is {value} words, outside the 120-180 band (target 150)",
      "vectors": {
        "kind": "structural",
        "positive": [
          "commentary of 96 words",
          "commentary of 214 words",
          "empty commentary"
        ],
        "negative": [
          "commentary of 148 words",
          "commentary of 120 words",
          "commentary of 180 words"
        ]
      }
    },
    {
      "id": "R-19",
      "title": "NUMERIC_TRACEABILITY",
      "clause": [
        "P-10"
      ],
      "severity": "warn",
      "unit": "item",
      "surfaces": [
        "json"
      ],
      "description": "Flags a number in the commentary that does not appear in the item's verbatim source excerpt. Warn-level because the excerpt is a sample, not the whole page; a hit means 're-open the source and check', not 'wrong'.",
      "detector": {
        "kind": "numeric_traceability",
        "commentary_field": "items[].commentary",
        "excerpt_field": "items[].source.excerpt",
        "number_pattern": "\\b\\d[\\d,]*(?:\\.\\d+)?\\b",
        "normalise": "remove_commas_and_dots"
      },
      "message": "R-19 item {item_id}: number '{value}' in commentary not found in source excerpt - re-open the source and confirm",
      "vectors": {
        "kind": "structural",
        "positive": [
          "commentary says 40 % while excerpt says 40 per cent and 12 MSEK",
          "commentary says 120,000 t/yr while excerpt says 95,000 t"
        ],
        "negative": [
          "commentary '40 %' against excerpt 'a 40 % capacity increase'",
          "commentary '120,000 t/yr' against excerpt '120,000 tonnes per year'"
        ]
      }
    },
    {
      "id": "R-20",
      "title": "RETRIEVAL_DATE_STALE",
      "clause": [
        "P-7"
      ],
      "severity": "warn",
      "unit": "item",
      "surfaces": [
        "json"
      ],
      "description": "Flags a retrieval date later than the issue date, or more than 14 days before it. Warn-level; the reviewer decides whether the page was actually re-checked.",
      "detector": {
        "kind": "date_relative",
        "field": "items[].source.retrieved_date",
        "issue_field": "issue.issue_date",
        "max_age_days": 14,
        "reject_future": true
      },
      "message": "R-20 item {item_id}: retrieval date {value} is stale or in the future relative to issue date {detail} - re-retrieve the page",
      "vectors": {
        "kind": "structural",
        "positive": [
          "issue_date 2026-12-02, retrieved_date 2026-11-01",
          "issue_date 2026-12-02, retrieved_date 2026-12-09"
        ],
        "negative": [
          "issue_date 2026-12-02, retrieved_date 2026-11-24"
        ]
      }
    },
    {
      "id": "R-21",
      "title": "DUPLICATE_ITEM_ID",
      "clause": [
        "P-14"
      ],
      "severity": "fail",
      "unit": "issue",
      "surfaces": [
        "json"
      ],
      "description": "Item ids must be unique within an issue and well formed ('<issue_date>-<nn>', two-digit sequence starting at 01). Duplicate or malformed ids make every downstream per-item check ambiguous.",
      "detector": {
        "kind": "unique_ids",
        "json_field": "items[].id",
        "id_pattern": "^\\d{4}-\\d{2}-\\d{2}-\\d{2}$",
        "sequence_from": 1
      },
      "message": "R-21 item id '{value}': duplicate or malformed item id - ids must be unique and shaped '<issue_date>-<nn>' starting at 01",
      "vectors": {
        "kind": "structural",
        "positive": [
          "ids ['2026-12-02-01','2026-12-02-01']",
          "ids ['2026-12-02-1']",
          "ids ['2026-12-02-02'] (sequence does not start at 01)"
        ],
        "negative": [
          "ids ['2026-12-02-01','2026-12-02-02','2026-12-02-03']"
        ]
      }
    },
    {
      "id": "R-22",
      "title": "SCHEMA_MISSING_FIELD",
      "clause": [
        "P-14"
      ],
      "severity": "fail",
      "unit": "issue",
      "surfaces": [
        "json"
      ],
      "description": "issue.json must conform to the contract in section 4. Fires on any missing required field or wrong type, so that the other checks can rely on the structure.",
      "detector": {
        "kind": "schema",
        "schema_ref": "section 4"
      },
      "message": "R-22 schema: {detail}",
      "vectors": {
        "kind": "structural",
        "positive": [
          "items[0].source missing",
          "items[0].commentary missing",
          "issue.issue_date missing",
          "schema_version missing"
        ],
        "negative": [
          "a fully populated issue object per section 4"
        ]
      }
    }
  ],
  "scope_exclusions": {
    "segment": [
      "md:footer",
      "html:disclosure_element",
      "json:issue.disclosure"
    ],
    "excluded_rules": [
      "R-02",
      "R-03",
      "R-04",
      "R-05",
      "R-11",
      "R-17",
      "R-19"
    ],
    "included_rules": [
      "R-01",
      "R-12",
      "R-13",
      "R-16"
    ]
  },
  "stoplists": {
    "suppress_first": [
      "the",
      "this",
      "that",
      "these",
      "those",
      "a",
      "an",
      "its",
      "their",
      "our",
      "european",
      "nordic",
      "national",
      "international",
      "global",
      "regional",
      "central",
      "northern",
      "southern",
      "eastern",
      "western",
      "united",
      "member",
      "joint",
      "federal",
      "executive",
      "general",
      "swedish",
      "norwegian",
      "danish",
      "finnish",
      "german",
      "dutch",
      "french",
      "italian",
      "spanish",
      "polish",
      "czech",
      "austrian",
      "belgian",
      "swiss",
      "chinese",
      "japanese",
      "korean",
      "american",
      "irish",
      "baltic",
      "atlantic",
      "arctic",
      "honourable",
      "annual",
      "weekly",
      "monthly",
      "quarterly",
      "new",
      "old",
      "north",
      "south",
      "east",
      "west",
      "great",
      "little",
      "smart",
      "tenders",
      "electronic",
      "official",
      "court",
      "council",
      "union",
      "state",
      "states",
      "republic",
      "kingdom",
      "city",
      "port",
      "lake",
      "mount",
      "saint",
      "st",
      "climate",
      "renewable",
      "circular",
      "carbon",
      "critical",
      "raw",
      "green",
      "clean",
      "industrial",
      "energy",
      "metal",
      "metals",
      "steel",
      "chemical",
      "chemicals",
      "plastic",
      "plastics",
      "composite",
      "composites",
      "mining",
      "mineral",
      "minerals",
      "battery",
      "batteries",
      "public",
      "private",
      "internal",
      "external",
      "market",
      "trade",
      "industry",
      "business",
      "material",
      "materials",
      "product",
      "products",
      "process",
      "processes",
      "safety",
      "quality",
      "environment",
      "environmental",
      "innovation",
      "research",
      "science",
      "technology",
      "investment",
      "capital",
      "growth",
      "europe",
      "nordics",
      "scandinavia"
    ],
    "suppress_second": [
      "norway",
      "sweden",
      "denmark",
      "finland",
      "iceland",
      "estonia",
      "germany",
      "netherlands",
      "belgium",
      "france",
      "italy",
      "spain",
      "poland",
      "china",
      "japan",
      "korea",
      "india",
      "brazil",
      "turkey",
      "europe",
      "eu",
      "eea",
      "gothenburg",
      "stockholm",
      "oslo",
      "copenhagen",
      "helsinki",
      "malmo",
      "bergen",
      "tampere",
      "espoo",
      "uppsala",
      "eskilstuna",
      "gavle",
      "boras",
      "aluminium",
      "aluminum",
      "copper",
      "zinc",
      "nickel",
      "titanium",
      "cobalt",
      "lithium",
      "silicon",
      "graphite",
      "cement",
      "glass",
      "timber",
      "wood",
      "pulp",
      "paper",
      "textile",
      "fibre",
      "fiber",
      "commission",
      "council",
      "union",
      "parliament",
      "agency",
      "authority",
      "board",
      "committee",
      "directorate",
      "ministry",
      "government",
      "states",
      "republic",
      "court",
      "justice",
      "bank",
      "fund",
      "programme",
      "program",
      "office",
      "register",
      "journal",
      "bulletin",
      "daily",
      "monitor",
      "portal",
      "institute",
      "association",
      "federation",
      "administration",
      "secretariat",
      "assembly",
      "tribunal",
      "ombudsman",
      "executive",
      "college",
      "summit",
      "regulation",
      "directive",
      "decision",
      "act",
      "law",
      "code",
      "standard",
      "standards",
      "report",
      "review",
      "brief",
      "briefing",
      "materials",
      "metals",
      "steel",
      "chemicals",
      "plastics",
      "composites",
      "industry",
      "industries",
      "manufacturing",
      "group",
      "holdings",
      "partners",
      "solutions",
      "systems",
      "technologies",
      "technology",
      "energy",
      "power",
      "works",
      "mills",
      "plant",
      "site",
      "division",
      "sector",
      "market",
      "trade",
      "economy",
      "policy",
      "data",
      "statistics",
      "trends",
      "outlook",
      "watch",
      "radar",
      "notice",
      "notices",
      "tender",
      "tenders",
      "award",
      "awards",
      "contract",
      "contracts",
      "framework",
      "agreement",
      "scheme",
      "programmes",
      "programs",
      "call",
      "calls",
      "directive",
      "annex",
      "annexes",
      "amendment",
      "amendment",
      "consultation",
      "enquiry",
      "inquiry",
      "applications",
      "application",
      "authorisation",
      "authorization",
      "restriction",
      "restrictions",
      "substance",
      "substances"
    ],
    "head_nouns": [
      "ab",
      "as",
      "asa",
      "oy",
      "oyj",
      "gmbh",
      "inc",
      "ltd",
      "plc",
      "ag",
      "bv",
      "nv",
      "a/s",
      "aps",
      "sa",
      "sas",
      "group",
      "holdings",
      "partners",
      "solutions",
      "systems",
      "technologies",
      "technology",
      "industries",
      "industry",
      "materials",
      "metals",
      "steel",
      "chemicals",
      "plastics",
      "composites",
      "mining",
      "energy",
      "power",
      "works",
      "mills",
      "plant",
      "daily",
      "journal",
      "bulletin",
      "register",
      "portal",
      "monitor",
      "review",
      "report",
      "briefing",
      "brief",
      "authority",
      "agency",
      "commission",
      "council",
      "committee",
      "board",
      "institute",
      "association",
      "federation",
      "ministry",
      "directorate",
      "union",
      "parliament",
      "court",
      "tribunal",
      "programme",
      "program",
      "fund",
      "bank",
      "office",
      "secretariat",
      "administration",
      "college",
      "summit",
      "standards",
      "standard"
    ],
    "person_cues": [
      "said",
      "says",
      "told",
      "tells",
      "stated",
      "wrote",
      "commented",
      "noted",
      "explained",
      "added",
      "appointed",
      "named",
      "hired",
      "resigned",
      "stepped down",
      "spokesperson",
      "spokesman",
      "spokeswoman",
      "ceo",
      "cfo",
      "cto",
      "coo",
      "chairman",
      "chairwoman",
      "chairperson",
      "president",
      "vice president",
      "minister",
      "commissioner",
      "director",
      "head of",
      "chief",
      "manager",
      "professor",
      "researcher",
      "analyst",
      "lawyer",
      "attorney",
      "judge",
      "ambassador",
      "founder",
      "co-founder",
      "scientist",
      "engineer",
      "according to",
      "in an interview",
      "in a statement",
      "announced",
      "confirmed",
      "declined to comment"
    ]
  },
  "lexicons": {
    "comparison": [
      "compared with",
      "compared to",
      "better than",
      "worse than",
      "cheaper than",
      "more expensive than",
      "more durable than",
      "more efficient than",
      "more reliable than",
      "outperforms",
      "outperform",
      "outperformed",
      "outperforming",
      "underperforms",
      "underperform",
      "underperformed",
      "superior to",
      "preferred over",
      "head-to-head",
      "versus",
      "vs.",
      "which is better",
      "the better option",
      "the better choice",
      "the better material",
      "the better supplier",
      "the better system"
    ],
    "ranking": [
      "ranked",
      "ranks",
      "rank",
      "ranking",
      "number one",
      "no. 1",
      "no 1",
      "#1",
      "top tier",
      "top-tier",
      "top ranked",
      "top choice",
      "top pick",
      "top supplier",
      "top player",
      "market leader",
      "market-leader",
      "winner",
      "award-winning",
      "award winning",
      "first choice",
      "second only to"
    ],
    "endorsement": [
      "we recommend",
      "i recommend",
      "highly recommend",
      "our recommendation",
      "endorses",
      "endorse",
      "endorsed",
      "worth buying",
      "worth considering",
      "worth investing in",
      "worth pursuing",
      "must-have",
      "must have",
      "go-to supplier",
      "go-to partner",
      "go-to material",
      "go-to solution",
      "should choose",
      "should select",
      "should buy",
      "should switch to",
      "should specify",
      "ought to choose",
      "tried and tested",
      "proven track record",
      "proven solution",
      "proven technology"
    ],
    "superlative": [
      "world-class",
      "world class",
      "state-of-the-art",
      "state of the art",
      "cutting-edge",
      "cutting edge",
      "industry-leading",
      "industry leading",
      "market-leading",
      "market leading",
      "premier",
      "premium",
      "ultimate",
      "unrivalled",
      "unrivaled",
      "unmatched",
      "unparalleled",
      "unsurpassed",
      "excellent",
      "outstanding",
      "best",
      "greatest",
      "fastest",
      "largest",
      "biggest",
      "strongest",
      "most advanced",
      "most efficient",
      "most reliable",
      "most capable",
      "gold standard",
      "next-generation",
      "next generation",
      "only supplier",
      "highest quality",
      "highest performance"
    ],
    "evaluative_frame": [
      "well-positioned",
      "well positioned",
      "strong position",
      "struggling",
      "under pressure",
      "dominant",
      "lagging",
      "credible",
      "reputable",
      "solid track record",
      "weak offering",
      "aggressive pricing",
      "cost-competitive",
      "trusted partner",
      "respected",
      "ahead of the pack",
      "behind the curve",
      "in pole position"
    ],
    "hype": [
      "revolutionary",
      "revolutionise",
      "revolutionize",
      "game-changing",
      "game changing",
      "game changer",
      "groundbreaking",
      "breakthrough",
      "disruptive",
      "skyrocketing",
      "skyrocketed",
      "skyrocket",
      "soaring",
      "soared",
      "booming",
      "boomed",
      "explosive",
      "massive",
      "huge",
      "exciting",
      "remarkable",
      "unprecedented",
      "paradigm shift",
      "transformative",
      "future-proof",
      "future proof",
      "seamless",
      "seamlessly"
    ],
    "rumour": [
      "reportedly",
      "rumour",
      "rumours",
      "rumored",
      "rumoured",
      "allegedly",
      "unconfirmed",
      "sources say",
      "sources said",
      "sources close to",
      "people familiar with",
      "industry insiders",
      "industry insider",
      "it is understood",
      "understood to be",
      "we understand",
      "we hear",
      "is believed to",
      "are believed to",
      "expected to be announced"
    ]
  },
  "aggregator_hosts": [
    "linkedin.com",
    "x.com",
    "twitter.com",
    "t.co",
    "facebook.com",
    "instagram.com",
    "reddit.com",
    "medium.com",
    "substack.com",
    "quora.com",
    "pinterest.com",
    "tiktok.com",
    "youtube.com",
    "youtu.be",
    "t.me",
    "news.ycombinator.com",
    "wikipedia.org",
    "wikimedia.org",
    "prnewswire.com",
    "globenewswire.com",
    "businesswire.com",
    "newsfilecorp.com",
    "accesswire.com",
    "mynewsdesk.com",
    "cision.com",
    "pressreleasepoint.com",
    "openpr.com",
    "einpresswire.com"
  ]
}
```

## 7. Clause to rule matrix

Bidirectional with policy section 11. Every prohibition has at least one rule,
and every rule exists for a prohibition.

| clause | policy subject | rules |
|--------|----------------|-------|
| P-1 | No named individuals | R-01 (fail) |
| P-2 | No comparisons, rankings, which is better | R-02 (fail) |
| P-3 | No endorsements | R-03 (fail) |
| P-4 | Company names only for specific public facts | R-04 (fail) |
| P-5 | No superlatives on companies or products | R-05 (fail) |
| P-6 | Every item cites a primary source URL | R-06 (fail), R-09 (fail) |
| P-7 | Retrieval date required, valid, current | R-07 (fail), R-08 (fail), R-20 (warn) |
| P-8 | Standing disclosure, verbatim | R-12 (fail), R-13 (fail), R-16 (fail) |
| P-9 | No rumour, unsourced claims, aggregator-only sourcing | R-10 (fail), R-11 (fail) |
| P-10 | Every statement traceable to the cited URL | R-19 (warn) |
| P-11 | Tone: decision-maker register, no hype | R-17 (warn) |
| P-12 | ~150 words per item | R-18 (warn) |
| P-13 | Sponsorship labelled, never inside an item | R-14 (fail) |
| P-14 | Six-bucket taxonomy, exactly one per item | R-15 (fail), R-16 (fail), R-21 (fail), R-22 (fail) |

Rules not tied to a single prohibition but required for the checks to be
well defined: R-16 (artefact parity) supports P-8/P-14, R-21 (unique ids) and
R-22 (schema) support P-14; all three are listed under their clauses above.

## 8. Output format, ordering and exit semantics

### 8.1 Violation line (stderr)

```
<rule_id> <severity> <location> <message>
```

Fields separated by single spaces. Consumers parse with `line.split(' ', 3)`
because the message may contain spaces.

`location` grammar: `<basename>:<segment>@<offset>`

- `<basename>` is the artefact file name (`issue.md`, `issue.html`, `issue.json`).
- `<segment>` is one of `doc`, `lead`, `footer`, `meta`, `issue`, `item:<item id>`.
- `<offset>` is the 0-based character index of the first character of the match
  in the normalised artefact text; `0` for JSON and issue-level findings.

Example:

```
R-01 fail issue.md:item:2026-12-02-02@1843 named individual 'Dr Ingrid Almgren' in item 2026-12-02-02 - no person may be named anywhere in the issue
SUMMARY fail=1 warn=0 artefacts=3 rules=22 exit=1
```

### 8.2 Message rendering

Placeholders and their values:

| placeholder | value |
|-------------|-------|
| `{match}` | the matched text, single-quoted in the template |
| `{item_id}` | the item id, or the string `issue` for issue-level findings |
| `{value}` | the offending field value, quoted by the template |
| `{file}` | the artefact basename |
| `{detail}` | short context (missing id, issue date, JSON path) |
| `{location_context}` | `item <id>`, `the lead`, `the footer`, `the document`, or `the issue metadata` |

Rendering rules: replace newlines and tabs with a single space; truncate
`{match}` and `{value}` to 60 characters and append `...` when truncated; never
emit a trailing space; the message never contains a newline. Messages are
English and end without a full stop, matching the templates exactly.

### 8.3 Ordering and de-duplication

Sort by `rule_id` ascending, then artefact order `issue.json` < `issue.md` <
`issue.html`, then `offset` ascending. Iteration order of internal dicts must not
affect output.

Within one artefact, report an identical finding once: same `rule_id`, same item
segment, same folded (lower-cased) match text. Across artefacts, never
de-duplicate: the same sentence in Markdown and HTML is two findings, because it
is two renderings a reader could receive.

### 8.4 Summary and exit code

After the violation lines, always print exactly one summary line to stderr:

```
SUMMARY fail=<n> warn=<n> artefacts=<n> rules=<n> exit=<0|1>
```

- `<n>` counts are violations, not rules.
- `rules` is the number of rules evaluated (22 for version 1.0).
- `exit` mirrors the process exit code.
- Exit `1` if and only if `fail > 0`. `warn` never changes the exit code.
- With `--json`, stdout carries a JSON array of objects with keys `rule_id`,
  `severity`, `file`, `segment`, `offset`, `message`, in the same order.

## 9. Conformance fixtures and acceptance tests

Build the clean fixture first (a complete, valid issue), then apply **exactly
one** seeded change per dirty fixture. Because the rules are independent, each
dirty fixture must produce exactly the rule named - if a second rule fires, the
seeded change is wrong or the lexicons overlap (a spec bug to report, not to
patch by weakening the rule).

| fixture | rule | seeded violation | expected |
|---------|------|------------------|----------|
| F-00 | - | none: the clean issue | exit 0, no violations |
| F-01 | R-01 | Insert 'Dr Ingrid Almgren said the deadline stands.' into the commentary of item 01, in all three artefacts. | exit 1, rule named |
| F-02 | R-02 | Replace one commentary sentence with 'The new line outperforms the older process on yield.' | exit 1, rule named |
| F-03 | R-03 | Replace one commentary sentence with 'We recommend the low-carbon grade for structural use.' | exit 1, rule named |
| F-04 | R-04 | Replace one commentary sentence with 'Acme AB is well-positioned for the new threshold.' | exit 1, rule named |
| F-05 | R-05 | Replace one commentary sentence with 'The plant is the largest in the Nordic region.' | exit 1, rule named |
| F-06 | R-06 | Delete the 'Source: ...' line from item 02 in all three artefacts; remove items[1].source.url. | exit 1, rule named |
| F-07 | R-07 | Delete ' (retrieved YYYY-MM-DD)' from item 03's citation line; set retrieved_date to null. | exit 1, rule named |
| F-08 | R-08 | Change item 03's citation to 'Source: <url> (retrieved 30 November 2026)'. | exit 1, rule named |
| F-09 | R-09 | Change item 04's URL to 'https://bit.ly/3xYzAbC' in all three artefacts. | exit 1, rule named |
| F-10 | R-10 | Point item 05's only source at 'https://www.linkedin.com/posts/acme_capacity-123'. | exit 1, rule named |
| F-11 | R-11 | Replace one commentary sentence with 'The plant will reportedly close in 2027.' | exit 1, rule named |
| F-12 | R-12 | Delete the footer disclosure paragraph from md and html; set issue.disclosure to ''. | exit 1, rule named |
| F-13 | R-13 | In the disclosure block only, change 'Gothenburg - an industry role' to 'Gothenburg, an industry role'. | exit 1, rule named |
| F-14 | R-14 | Set issue.sponsor to 'Acme AB' without adding a 'Sponsored: Acme AB' block. | exit 1, rule named |
| F-15 | R-15 | Set items[0].bucket to 'MARKET'. | exit 1, rule named |
| F-16 | R-16 | Remove item 06's block from issue.html only. | exit 1, rule named |
| F-17 | R-21 | Set items[2].id to the same value as items[1].id. | exit 1, rule named |
| F-18 | R-22 | Delete the 'source' object from items[0]. | exit 1, rule named |
| F-19 | R-17 | Replace one commentary sentence with 'The funding is a game-changing moment for the region.' | exit 0, warn printed |
| F-20 | R-18 | Cut item 01's commentary to 90 words. | exit 0, warn printed |
| F-21 | R-19 | Change a number in item 01's commentary (e.g. 40 % to 55 %) so it is absent from the source excerpt. | exit 0, warn printed |
| F-22 | R-20 | Set items[0].source.retrieved_date to a date 30 days before issue_date. | exit 0, warn printed |

Acceptance tests the implementation must pass:

1. **Clean run.** F-00 exits `0` with an empty violation list and the summary
   line `SUMMARY fail=0 warn=0 artefacts=3 rules=22 exit=0`.
2. **One rule per fixture.** Each F-01..F-18 exits `1` and the violation list
   contains **only** the named rule id.
3. **Warnings do not block.** Each F-19..F-22 exits `0` and prints the named
   warning.
4. **No false positive on a factual company sentence.** The clean fixture
   includes `Acme AB reported a 40 % capacity increase at its Gavle plant, per
   its 2026-02-03 statement.` and it must not trigger R-04 or R-05. A second
   vector uses the Swedish spelling `Gävle`; a non-ASCII place name must not
   confuse the company detector.
5. **Both surfaces.** Duplicating a seeded violation into `issue.html` only
   (leaving Markdown and JSON clean) still exits `1`, with the HTML location.
6. **Determinism.** Two runs on the same inputs produce byte-identical stderr;
   no network access occurs (run with sockets disabled to prove it).
7. **The disclosure is lexically clean.** Run the R-02, R-03, R-04, R-05, R-11
   and R-17 detectors over the canonical paragraph: all must be silent. The
   scope exclusion in section 3.7 must never be the only reason the footer
   passes.
8. **No second copy of the disclosure.** Grep the source tree for the first
   eight words of the paragraph: the only hit is `docs/editorial-policy.md`.

The vectors in the registry (section 6) are a second, finer-grained suite: for
each prose rule, every `positive` entry must fire and every `negative` entry must
not. A smoke test that iterates the registry is cheap and catches lexicon
regressions immediately.

## 10. Adding or amending a rule (one place, then two mirrors)

There is exactly one code location: the `RULES` table in `nmb/lint_rules.py`,
transcribed from section 6. Adding a rule:

1. Pick the next free id; ids are append-only and never reused.
2. Write the entry in `nmb/lint_rules.py` with every field from section 6.
3. Add the same entry to this document's registry block, and a row in section 5.
4. Add at least two `positive` vectors and two `negative` vectors, including one
   negative that is realistic prose from this domain - the false-positive case
   is the one that matters.
5. If the rule is `fail`, add a fixture row in section 9 and confirm the seeded
   change does not fire any other rule.
6. If the rule introduces a prohibition, add a `P-` clause to the policy and the
   matrix in section 7 in the same change.
7. Run the conformance tests. `tests/test_spec_conformance.py` asserts that
   section 6 and `nmb/lint_rules.py` are identical (ids, severities, messages,
   patterns, vectors) - it is the guard against the two copies drifting.

A rule is never amended by weakening a detection method to make a real issue
pass. The policy is amended first, deliberately, and the rule follows.

## 11. Known limits (read before trusting a green run)

- **The lint cannot judge truth.** It verifies that a citation exists and that
  numbers appear in the excerpt. Whether the source says what the commentary
  says is the editor's check (policy section 9).
- **The person detector is a heuristic.** It combines a title-prefix detector, an
  initials detector and a capitalised-pair detector with stoplists. It is
  deliberately fail-closed; a hit on an unusual organisation name costs one
  review cycle. The writer's defence is simple: never name a person.
- **Company detection needs a legal suffix or a gazetteer entry.** A company
  named in prose without `AB`/`Oy`/`GmbH`/etc. can escape R-04. Add recurring
  names to the `companies` config list; human review remains the backstop.
- **HTML handling is tag-stripping, not a DOM.** Content hidden in an attribute
  (`alt`, `title`, `aria-label`) is invisible to the lint. The render contract
  (policy section 8.2) forbids putting editorial content in attributes.
- **The lexicons are closed sets.** Novel marketing vocabulary escapes; the sets
  are extended by amendment (section 10), not by cleverness.
- **Only English is linted.** Text pasted in another language will mostly pass;
  the language requirement is enforced by review.

## 12. Config defaults

`lint.config.json` is optional. When absent, these built-ins apply. The
`aggregator_hosts` and `companies` lists may be extended by the file; they are
never shortened at runtime, so a config cannot silently disable a rule.

```json
{
  "policy_path": "docs/editorial-policy.md",
  "commentary_min_words": 120,
  "commentary_max_words": 180,
  "stale_days": 14,
  "sponsor_marker": "Sponsored",
  "disclosure_char_count": 466,
  "disclosure_word_count": 76,
  "companies": [],
  "aggregator_hosts": [
    "linkedin.com",
    "x.com",
    "twitter.com",
    "t.co",
    "facebook.com",
    "instagram.com",
    "reddit.com",
    "medium.com",
    "substack.com",
    "quora.com",
    "pinterest.com",
    "tiktok.com",
    "youtube.com",
    "youtu.be",
    "t.me",
    "news.ycombinator.com",
    "wikipedia.org",
    "wikimedia.org",
    "prnewswire.com",
    "globenewswire.com",
    "businesswire.com",
    "newsfilecorp.com",
    "accesswire.com",
    "mynewsdesk.com",
    "cision.com",
    "pressreleasepoint.com",
    "openpr.com",
    "einpresswire.com"
  ]
}
```

End of specification. Version 1.0.

