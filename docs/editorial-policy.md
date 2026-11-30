# Editorial Policy - Nordic Materials Brief

**Version:** 1.0
**Status:** normative. This file and `docs/lint-rules.md` are the only editorial
specifications. Where this document and the lint disagree, this document wins and
the lint is a bug.
**Applies to:** every issue of the briefing, in every artefact (`issue.md`,
`issue.html`, `issue.json`), including titles, subject lines, lead text, item
commentary, citation lines and footer.

---

## 0. How to read this document

- Prohibitions are numbered **P-1 ... P-14**. Each carries an `Enforced by:` line
  naming the lint rule ids in `docs/lint-rules.md`. Every prohibition has at least
  one rule id; no rule id exists without a prohibition behind it (see the
  bidirectional matrix in `docs/lint-rules.md` section 7).
- MUST / MUST NOT / NEVER are absolute. There is no "unless it is important".
- Page references in brackets (e.g. `[P-1]`) are stable anchors; do not renumber
  clauses, append new ones as P-15, P-16, ...
- Amending this document without amending `docs/lint-rules.md` in the same change
  is a defect (section 10).

---

## 1. What the briefing is, and for whom

Nordic Materials Brief is a weekly, English-language, email-only briefing that
reports **sector-level signals** for decision-makers in materials and
manufacturing: procurement, R&D, plant and commercial managers at material
suppliers, manufacturers, converters and engineering consultancies in Sweden,
Norway, Denmark and Finland.

It is a *signal log*, not a news outlet and not an analyst house. It answers one
question per item: "what changed in the operating environment this week, and what
would a manager do differently because of it?"

Consequences that shape everything below:

- The unit of publication is a **verifiable public fact**, not a story.
- The publication has **no view** on which company, product, material or supplier
  is better. It has a view only on what the rules now require and what the dates
  are.
- The publisher has a **commercial and employment stake in the sector** it covers.
  The conflict-of-interest rules in section 4 and the standing disclosure in
  section 5 exist because of that stake, and they are not negotiable.

---

## 2. Item taxonomy [P-14]

Every item is tagged with exactly one of the six buckets below. The bucket id is
the value of `items[].bucket` in `issue.json` and MUST be one of the six
uppercase tokens. A candidate that fits none of the six is not published, however
interesting it is.

Selection rubric: if an item fits two buckets, choose the bucket that describes
*the event*, not the consequence (a merger decision is `STRUCT`, even if it will
change capacity; a funding award is `FUND`, even if it buys a furnace).

| Id | Bucket | One-line definition | Example source types (3) |
|----|--------|--------------------|--------------------------|
| `REG` | EU and national materials regulation | A binding or proposed legal instrument, delegated act, restriction, authorisation or official list update that changes what materials may be placed on the market or what must be reported about them. Scope: REACH/SVHC, RoHS, ELV, CBAM, ESPR. | (1) EUR-Lex Official Journal texts and Commission delegated/implementing acts; (2) ECHA register updates and SVHC candidate-list decisions; (3) national competent-authority notices (Swedish Chemicals Agency, Norwegian Environment Agency, Danish EPA, Finnish Tukes). |
| `PROC` | Public procurement of materials and services | A published tender, framework agreement, contract award or procurement-policy change that a materials supplier or buyer could bid for, supply, or be excluded by. | (1) TED (Tenders Electronic Daily) notices; (2) national notice portals (Doffin for Norway, Hilma for Finland, Udbud for Denmark, Swedish municipal and county portals); (3) the contracting authority's own published procurement documents or award notice. |
| `CAPEX` | Capacity and investment decisions | A firm decision - taken, filed or permitted - to build, expand, convert, mothball or close production capacity, or a capital commitment attached to one. | (1) Company press releases and investor disclosures on the company's own domain; (2) environmental-permit and planning applications held by the permitting authority; (3) national business-register filings (Bolagsverket, Bronnoysundregistrene, CVR, PRH). |
| `FUND` | Funding programmes | A call, award, eligibility change or budget decision in a public or EU programme that funds materials, process or manufacturing investment. | (1) EU programme call pages and award lists (Horizon Europe, Innovation Fund, CINEA); (2) national innovation-agency announcements (Vinnova, Innovation Norway, Innovation Fund Denmark, Business Finland); (3) the programme's own legal basis or work programme on EUR-Lex. |
| `STD` | Standards revisions | A published, amended, withdrawn or newly balloted standard, technical specification or test method that changes conformity, testing or documentation practice. | (1) CEN/CENELEC and ISO/IEC catalogue entries and work-programme items; (2) national standards-body publications (SIS, Standard Norge, Dansk Standard, SESKO); (3) the standards body's own consultation or enquiry announcement. |
| `STRUCT` | Market-structure shifts | A change in who owns, controls or supplies what: mergers and acquisitions with a competition decision, divestments, insolvencies, plant closures, consolidation, or official trade and capacity statistics that show the change. | (1) Competition-authority decisions (European Commission DG COMP, Konkurrensverket, Konkurransetilsynet, Konkurrence- og Forbrugerstyrelsen, Finnish Competition and Consumer Authority); (2) official insolvency and register notices; (3) statistics-office releases (SCB, SSB, Statistics Denmark, Statistics Finland, Eurostat/Comext). |

**Enforced by:** R-15 (bucket must be one of the six ids), R-22 (field present).

---

## 3. Sourcing [P-6, P-7, P-9, P-10]

### 3.1 What counts as a primary source

A **primary source** is the body that produced or is legally responsible for
publishing the fact, publishing it on its own channel:

- a regulator, ministry, court, competition authority or EU institution (EUR-Lex,
  ECHA, TED, an agency's own site);
- a procurement portal publishing the notice as filed by the contracting
  authority;
- a standards body publishing its own catalogue entry, work item or enquiry;
- a statistics office publishing its own release;
- the company itself, for facts about the company: its own press release, annual
  report, investor disclosure or regulatory filing.

A **secondary source** (a newspaper, trade magazine, newsletter, analyst note,
LinkedIn post, press-release wire, Wikipedia, or any AI-generated summary) is
never sufficient on its own. It may be used only to *find* a primary source,
which is then cited.

### 3.2 Citation requirement [P-6]

**Every item MUST carry exactly one primary source URL, plus a retrieval date.**
The URL is rendered as visible text in `issue.md` and `issue.html`, and stored as
`items[].source.url` in `issue.json`.

The only permitted citation line format, byte for byte:

```
Source: <url> (retrieved YYYY-MM-DD)
```

- `Source: ` - capital S, colon, single space.
- `<url>` - the full URL including scheme, no shortening, no redirect wrapper, no
  `www.` removal, no tracking parameters, no trailing punctuation.
- ` (retrieved YYYY-MM-DD)` - leading space, lower-case `retrieved`, ISO 8601
  calendar date, closing parenthesis, nothing after it on the line.

The line appears once per item, immediately after the item's commentary, on its
own line. In HTML the URL text inside the anchor MUST equal the URL exactly.

### 3.3 Retrieval date [P-7]

The retrieval date is **the UTC calendar date on which the URL was actually
fetched and its content checked**. It is not the publication date of the source,
and not the issue date.

- Format: `YYYY-MM-DD` (ISO 8601), in `issue.json` as `items[].source.retrieved_date`.
- It MUST be a real calendar date.
- It MUST NOT be later than `issue.issue_date`.
- It SHOULD be within 14 days before `issue.issue_date`, because the briefing
  asserts what the page says *now*.
- If the page has changed since an earlier retrieval, re-retrieve and update the
  date; never carry a stale date forward.

`items[].source.published_date` (the date the source itself published) is
optional and may be `null`; it is never a substitute for the retrieval date.

### 3.4 Forbidden sourcing [P-9]

The following are prohibited, in any artefact:

1. **Rumour and speculation.** No unattributed reports, no "reportedly",
   "allegedly", "understood to be", "sources close to", "people familiar with",
   "industry insiders say", no forecast presented as fact, no "expected to be
   announced".
2. **Unsourced claims.** No sentence that is not supported by the cited URL.
3. **Aggregator-only sourcing.** No item whose only source is a social network,
   user-generated or wiki page, press-release distribution wire, or news
   aggregator. (A wire copy may be cited *alongside* the primary source; it may
   never be the only source.)
4. **Paywalled or removed sources presented as verified.** If the cited page
   cannot be read in full without a subscription, or 404s at retrieval time, the
   item is not published.
5. **Invented or reconstructed facts.** No filling of gaps from memory, from
   another item in the same issue, or from plausibility.

If the only available source fails these tests, **the item is dropped**. Drop it
silently; do not publish a weaker version and do not mention what could not be
verified.

**Enforced by:** R-11 (rumour lexicon), R-10 (aggregator-only), R-06 (missing
URL), R-09 (malformed URL), R-07/R-08 (missing/invalid retrieval date).

### 3.5 Traceability [P-10]

Every statement in an item MUST be traceable to the cited URL as it read at the
retrieval date.

- **No added causality.** If the source says "the plant will close", you may not
  write "because demand fell" unless the source says so.
- **No added quantification.** Every number in the commentary must appear in the
  source, or in the item's `source.excerpt`. Do not compute, annualise, or
  convert figures.
- **No added intent.** Do not attribute motives ("to cut costs", "in a bid to")
  unless quoted from the source.
- **No cross-item inference.** Do not merge facts from two sources into one claim.
- **Quotation does not exempt text from any rule in this document.** If the
  source itself uses a superlative, do not quote it; state the number instead.

**Enforced by:** R-19 (numeric traceability, warn), R-11, R-06, R-07. The
non-numeric parts of this clause are enforced by human review (section 9); the
lint is a floor, not a ceiling.

---

## 4. Conflict of interest [P-1, P-2, P-3, P-4, P-5]

The publisher is employed in the industry the briefing covers. These rules exist
so that no reader can reasonably ask whether coverage was bought, traded, or
shaded toward an employer, a supplier, or a competitor.

They are written as prohibitions that can be tested against text, because the
lint tests text.

### 4.1 No named individuals [P-1]

**No person may be named anywhere in the issue.** This covers the whole artefact
set: title, subject line, lead, item titles, commentary, citation lines, footer,
and any quoted material.

- Do not name the source's author, the spokesperson, the minister, the
  commissioner, the CEO, the analyst, or the owner.
- Attribute to the **organisation and the act**, not the person: "ECHA added two
  substances to the candidate list", not "X's director said ECHA added ...".
- Do not name people even in a neutral or factual frame. There is no exception
  for publicly available names, for "just a citation", or for the owner.

**Enforced by:** R-01 (fail).

### 4.2 No comparisons, rankings or "which is better" [P-2]

Prohibited: comparing companies, products, materials, processes, bids or
countries; any ranking or ordering by quality; any head-to-head or versus
framing; any implicit winner.

Banned shapes: "compared with", "better than", "worse than", "cheaper than",
"outperforms", "underperforms", "superior to", "preferred over", "versus", "vs.",
"head-to-head", "ranked", "number one", "No. 1", "top tier", "market leader",
"winner", "award-winning", "first choice".

Note "award-winning" and "winner" are banned even though they may be a public
fact, because the frame is evaluative. If winning a contract matters, report the
contract: "Acme AB was awarded the 40 MSEK frame agreement, per the award notice
of 2026-11-24."

### 4.3 No endorsements [P-3]

Prohibited: recommending, endorsing, urging adoption, "worth buying",
"must-have", "go-to", "tried and tested", "proven track record", or any sentence
that tells the reader which option to pick.

The briefing reports what the rules require. It does not tell anyone what to buy.
If a regulation effectively narrows the compliant options, say that, with the
citation: "From 2027-01-01 the restriction applies to articles containing more
than 0.1 % of the substance, per Commission Regulation (EU) 2026/1234."

### 4.4 Company names [P-4]

A company name MAY appear **only** when reporting a specific public fact about
that company, anchored to the cited source.

- Permitted: "Company X reported a 40 % capacity increase at its Gavle plant, per
  its statement of 2026-02-03." (Specific, sourced, no judgement.)
- Permitted: "The Commission cleared the acquisition of Company Y by Company Z
  without conditions, per the decision of 2026-11-20."
- Forbidden: any sentence in which the company is the subject of a judgement,
  characterisation, prediction of success, or comparative claim.
- Forbidden: naming a company in a headline for prominence when the item is
  really about a rule.

**The rewrite test:** remove the company name. If what remains is a judgement
rather than a fact, the sentence is prohibited. Rewrite until it states only what
the source states, with a number or a date where a quality would otherwise go.

**Enforced by:** R-04 (evaluative frame around a company name, fail), with
R-02/R-03/R-05 catching the specific shapes.

### 4.5 No superlatives [P-5]

No superlative may be applied to a company, a product, a material, a process or
the publisher's own coverage, anywhere in the issue. This applies even when the
superlative is factually true and even when the source uses it.

Banned: world-class, state-of-the-art, cutting-edge, industry-leading,
market-leading, premier, premium, ultimate, unrivalled, unmatched, unparalleled,
unsurpassed, excellent, outstanding, best, greatest, fastest, largest, biggest,
strongest, most advanced/efficient/reliable, gold standard, next-generation,
only supplier.

**The replacement is always a number:** "the largest Nordic producer" becomes
"capacity of 120,000 t/yr, per the company's 2026-11-12 statement". If no number
exists in the source, the claim is not published.

**Enforced by:** R-05 (fail).

### 4.6 Items that touch the publisher's employer

If an item concerns the publisher's employer, its parent, or a company the
publisher is known to hold a commercial relationship with, the item MUST be
reported on public facts only, with the primary source, and MUST be flagged to
the human reviewer in the review pass (section 9). The reviewer decides whether
it runs. There is no rule under which such an item gets softer treatment, and no
rule under which it gets harder treatment; it gets the same text as any other
item, and a second pair of eyes.

**Enforced by:** R-04, R-05, plus human review.

---

## 5. Standing disclosure [P-8]

The disclosure paragraph below is **required boilerplate**. It MUST appear in
every issue, in every artefact, byte-identically.

Rules:

1. It is the **final paragraph** of `issue.md` and `issue.html`: after the last
   item, separated from it by a horizontal rule (Markdown) or a bordered block
   (HTML).
2. It is **one paragraph, one line of source text** - no hard line breaks, no
   `<br>`, no Markdown emphasis, no links, no headings, no label, no bullet, no
   inline markup inside it.
3. It is **ASCII only**. Do not substitute typographic dashes, curly quotes or
   non-breaking spaces. Any such substitution is a lint failure, because it
   breaks byte-identity between the Markdown and the HTML rendering.
4. It MUST NOT be edited, shortened, reordered, re-wrapped, translated, or
   merged with another sentence. Re-styling its container (font size, colour,
   padding) is permitted; changing its text is not.
5. It is excluded from the comparison, ranking, endorsement, superlative, rumour,
   tone and numeric-traceability checks by rule scope, because it necessarily
   names the employer; the exact exclusion list is `docs/lint-rules.md` section
   3.7. It is **not** excluded from R-01 (no named individuals): the disclosure
   must never contain a person's name.
6. The canonical text lives **only** here, between the two markers below. The
   lint extracts it from this file at build time. Never copy it into code as a
   second literal.

<!-- BEGIN DISCLOSURE -->
This briefing is published by an editor who is employed as VP of Testing at Smart High Tech AB in Gothenburg - an industry role, not a journalistic one. Companies, suppliers and organisations named here may be current or prospective counterparts of that editor or of his employer. Sponsored placements, where present, are labelled as sponsorship and never appear inside a news item. Commentary is drafted with AI assistance and reviewed by the editor before sending.
<!-- END DISCLOSURE -->

Extraction contract (normative, for the lint and for any test): the canonical
string is the text between the two HTML-comment marker lines above, with the
marker lines excluded, leading and trailing whitespace stripped, containing no
newline. It is **466 characters** long and **76 words** long. A test SHOULD assert
both counts, which catches accidental edits that leave the paragraph plausible.

**Enforced by:** R-12 (missing, fail), R-13 (altered, fail).

---

## 6. Tone and length [P-11, P-12]

### 6.1 Length [P-12]

**~150 words of commentary per item.** Target 150; the lint flags outside
120-180. The word count excludes the item title and the citation line.

Why a band and not a number: 120 words cannot carry "what happened / why it
matters / what to watch"; 180 words is where a manager stops reading on a phone.

### 6.2 Register [P-11]

Write for a **decision-maker who has 90 seconds and a budget**: a procurement
manager, an R&D lead, a plant manager, a commercial manager. Assume domain
literacy and no patience for atmosphere.

Required structure, in this order, as 2-3 short paragraphs:

1. **What happened** - the fact, with the date and the instrument number where
   one exists. Sentence one is the fact, not a wind-up.
2. **Why it matters** - the concrete operational consequence: a deadline, a
   filing obligation, a bid window, a threshold, a quantity. If there is no
   consequence, the item does not belong in the issue.
3. **What to watch** - the next dated event, if the source supports one. If it
   does not, omit this part rather than speculate.

Style constraints:

- English, British spelling (`programme`, `organisation`, `tonne`), except in
  proper nouns and official titles, which are reproduced as published.
- Present tense for what the rules require now; past tense for what happened.
- Sentences under 25 words on average; no sentence over 40.
- No hype: no exclamation marks, no rhetorical questions, no "exciting",
  "revolutionary", "game-changing", "unprecedented", "soaring", "booming".
- No editorial "we"; no first person except inside the disclosure.
- No adjectives that carry judgement about a company or product (section 4.5).
- Attribute inside the text: "per the Commission's delegated act of 2026-11-19",
  not only in the citation line.

**Enforced by:** R-17 (hype lexicon, warn), R-18 (length band, warn). Register
beyond that is a human-review judgement (section 9).

---

## 7. Sponsorship [P-13]

The commercial model allows at most **one sponsorship slot per issue**. It is
governed by these rules:

1. The slot is clearly labelled, in the issue, with the string `Sponsored` and the
   sponsor's name, in its own block, outside every item.
2. A sponsor name MUST NOT appear inside an editorial item, in a title, in the
   lead, or in the disclosure.
3. A sponsor gets no sight of editorial copy, no approval right, no topic
   selection, and no veto. Sponsorship buys placement, never coverage.
4. If `issue.sponsor` is `null`, the string `Sponsored` MUST NOT appear in the
   issue.
5. Sponsored copy is not subject to the lexicon rules (it is advertising, clearly
   labelled) but MUST NOT be presented as an item, and MUST NOT contain a named
   individual.

**Enforced by:** R-14 (sponsor mislabelled or leaking into an item, fail).

---

## 8. Output contract

The renderer emits exactly three artefacts per issue, from one in-memory model.
The normative data schema for `issue.json` is `docs/lint-rules.md` section 4;
this section fixes the human-visible shape that the lint also parses.

### 8.1 `issue.md`

```markdown
# Nordic Materials Brief - 2026-12-02

Issue 1 - 6 items - compiled from public sources

## 01. <item title>

<commentary, 2-3 paragraphs, 120-180 words>

Source: https://example.org/notice/123 (retrieved 2026-11-30)

## 02. <item title>

...

---

<canonical disclosure paragraph, one line>
```

Constraints: the H1 is `# Nordic Materials Brief - <issue_date>`, ASCII hyphen.
Item headings are exactly `## <nn>. <title>` where `<nn>` is the two-digit item
number, zero-padded, matching the item id suffix. The disclosure is the final
paragraph, preceded by a line containing only `---`. Nothing follows the
disclosure.

### 8.2 `issue.html`

Plain HTML email, no external resources.

- `<!DOCTYPE html>`, `<html lang="en">`, `<meta charset="utf-8">`.
- Table-based layout only: `role="presentation"` tables, `cellpadding="0"`
  `cellspacing="0"` `border="0"`. No flexbox, no grid, no `<style>` block, no
  external stylesheet, no JavaScript, no web fonts.
- Outer table `width="100%"`; inner container `width="600"` and
  `style="width:600px;max-width:600px"`. All styling inline.
- Each item is one container element (`<td>` recommended) carrying
  `data-item-id="<item id>"`. Exactly one element per item carries that
  attribute; the id matches `issue.json` exactly.
- The citation line is `<p style="...">Source: <a href="URL">URL</a>
  (retrieved YYYY-MM-DD)</p>` with the anchor text equal to the URL.
- The disclosure is a single `<p>` element inside an element carrying
  `data-disclosure="true"`, containing the canonical text and nothing else. No
  `<br>`, no entities, no markup inside it.
- Optional: a sponsor block before the first item. No images anywhere else; a
  sponsor logo, if used, is inline and alt-texted.

### 8.3 `issue.json`

Structured issue, normative schema in `docs/lint-rules.md` section 4. It carries
the same canonical disclosure string (`issue.disclosure`), the item ids, the
source objects and the commentary. The lint treats it as one of three text
surfaces, not as the source of truth for text.

**Enforced by:** R-16 (artefact parity), R-21 (duplicate item id), R-22 (schema).

---

## 9. Human review pass before send [P-8]

The lint cannot judge whether a fact is *true*, only whether it is *cited*. Before
every send, the editor reads the rendered `issue.html` end to end and checks:

1. Every item: does the cited URL, opened fresh, actually say what the commentary
   says? (Ten seconds per item. This is the only check the lint cannot do.)
2. Every item: is there a real consequence for a Nordic manager, or is it filler?
   Cut filler; the issue gets shorter, never longer.
3. No person named anywhere (the lint enforces this; re-read quickly anyway,
   because a company name is often a person's name).
4. Disclosure present, word for word, at the end.
5. Anything touching the employer or a commercial counterparty (section 4.6) is
   either cut or consciously kept on public facts.
6. Subject line: `Nordic Materials Brief - <issue_date>`. No promotional tail.

Target: 30 minutes.

---

## 10. Change control

1. A change to a prohibition is a change to **both** documents, in one commit.
2. Any new prohibition gets a new `P-` id and at least one new rule id, with
   positive and negative test vectors in the registry (`docs/lint-rules.md`
   section 6) and the checklist in section 10 of that document.
3. Never relax a prohibition to make an item pass. Drop the item.
4. If the lint and this document disagree, the lint is wrong until this document
   is deliberately amended. Record the amendment in the version line above.

---

## 11. Clause index

| Clause | Subject | Enforced by |
|--------|---------|-------------|
| P-1 | No named individuals | R-01 |
| P-2 | No comparisons, rankings, "which is better" | R-02 |
| P-3 | No endorsements | R-03 |
| P-4 | Company names only for specific public facts | R-04 |
| P-5 | No superlatives on companies or products | R-05 |
| P-6 | Every item cites a primary source URL | R-06, R-09 |
| P-7 | Retrieval date required, valid, current | R-07, R-08, R-20 |
| P-8 | Standing disclosure, verbatim | R-12, R-13, R-16 |
| P-9 | No rumour, unsourced claims, aggregator-only sourcing | R-10, R-11 |
| P-10 | Every statement traceable to the cited URL | R-19 |
| P-11 | Tone: decision-maker register, no hype | R-17 |
| P-12 | ~150 words per item | R-18 |
| P-13 | Sponsorship labelled, never inside an item | R-14 |
| P-14 | Six-bucket taxonomy, exactly one per item | R-15, R-16, R-21, R-22 |

Severity of each rule, and the machine-readable form of this matrix, are in
`docs/lint-rules.md` section 7. R-17, R-18 and R-19 are `warn`: they print but do
not block the build, so P-10, P-11 and P-12 are also carried by human review
(section 9). Every other rule listed above is `fail`, and a `fail` hit stops the
build.

