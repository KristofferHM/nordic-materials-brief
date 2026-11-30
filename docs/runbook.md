# Nordic Materials Brief — weekly operating runbook

**v1.0 · 2026-11-30 · covers issues 1–12.** Written for one operator who is also the
editor: the person who runs the commands, reviews the issue and presses send. Every
timed step below is either a **named command** or a **named manual action** — nothing
says "check the issue" without saying what to look at.

Companion documents, all in `docs/`:

| Document | What it is | Use it when |
|---|---|---|
| `editorial-policy.md` | the rules in prose, P-1…P-14, and the canonical disclosure | any question of *whether* something is allowed |
| `lint-rules.md` | the 22 machine rules, R-01…R-22, their detectors and exit codes | a lint violation fires |
| `commercial-plan.md` | pricing, verified-subscriber definition, kill test, ledger schema — **private repository** | anything commercial, and every Wednesday |
| `issue-ledger.csv` | the 21-column ledger, one row per sent issue — **private repository** | every Wednesday, after the send |
| `launch-checklist.md` | the one-time setup, tick-box form | before issue 1 only |

> **Where the commercial documents live.** `commercial-plan.md` and `issue-ledger.csv`
> are maintained in a separate private repository, not in this one. Every reference to
> them below — section numbers, the kill test, the ledger columns — points at that copy.
> If you are reading this runbook without access to it, the operational procedure still
> stands; only the numbers behind the commercial decisions are missing.

**Source-of-truth order.** `editorial-policy.md` → `lint-rules.md` → this runbook. If
the lint and the policy disagree, the policy wins and the lint is the thing to fix
(policy §10). If this runbook and the lint disagree, the lint wins: it is the thing
that actually blocks a send.

**The one rule that cannot be broken.** `out/issue.md`, `out/issue.html` and
`out/issue.json` are **outputs**. You never open one in an editor and change a word.
You change the input — the drafts file, the candidates file, the sponsor slot file or
the policy — and re-run the pipeline so all three artefacts are regenerated from one
model. Hand-edited artefacts fail R-16 (artefact parity) on the next run, and the
next run is the only thing that proves the issue is clean.

---

## 0. The two roles, and what "30 minutes" means

| Role | Steps | Time |
|---|---|---|
| **Agent** (Hermes, unattended) | §2.1–§2.6: collect, score, select, draft, render, gate, sponsor merge, plain text | ~45–60 min wall clock, 0 min of your time |
| **Owner** (you) | §2.7 handoff, §3 review, §4 repairs if any, §6 sponsor decisions, §7 send, §8 ledger | **≤ 30 min** |

The brief's "≤ 30 minutes of owner time per issue" is spent like this, and the budget
is enforced by the clock in §1, not by optimism:

| Owner step | Minutes |
|---|---|
| §3 review, including sign-off (§3.1–§3.5) | 22 |
| §7.1 campaign prepared and scheduled | 4 |
| §7.4 post-send check | 2 |
| §8 ledger row | 2 |
| **Total** | **30** |

If the agent does not run §2 and you build the issue by hand, the 30-minute promise
does not hold — the build is 45–60 minutes of human work. That is the honest trade:
the agent is not a convenience here, it is what makes the cadence affordable.

The brief says "owner review of ~30 minutes". The runbook spends the 30 minutes as
**22 minutes of review plus 8 minutes of send and ledger**, because the send and the
ledger are also owner time and a review that ignores them is not the whole job. If
you want a literal 30-minute review, the spot-check becomes every other item, which
is not a review — it is a skim with a checklist attached.

All times are **Europe/Stockholm local time**. In winter that is CET (UTC+1); in
summer it is CEST (UTC+2). The brief says "CET" year-round; operationally the clock
is local, so the issue always lands at 08:00 for the reader.

### Before you start

* Run every command **from the repository root** — the folder that contains `nmb/`,
  `tools/` and `docs/`.
* Use **Python 3.10 or newer**, and check it once rather than assuming:
  `python --version`. The project is stdlib-only, so there is nothing to install; if
  `python` on your machine resolves to more than one interpreter, pin the one you
  checked (a virtualenv, or the full path to the interpreter).
* These files must exist before §2: `docs/editorial-policy.md`,
  `docs/lint-rules.md`, `docs/commercial-plan.md`, `docs/issue-ledger.csv`, and the
  `nmb/` modules. If one is missing, the runbook is not the problem — the checkout is.

---

## 1. The weekly clock

| When | Who | Step | Named command / action | Done when |
|---|---|---|---|---|
| Mon 16:30 | Agent | Confirm the working copy and no interrupted writes | `ls out/issue.json data/nmb.sqlite; ls out/*.tmp` (the second must find nothing) | both files exist, no `.tmp` left behind |
| Mon 16:35 | Agent | Collect the week | `python -m nmb.collect --week <YYYY-Www>` | exit 0, `candidates=N written to out/candidates.json` |
| Mon 16:55 | Agent | Freeze the selection (template pass) | `python -m nmb.pipeline --candidates out/candidates.json --out out --count 8` | exit 0, `lint: pass` |
| Mon 17:10 | Agent | Write commentary for every selected item | manual/agent action, §2.3 | `out/drafts.json` has one entry per `candidate_id` in `out/issue.json` |
| Mon 18:10 | Agent | Production run with the drafts | `python -m nmb.pipeline --candidates out/candidates.json --out out --count 8 --drafts out/drafts.json` | exit 0, `lint: pass - 0 fail 0 warn`, every item `origin=agent` |
| Mon 18:30 | Agent | Clear any template fallbacks | §2.4 | no item with `origin=template` unless you consciously accept it |
| Mon 18:50 | Agent | Sponsor merge, if a slot was sold | `python tools/apply_sponsor.py --issue out/issue.json` | exit 0, `items unchanged: True`, `lint: pass` |
| Mon 19:00 | Agent | Plain-text body | `python tools/render_text.py` | exit 0, `disclosure ok` |
| Mon 19:05 | Agent | Build the review packet | §2.7 | `out/review/<issue-date>/` complete |
| **Tue 07:00** | Agent → Owner | **Handoff:** the draft issue lands with the owner | send message M (§2.7) | owner has the packet link and the lint SUMMARY line |
| **Tue 07:00–07:22** | Owner | **Review**, including sign-off | §3 | verdict recorded, `out/review-signoff.txt` line exists |
| **Tue 07:22–07:26** | Owner | Prepare and schedule the campaign | §7.1 | campaign scheduled for Wed 08:00 |
| Tue 17:00 | — | Hard gate: no sign-off, no send | manual | if the sign-off line is missing, the issue does not go out today |
| **Wed 08:00** | List tool | **Send** (window 08:00–08:15) | §7.2 | campaign marked sent |
| **Wed 08:20** | Owner | **Post-send check** | §7.4 | 4 checks pass, received copy saved |
| **Wed 08:25** | Owner | **Ledger row** | §8 | row complete, cumulative columns reconcile |
| Wed 08:40 | Agent | Close the week | §9 | `out/issue.frozen.json` + sent copy archived |

If the build fails on Monday, you have until **Tuesday 07:00** to fix it or to tell
the owner the issue is delayed. A late issue is not a reason to send unreviewed: the
window moves to Thursday 08:00 and the week is logged as skipped (skipped weeks do
not count toward the 12-issue kill test).

---

## 2. Monday: build the issue (agent)

### 2.1 Work out which week to collect

The issue published on Wednesday covers the ISO week that ended on the Sunday
before. This prints it:

```bash
python -c "import datetime as d; t=d.date.today(); s=t-d.timedelta(days=(t.weekday()+1)%7); y,w,_=s.isocalendar(); print(f'{y}-W{w:02d}')"
```

Run on Monday 2026-11-30 it prints `2026-W48`, which is Mon 23 – Sun 29 November.
Use that string everywhere `--week` appears below.

### 2.2 Collect

```bash
python -m nmb.collect --week 2026-W48
```

Read the three source lines on stderr, then the totals. This is the only place the
issue's raw material is checked:

```
  ted     ok             fetched=331  new=324  dup=7  skipped=0
  doffin  skipped_no_key fetched=0    new=0    dup=0  skipped=0
  echa    blocked        fetched=0    new=0    dup=0  skipped=0 blocked=3 review+=3

Candidates for 2026-W48: 324 written to out/candidates.json
DB totals: items=324 raw_items=331 manual_review=3
```

* **TED must say `ok`.** If it does not, the collector exits 1 and there is no
  issue: TED is the primary source and a week without it is not representative.
* **Doffin `skipped_no_key`** is not a failure. It means `DOFFIN_AZURE_KEY` is not
  set in this shell — see §5.2.
* **ECHA `blocked`** is the known 403 (see §5.1). The blocked URLs are logged; the
  issue ships without them.

If `Candidates … 0`, stop and read §5.3.

### 2.3 Freeze the selection

```bash
python -m nmb.pipeline --candidates out/candidates.json --out out --count 8
```

This writes a template-commentary issue — factually safe, lint-clean, and dull.
Its only job is to freeze **which** eight candidates are in this week's issue and to
give each one a `candidate_id`. Read them:

```bash
python -c "import json;d=json.load(open('out/issue.json',encoding='utf-8'));print([(i['id'],i['candidate_id'],i['title'][:60]) for i in d['items']])"
```

From here on, `out/issue.json` is the frozen selection. Do not re-run the template
step with a different `--count` unless you also redo the drafting.

### 2.4 Write the commentary

Write `out/drafts.json`: a JSON object keyed by `candidate_id`, one entry per
selected item.

```json
{
  "nmb-c2a1464db9b1d8de": "First paragraph... \n\nSecond paragraph...",
  "nmb-8f798b9ecb51ef84": "..."
}
```

Rules for the text, all enforced downstream:

* **120–180 words**, target 150 (R-18 warns outside the band; a warning on every
  item is a debt you pay in review time).
* **Every number must appear in that item's `source.excerpt`.** Numbers that do not
  are deleted by the drafter (policy §3.5, R-19). This is the mechanical half of
  "no unsourced claims"; the editorial half is yours.
* **No named individual** (R-01), no comparison or ranking (R-02), no endorsement
  (R-03), no evaluative claim about a company (R-04), no superlative (R-05), no
  rumour framing (R-11), no hype (R-17).
* **Do not translate or quote a Nordic-language summary.** Describe the record type
  and what a manager should watch instead. (The drafter enforces this for the
  template path; for your drafts, it is your rule.)
* If a sentence would be screened out, the whole draft is discarded and the template
  is used instead — a draft with a hole in it may say something the source does not.

### 2.5 Production run

```bash
python -m nmb.pipeline --candidates out/candidates.json --out out --count 8 --drafts out/drafts.json
```

Required output: `status: written`, `lint: pass - 0 fail 0 warn`, exit 0. Then check
that the drafts were actually used:

```bash
python -c "import json;r=json.load(open('out/scoring.json',encoding='utf-8'));print([(i['item_id'],i['origin'],i['words']) for i in r['items']])"
```

Every entry must read `agent`. Any `template` means that draft was rejected; the
reason is in `report['items'][n]['removed_sentences']` (also in `out/scoring.json`
under `pre_render_screen`). Rewrite that one draft and re-run — do not accept a
template fallback in a production issue. `out/scoring.json` also records
`excluded_by_operator` and `exclude_not_found`, so an item you dropped is visible
here rather than forgotten.

### 2.6 Sponsor merge and plain text

Only if a slot was sold (see §6 for the slot file and the exact label):

```bash
python tools/apply_sponsor.py --issue out/issue.json
```

Required: exit 0, `items unchanged: True`, `lint: pass`. If no slot file exists the
tool writes nothing and exits 0 — that is the correct state for an unsold week.

```bash
python tools/render_text.py
```

Required: exit 0 and `disclosure ok`. This is the plain-text part for §7.

### 2.7 Review packet and handoff

```bash
mkdir -p "out/review/2026-12-02"
cp out/issue.html out/issue.md out/issue.txt out/issue.json out/scoring.json "out/review/2026-12-02/"
test -f out/sponsor_audit.json && cp out/sponsor_audit.json "out/review/2026-12-02/"
python -m nmb.lint out/issue.json out/issue.md out/issue.html 2> "out/review/2026-12-02/lint.txt"
```

`lint.txt` must end with `SUMMARY fail=0 warn=0 artefacts=3 rules=22 exit=0`. The
packet is the thing the owner reviews; nothing outside it is evidence.

**Message M — manual action, send at Tuesday 07:00, not before** (sending it Monday
night pulls the review into Monday; the cadence exists to keep it in one 30-minute
block):

```
Draft issue 2026-12-02 is ready: 8 items, lint pass 0 fail / 0 warn.
Packet: out/review/2026-12-02/ (issue.html is the one to read)
Review slot: 07:00–07:30 today. Reply "ok 2026-12-02" to sign off, or name the item.
```

---

## 3. Tuesday 07:00–07:30: the owner review

Twenty-two minutes, five blocks, in this order. Open `out/review/<date>/issue.html`
in a browser and `out/scoring.json` beside it. Do not read the Markdown copy: the
HTML is what subscribers receive.

| Minutes | Block | What you are doing |
|---|---|---|
| 07:00–07:02 | Open and orient | masthead date, issue number, item count, subject line |
| 07:02–07:05 | Selection sanity | §3.2 |
| 07:05–07:17 | Spot-check, one per item | §3.3 |
| 07:17–07:20 | Compliance read | §3.4 |
| 07:20–07:22 | Verdict | §3.5 |

### 3.1 Open and orient (2 min)

* Masthead reads `Nordic Materials Brief - <issue_date>` and the date is the
  Wednesday you are sending.
* Item count is 6–10 by the brief. The free issue runs eight and never more,
  because the spot-check budget in Appendix D depends on it.
* Subject line is exactly `Nordic Materials Brief - <issue_date>` (the JSON's
  `issue.subject`) — no promotional tail, no list-tool default prefix. R-14 fails a
  subject that carries the sponsor's name.

### 3.2 Selection sanity (3 min)

```bash
python -c "import json;r=json.load(open('out/scoring.json',encoding='utf-8'));print(json.dumps(r['selection'],indent=1))"
```

Ask three questions, and only three:

1. **Is the cut line sane?** `selection_floor` is 55 % of `best_score`. If the best
   score is unusually low for the week (a thin week), a short issue is correct — do
   not ask for a full one.
2. **What was the next best item and why was it held out?** `next_best.reason` names
   the cap or the floor. If it was held out by a cap but is clearly the week's
   biggest story, you have a judgement call; make it now, not after the send.
3. **Does the bucket mix look like the sector?** The six buckets are REG, PROC, CAPEX,
   FUND, STD, STRUCT. An issue of eight PROC items in a week when a REACH decision
   landed means the seed set was procurement-only — say so in the ledger `notes`, and
   do not pretend it was editorial balance.

The one thing this block is *not* for: re-ranking items by taste. If an item is in
the issue and it passes the spot-check, it stays.

### 3.3 Spot-check: one factual check per item (12 min, ~90 s each)

For each item, in order:

1. Click the `Source:` link at the end of the item (or paste the URL from
   `issue.json`: `items[n].source.url`). It must open the primary page, not an
   aggregator and not a search result.
2. Find the one sentence in the commentary that carries the main claim, and find the
   same fact on the page. Use browser find on the notice reference or the number.
3. Confirm three things: the **fact** is on the page, the **date** is right, and the
   **actor** is the organisation the commentary names.
4. If the page no longer says it, or says something materially different, stop — that
   is a §4.4 drop, not a rewrite.

Budget 90 seconds per item. Eight items is twelve minutes. The lint has already
checked that a source URL and a retrieval date exist (R-06/R-07) and warns when a
number is not in the stored excerpt (R-19) — this block is the only check that the
excerpt itself matches the live page, and a clean R-19 does not prove the page still
says what it said on the retrieval date.

### 3.4 Compliance read (3 min)

Four passes over the whole email, in this order:

1. **Disclosure footer.** It is the single paragraph at the foot of the email: 466
   characters, 76 words, one paragraph, no line breaks. Do not retype it and do not
   "improve" it: R-12 and R-13 compare it byte for byte with `editorial-policy.md`,
   and R-16 requires all three artefacts to carry the same text. Check it by
   comparing its first and last sentences with the policy file, not from memory.
2. **Sponsor labelling, if the issue is sponsored.** The line `Sponsored: <name>`
   must be directly under the masthead and above item 1, followed by the copy line.
   The sponsor's name must appear **nowhere else** — not in an item, not in the
   subject, not twice in the slot (R-14).
3. **No named individual.** R-01 is lexicon-based; read for the case it cannot catch:
   a company named after a person, a "says CEO" attribution that survived as a
   surname, a procurement contact in a notice title.
4. **Nothing that reads as a comparison or a ranking.** R-02 catches the lexicons;
   read for the shape — "the second supplier to", "faster than", "the only", "ahead
   of". Each of those is a comparison even when no comparison word is in the lexicon.

### 3.5 Verdict and sign-off (2 min)

Clean → sign off and prepare the campaign (§7.1). Not clean → §3.7.

Sign-off is a line appended to `out/review-signoff.txt` (create it on issue 1):

```
2026-12-02 reviewed by <name> at 07:19 Europe/Stockholm; lint pass 0/0; 8 items; sponsor: none
```

That file is the only proof the send was reviewed. If it is missing, Wednesday's
send does not happen (see the 17:00 gate in §1).

### 3.6 What the lint cannot catch — the human checks

| Human check | Why the lint cannot do it |
|---|---|
| the fact is true | R-19 only proves a number appears in the stored excerpt; the excerpt is not the live page |
| the source still says it | R-20 warns only when the retrieval date is older than 14 days, and the pipeline never re-fetches |
| the item matters to a Nordic manager | R-18 measures length, not consequence; filler passes every rule |
| the bucket is editorially right | R-15 checks the enum, not the judgement |
| two items are the same story from different URLs | selection de-duplicates by token overlap, not by meaning |
| a company name is also a person's name | R-01 uses a lexicon and name-shape cues |
| the disclosure is *true* | R-12/R-13 prove the text is the approved text, nothing more |
| the sponsor name is the contracted legal name | R-14 proves a name is labelled, not that it is spelled as sold |
| the headline promises what the commentary delivers | no rule compares headline to body |
| the item you dropped did not leave a factual hole | the audit records the drop, not its consequence |

### 3.7 If the review finds a problem

You have three moves and no others:

1. **The commentary is wrong or unsupported** → fix that candidate's entry in
   `out/drafts.json` and re-run §2.5. If the fix cannot be made truthful, move to 2.
2. **The item cannot be made truthful** → drop it: re-run with `--exclude`, which
   also refills the issue from the next eligible item (§4.4).
3. **The whole issue is compromised** (a source turned out to be fabricated, the
   selection is the wrong week) → do not send. Move the send to Thursday 08:00, log
   the week as skipped, and rebuild from §2.1.

---

## 4. When the lint fails

### 4.1 Exit codes — read them before anything else

| Exit | Meaning | What you do |
|---|---|---|
| `0` | no `fail` violation (warnings allowed) | ship after review |
| `1` | at least one `fail` violation | repair loop below; the artefacts on disk are **not** shippable |
| `2` | usage or I/O error, **or the lint could not run** | never treat as a pass. Fix the invocation, or the missing module/policy, and re-run |

Exit 2 is not a content verdict (lint-rules.md §2). `--allow-lint-unavailable` exists
for development and marks the issue `written_unchecked` / `releasable: false`; a
production issue built with it is not sendable.

### 4.2 Read the rule id

The lint prints one line per violation to stderr:

```
R-02 fail issue.md:item:2026-12-02-03@1204 R-02 issue.md: comparison or ranking language ('fastest-growing') - state the fact about one organisation
```

Take the **rule id** (`R-02`), not the message. Then use this table. Every id here is
defined in `docs/lint-rules.md` §5 and mapped to a policy clause in §7 of the same
document.

| Rule | Severity | What fires it | Repair, in order of preference |
|---|---|---|---|
| R-01 NAMED_INDIVIDUAL | fail | a person's name | rewrite the sentence without the person → if the fact needs the person, drop the item |
| R-02 COMPARISON_RANKING | fail | comparison/ranking lexicon | restate as one organisation's fact → drop the comparison clause → drop the item |
| R-03 ENDORSEMENT | fail | recommendation language | delete the recommendation; a briefing does not recommend |
| R-04 COMPANY_EVALUATIVE | fail | evaluative claim about a company | state only the public fact the source carries |
| R-05 SUPERLATIVE | fail | "leading", "best", "world-class" | replace with the measured claim, or delete the adjective |
| R-06 MISSING_SOURCE_URL | fail | item has no URL | input defect: re-run the collector; never paste a URL from memory |
| R-07 MISSING_RETRIEVAL_DATE | fail | item has no retrieval date | input defect: re-run the collector |
| R-08 INVALID_RETRIEVAL_DATE | fail | wrong date format | fix the candidate's `retrieved_date` in `out/candidates.json`, re-run |
| R-09 INVALID_SOURCE_URL | fail | shortened/private/aggregator URL | drop the item: the primary source is not reachable |
| R-10 AGGREGATOR_ONLY | fail | wire/aggregator host | find the primary publisher; if there is none, drop the item |
| R-11 RUMOUR_LEXICON | fail | "reportedly", "sources say" | rewrite as the published fact, or drop |
| R-12 DISCLOSURE_MISSING | fail | footer absent | render defect: re-run the pipeline; never paste the footer by hand |
| R-13 DISCLOSURE_ALTERED | fail | footer differs from the policy text by one character | find out *why* — a policy edit or a code edit — fix that, re-render. Never edit the artefact |
| R-14 SPONSOR_MISLABEL | fail | sponsor name inside an item, unlabelled block, or "Sponsored" on an unsold issue | §6: fix the slot file, re-run `apply_sponsor.py` |
| R-15 BUCKET_ENUM | fail | bucket outside REG/PROC/CAPEX/FUND/STD/STRUCT | scoring defect: fix `nmb/taxonomy.py`, re-run |
| R-16 ARTEFACT_PARITY | fail | md/html/json disagree | render defect or a hand-edited artefact: re-run the pipeline |
| R-17 HYPE_LEXICON | warn | marketing tone | tone it down if cheap; a warning may ship |
| R-18 COMMENTARY_LENGTH | warn | outside 120–180 words | rewrite the draft; shipping a warn on every item is a debt |
| R-19 NUMERIC_TRACEABILITY | warn | a number not in the source excerpt | remove the number or cite it; never ship a number you cannot point to |
| R-20 RETRIEVAL_DATE_STALE | warn | retrieval older than 14 days | re-open the page, confirm it still says it (the pipeline does not re-fetch) |
| R-21 DUPLICATE_ITEM_ID | fail | two items with the same id | render defect: re-run |
| R-22 SCHEMA_MISSING_FIELD | fail | `issue.json` missing a required field | render defect: re-run; if it persists, fix `nmb/render.py` |

Warnings (`R-17`, `R-18`, `R-19`, `R-20`) keep exit 0 and do not block. Two of them
are still review-blocking in practice: **R-19** (an untraceable number) and **R-20**
(a stale page) are exactly the checks the reader cannot do and you can.

### 4.3 The repair loop

```bash
# 1. see the violations in full
python -m nmb.lint out/issue.json out/issue.md out/issue.html

# 2. fix the SOURCE: out/drafts.json for commentary, out/candidates.json for input
#    defects, docs/editorial-policy.md only if the policy itself is being amended

# 3. regenerate all three artefacts from one model
python -m nmb.pipeline --candidates out/candidates.json --out out --count 8 --drafts out/drafts.json

# 4. if a sponsor slot is sold, re-merge and re-render
python tools/apply_sponsor.py --issue out/issue.json
```

Two attempts per item, then drop it. The budget is the reason: a third rewrite costs
more than the item is worth, and a dropped item is recorded and defensible where a
hurried rewrite is not.

### 4.4 Dropping an item (the `--exclude` path)

```bash
# find the candidate id of the item you are dropping
python -c "import json;d=json.load(open('out/issue.json',encoding='utf-8'));print([(i['id'],i['candidate_id']) for i in d['items']])"

# re-run without it; the next eligible item fills the slot
python -m nmb.pipeline --candidates out/candidates.json --out out --count 8 \
  --drafts out/drafts.json --exclude nmb-c2a1464db9b1d8de
```

The exclusion is written into `out/scoring.json` (`excluded_by_operator`, and the
candidate appears in `rejected` with reason `excluded by operator (--exclude)`), so
the drop is explainable months later. An id that does not exist is reported in
`exclude_not_found` and is not fatal — but check it, because a typo silently
excludes nothing.

### 4.5 Worked example

Item 03 reads "the fastest-growing supplier of rail fastenings". The gate prints:

```
R-02 fail issue.md:item:2026-12-02-03@1204 ... comparison or ranking language ('fastest-growing')
```

1. `R-02` in §4.2 → comparison. The source says the supplier reported a 40 %
   capacity increase; it says nothing about other suppliers.
2. Rewrite the sentence in `out/drafts.json` to the fact: "Acme AB reported a 40 %
   capacity increase at its Gavle plant, per its 2026-02-03 statement." The number
   is in the excerpt, so R-19 stays quiet.
3. Re-run §2.5. Exit 0, `fail=0`.
4. If the rewrite had still compared, the third move is `--exclude` on that
   candidate: eight items minus one plus the next eligible item.

---

## 5. When a source is down or blocked

The rule: **the issue ships with the sources that worked, and the skipped source is
logged.** It never ships with a gap filled by an unsourced item, and it never ships
with an item you could not open.

### 5.1 ECHA — HTTP 403

ECHA returns 403 to plain HTTP clients. The collector sends browser headers, retries,
and on failure writes the URL into the `manual_review` table with reason `http_403`.
Nothing is fabricated. Read what was queued:

```bash
python -c "import sqlite3; c=sqlite3.connect('data/nmb.sqlite'); [print(r) for r in c.execute('select week,source,source_url,reason from manual_review order by id')]"
```

What you do:

1. Open **one** of the queued URLs in a normal browser. If it loads, the block is a
   bot filter, not an outage; confirm the page is still the page the collector
   expected. If it does not load, ECHA is down — nothing to do.
2. Ship without ECHA items. Do not hand-write an ECHA item from memory or from a
   search-result snippet: that is an unsourced claim with a URL attached.
3. Log it in the ledger `notes` column: `echa: blocked 3/3 http_403; no REG items`.
4. If ECHA is blocked for three consecutive issues, that is a product risk (the REG
   bucket is the reason the brief exists). Record it in `notes` again and treat it
   as input for the post-mortem, not as licence to invent coverage.

### 5.2 Doffin — no key

Without `DOFFIN_AZURE_KEY` the collector prints
`WARNING: DOFFIN_AZURE_KEY is not set - skipping the Doffin source` and continues.
This is a **setup gap**, not an outage: it is fixed once, per `launch-checklist.md`
§1, with the free Azure key from README §2.

If the key is set and Doffin returns 401/403, the key has expired or the endpoint
changed: ship without Doffin, log `doffin: 401 with key; key rotated?` in `notes`,
and renew the key before the next issue. Do not add Norwegian notices by hand — TED
already carries the above-threshold ones, and hand-added ones carry no dedupe
guarantee.

### 5.3 TED fails or returns nothing

TED is the primary source. The collector exits 1 and there is no issue worth sending:
a week built from two secondary sources misrepresents the sector. Check, in order:
the week string (§2.1), that the API is reachable, and that the date window is right.
If TED is genuinely down, the issue moves to Thursday; if it is still down, the week
is skipped and logged. Skipped weeks do not count toward the 12.

### 5.4 What "logged" means, concretely

The `notes` column of the ledger row (§8), written in this shape:

```
sources: ted ok 324; doffin skipped_no_key; echa blocked 3/3 http_403
drops: 2026-12-02-03 excluded (R-02, source did not support the comparison)
sponsor: none
```

That one cell is what makes the post-mortem possible. It is not optional.

---

## 6. Sponsor slot (COI-1 / COI-2)

The commercial promise is structural: a sponsor cannot influence which items run,
what they say or how long they are. The runbook implements it with three things — a
separate slot file, a merge tool that proves the items did not change, and the
R-14 gate.

### 6.1 The two promises

* **COI-1 — structural separation.** The editorial issue is finished and frozen on
  disk before the sponsor exists as an input. `tools/apply_sponsor.py` reads only
  `out/issue.json` and the slot file; it never reads `out/candidates.json` or the
  drafts, and it refuses to write if the item list's SHA-256 changed.
* **COI-2 — editorial independence.** No copy approval, no pre-send preview, no
  veto, no post-send edit, no softening of an item a sponsor dislikes. A sponsor who
  asks for any of those is declined and the slot is not sold.

`COI-1` and `COI-2` are the commercial plan's names for these rules. They are **not**
lint rule ids — the machine rule is **R-14 SPONSOR_MISLABEL**. See Appendix C, A-6.

### 6.2 The slot file

`out/sponsor_slot.<issue_date>.json`, written only after the editorial issue is
frozen (§2.5 done, gate green):

```json
{
  "sponsor": "Nordic Steel Group AB",
  "copy": "Paid placement. One sponsor per issue. This slot does not affect which items we select or what we say about them."
}
```

Caps that matter for the send: sponsor name ≤ 80 characters, `copy` one line ≤ 320
characters. The tool refuses a second `Sponsored:` string, a multi-line copy, or a
name longer than the cap — because each of those is an R-14 failure waiting to happen.

### 6.3 The exact label text

**Enforced, and what you paste:** the renderer emits the label line, then the copy
line, directly under the masthead and above item 1:

```
Sponsored: Nordic Steel Group AB
Paid placement. One sponsor per issue. This slot does not affect which items we select or what we say about them.
```

**Commercial plan §2, quoted:** the slot label is
`SPONSORED · Paid placement by {Sponsor}. One sponsor per issue. This slot does not
affect which items we select or what we say about them.`

Two clauses of that string cannot be put in the email as written, and both are
gate-enforced, not stylistic:

1. R-14 requires the literal, case-sensitive string `Sponsored: <name>` exactly once
   outside every item. `SPONSORED · Paid placement by …` does not contain it.
2. R-14 fails if the sponsor's name appears anywhere outside the labelled block, so
   `Paid placement by {Sponsor}` repeats the name and fires the rule.

The promise survives; the wording changes. Label = `Sponsored: {Sponsor}`, copy =
the plan's remaining sentence with "Paid placement." replacing "Paid placement by
{Sponsor}." Verified: running `apply_sponsor.py` with the plan's literal string
produces two R-14 failures (md and html). See Appendix C, A-1.

### 6.4 Merge and verify

```bash
python tools/apply_sponsor.py --issue out/issue.json
```

Required output:

```
sponsor: Nordic Steel Group AB
items unchanged: True (47f4da51a92d5206)
lint: pass - 0 fail, 0 warn
```

Then reread the HTML: label above item 1, copy line under it, no sponsor name
anywhere in the items. `out/sponsor_audit.json` records the slot file hash, the item
digest before and after, and the lint result — that is the evidence that the merge
touched presentation only.

If the tool exits 1, read the R-14 line: it names either "inside item <id>" (the
sponsor was mentioned in editorial — decide whether the item stays and the sponsor
slot content changes, or the sponsor is dropped) or "outside a labelled block" (the
copy repeats the name — edit the slot file).

### 6.5 When the sponsor appears in editorial

If the sponsor's own public announcement qualifies as an item on identical terms, it
runs unchanged and the sponsor pays nothing extra. The plan adds a clause to the
label: *"This issue also reports on {Sponsor}."* Because of R-14 the name cannot be
repeated outside the label, so the operational wording is:

```text
copy: "Paid placement. This issue also reports on the sponsor. One sponsor per issue. This slot does not affect which items we select or what we say about them."
```

The reader is told twice — once by the label above, once by the copy line — without
the name appearing in editorial text. If the sponsor's announcement does **not**
qualify, the sponsorship does not make it qualify; that is the whole of COI-2.

### 6.6 What you cannot sell yet

The renderer prints one line of copy. There is no clickable CTA, no logo and no
tracked sponsor link in `issue.html`; `headline`, `body`, `cta`, `logo` and `url` in
a slot file are recorded in `sponsor_audit.json` as `slot_fields_recorded_not_rendered`
and are **not** in the email. Until `nmb/render.py` supports them, do not sell a
clickable CTA or a logo placement. Selling one and not delivering it is a commercial
problem, not a rendering problem. See Appendix C, A-5.

---

## 7. Wednesday: send

### 7.1 Prepare the campaign on Tuesday (4 min, inside the 30)

Do this immediately after sign-off, while the issue is fresh:

1. List tool: **MailerLite**, free plan. Verified 2026-11-30 on mailerlite.com: 250
   active subscribers, 2,500 emails per month, Custom HTML editor included. 250
   covers the 150-subscriber kill line, so no paid tier is needed during issues 1–12.
2. Campaigns → Create → **Regular campaign** → audience = the verified list.
3. Subject: paste `issue.subject` from `out/issue.json` verbatim
   (`Nordic Materials Brief - 2026-12-02`). No emoji, no prefix, no promotional tail.
4. Editor: **Custom HTML**, paste the whole of `out/issue.html`. Do not use the drag
   editor and do not let the tool "improve" the table.
5. **Edit plain text version** → paste `out/issue.txt` in full.
6. Send a test to your own address. Open it on a phone, not in the preview pane.
7. Schedule for **Wednesday 08:00** Europe/Stockholm. Leave it scheduled; do not
   leave the send for Wednesday morning.

### 7.2 The send window

**Wednesday 08:00–08:15.** The campaign is already scheduled, so the normal case is
that it sends itself; your job at 08:00 is to confirm the campaign is marked sent,
not to press a button at 07:59.

Never send before 08:00: subscribers have been told Wednesday 08:00, and the Radar
tier's 17-hour lead (Tuesday 15:00) only means something if the free issue is
reliably later.

### 7.3 Plain HTML, and the plain-text fallback

The email is plain HTML by construction: tables, inline CSS, 600 px, no external
CSS/JS/fonts, no images (renderer contract). It renders in Outlook, Gmail and Apple
Mail without a stylesheet.

* **Primary:** Custom HTML campaign with `issue.html` + `issue.txt` as the plain-text
  part.
* **Fallback 1 — the HTML editor mangles the table** (columns collapse, the
  disclosure loses its paragraph break): send from the **Simple** editor, paste
  `out/issue.txt` as the body. It is a complete issue: masthead, every item, every
  source URL, the disclosure verbatim. It is uglier and it is shippable.
* **Fallback 2 — the list tool is down at 08:00:** do not send from a personal
  mailbox and do not BCC a list; both break unsubscribe and double opt-in. Move the
  send to Thursday 08:00, log the skipped week, and keep the campaign scheduled.

### 7.4 Post-send check (2 min, Wed 08:20)

Open the copy that actually arrived in your inbox — not the preview, not the "view in
browser" version:

1. **Disclosure survived.** The footer paragraph is there in full — one paragraph,
   no line break, same first and last sentences as `docs/editorial-policy.md` — and
   it sits above the tool's own unsubscribe block, not truncated by it.
2. **Source links survived.** Click the source link of item 1 and of the last item.
   Each must open the primary page named in the anchor text. If the tool rewrote the
   URLs (click tracking), the anchor text must still show the original URL and the
   rewritten link must resolve to it; if either fails, turn click tracking off for
   source links and note it, because the reader must be able to see where a claim
   comes from.
3. **Sponsor label, if sold.** `Sponsored: <name>` above item 1, copy line under it,
   no sponsor name inside an item. One sponsor, one slot.
4. **Unsubscribe present.** The list tool injects it; confirm it is there and that it
   did not replace the disclosure.

Save the received copy as `out/review/<date>/sent.eml` (or forward it to yourself and
keep it). That file is the evidence if a reader disputes what was sent.

### 7.5 If the send fails

* **Bounce spike / domain reputation:** stop the campaign if it is still sending, fix
  authentication (SPF/DKIM) before the next issue, and log it. Do not resend to the
  bounced addresses.
* **Wrong version sent:** do not send a correction issue. Log it, and correct the
  record with the next issue if a fact was wrong. A second email doubles the damage.
* **Half the list delivered:** let it finish; the ledger records the actual
  recipient count from the tool (never the planned count). A partial send is still an
  issue sent for the 12-issue count.

---

## 8. The ledger — one row per sent issue

`docs/issue-ledger.csv`, 21 columns, one row per issue, written Wednesday after the
send and **before the next issue is built**. No row is ever edited after the next
issue ships; corrections go in `notes`.

### 8.1 The 21 fields

| # | Field | What goes in it |
|---|---|---|
| 1 | `issue_no` | 1, 2, 3 … — the issue actually sent, not the calendar week |
| 2 | `send_date` | the Wednesday it went out (`YYYY-MM-DD`) |
| 3 | `verified_subscribers` | the §8.2 count at **23:59 on `send_date`** |
| 4 | `new_verified` | new verified since the previous row |
| 5 | `unsubscribes` | unsubscribes/complaints since the previous row |
| 6 | `sponsor_status` | `none` \| `founder` \| `paid` |
| 7 | `sponsor_conversations_new` | conversations this week (definition in commercial-plan §5) |
| 8 | `sponsor_qualified_new` | of those, how many asked for one of the four things |
| 9 | `sponsor_conversations_cumulative` | previous row + this week's new — must equal it |
| 10 | `sponsor_qualified_cumulative` | previous row + this week's new — must equal it |
| 11 | `sponsor_revenue_sek` | invoiced this issue (`0` when unsold — zero is the truth here) |
| 12 | `slot_rate_quoted_sek` | the rate actually quoted (blank if none) |
| 13 | `sponsor_link_clicks` | from the tool (blank if tracking is off or unavailable) |
| 14 | `radar_trials_started` | cumulative trials started (blank until Radar exists) |
| 15 | `radar_paid_conversions` | cumulative paid conversions |
| 16 | `radar_paid_active` | paying subscribers at month end |
| 17 | `radar_mrr_sek` | month-end recurring revenue, not cash |
| 18 | `open_rate_pct` | from the tool |
| 19 | `click_rate_pct` | from the tool |
| 20 | `engagement_source` | tool name + whether opens include Apple MPP machine opens |
| 21 | `notes` | sources and drops (§5.4), sponsor name, anything that changed the issue |

**Blank means "not available", never zero** — except where zero is the truth
(`sponsor_revenue_sek`, `new_verified`, `unsubscribes`).

### 8.2 Counting verified subscribers

The kill test reads `verified_subscribers`, so the count is a procedure, not a guess.
Export the audience from the list tool to `data/subscribers/<send_date>.csv`, then
apply the six conditions from commercial-plan §1 in this order:

1. **V1 confirmed:** status is active *and* double opt-in confirmed within 7 days.
   Unconfirmed/pending never counts.
2. **V2 delivered once:** no hard bounce, not suppressed.
3. **V3 non-role address:** drop local parts starting with `info, sales, office,
   admin, contact, hello, post, mail, epost, team, support, kundeservice, ordre,
   faktura, no-reply, noreply, newsletter, presse`.
4. **V4 deduplicated:** lowercase, trim, strip `+tag`, keep the earliest confirmed
   record.
5. **V5 not disposable/internal:** no disposable-mailbox domains, no owner/test
   aliases. Freemail counts.
6. **V6 still subscribed:** no unsubscribe, complaint or manual removal.

The number you put in the ledger is the count **after** all six. Do not use the
tool's "total contacts" — that is the number the kill test does not use.

### 8.3 Cumulative columns

Before saving the row, check the arithmetic yourself:

```
sponsor_conversations_cumulative(n) = sponsor_conversations_cumulative(n-1) + sponsor_conversations_new(n)
sponsor_qualified_cumulative(n)     = sponsor_qualified_cumulative(n-1) + sponsor_qualified_new(n)
```

If they do not reconcile, the error is in this week's `_new` cells, not in the
cumulative ones: a conversation or a reply is counted once, on the week it happened.

### 8.4 The kill test, and why the ledger exists

On the send date of **issue 12** (the 12th issue actually sent; skipped weeks do not
count), read two cells from that row:

```
K1 = verified_subscribers[issue 12] < 150
K2 = sponsor_qualified_cumulative[issue 12] == 0
STOP = K1 AND K2
```

If fewer than 12 issues have been sent by week 26 after issue 1, run the test on that
date against the latest row. `sponsor_qualified_cumulative` counts only replies that
asked for a rate card, media kit/audience numbers, available dates or a call — a
closed list, decided before the meeting, so the number cannot be argued at the
meeting. Post-mortem within 14 days if it stops (commercial-plan §5).

This is why the row is written every week even when nothing happened: an empty
ledger at issue 12 is not a "no", it is an unevaluable test, and unevaluable is the
one outcome the model cannot survive.

---

## 9. Close the week (Wednesday, 5 min, agent)

1. Archive: `out/review/<date>/` keeps the packet, `lint.txt`, `sent.eml` and
   `sponsor_audit.json` (if any). `out/issue.frozen.json` keeps the pre-sponsor issue.
2. Confirm the ledger row exists and reconciles (§8.3).
3. Note next week's inputs: sources still blocked (§5), items dropped (§4.4),
   sponsor pipeline (commercial-plan §4).
4. Leave the folder clean: no `out/*.tmp` files. The renderer writes atomically, so
   a leftover `.tmp` means a write was interrupted and the artefact may be half
   written — re-run the pipeline before you trust it.

---

## Appendix A — command index

| Purpose | Command |
|---|---|
| ISO week to collect | `python -c "import datetime as d; t=d.date.today(); s=t-d.timedelta(days=(t.weekday()+1)%7); y,w,_=s.isocalendar(); print(f'{y}-W{w:02d}')"` |
| Collect | `python -m nmb.collect --week <YYYY-Www>` |
| Template pass (freeze selection) | `python -m nmb.pipeline --candidates out/candidates.json --out out --count 8` |
| Item ids and candidate ids | `python -c "import json;d=json.load(open('out/issue.json',encoding='utf-8'));print([(i['id'],i['candidate_id'],i['title'][:60]) for i in d['items']])"` |
| Production run | `python -m nmb.pipeline --candidates out/candidates.json --out out --count 8 --drafts out/drafts.json` |
| Production run, one item dropped | same + `--exclude <candidate_id>` |
| Did the drafts get used? | `python -c "import json;r=json.load(open('out/scoring.json',encoding='utf-8'));print([(i['item_id'],i['origin'],i['words']) for i in r['items']])"` |
| Selection audit | `python -c "import json;r=json.load(open('out/scoring.json',encoding='utf-8'));print(json.dumps(r['selection'],indent=1))"` |
| Sponsor merge | `python tools/apply_sponsor.py --issue out/issue.json` |
| Plain-text body | `python tools/render_text.py` |
| The gate on its own | `python -m nmb.lint out/issue.json out/issue.md out/issue.html` |
| Manual-review queue | `python -c "import sqlite3; c=sqlite3.connect('data/nmb.sqlite'); [print(r) for r in c.execute('select week,source,source_url,reason from manual_review order by id')]"` |
| Whole test suite | `python -m unittest discover -s tests -t .` |

## Appendix B — file map

| Path | Read/write | What it is |
|---|---|---|
| `out/candidates.json` | input (collector) | the week's normalised candidate set |
| `out/issue.json` | output; input to the sponsor merge | the normative issue document (lint-rules.md §4) |
| `out/issue.md` | output | editor's copy and plain-text source |
| `out/issue.html` | output | the email |
| `out/issue.txt` | output | the plain-text body |
| `out/scoring.json` | output | audit: scores, selection, cut line, rejects, lint result |
| `out/issue.frozen.json` | output | the editorial issue as it stood before a sponsor merge |
| `out/sponsor_slot.<date>.json` | **input** | the sold slot for one issue |
| `out/sponsor_audit.json` | output | proof the merge did not touch the items |
| `out/drafts.json` | **input** | agent/editor commentary keyed by candidate id |
| `out/review/<date>/` | output | the review packet and send evidence |
| `docs/issue-ledger.csv` | **input, append-only** | the kill test's only data source |
| `data/nmb.sqlite` | collector store | items, raw items, manual-review queue |

## Appendix C — where the plan's text and the machine disagree

**Resolved 2026-11-30.** A-1, A-2 and A-6 are now written into `commercial-plan.md`
§8 "Amendments" — the plan states the enforced wording, so an operator reading the
plan is no longer told to paste something the gate rejects. A-3, A-4 and A-5 are
recorded there as open owner decisions. The analysis below is kept as the record of
why each change was needed.

These are recorded rather than silently worked around. Each is a decision the owner
should confirm at the next revision of `commercial-plan.md`.

**A-1 — the slot label.** The plan's exact string `SPONSORED · Paid placement by
{Sponsor}. …` cannot pass R-14: the literal `Sponsored: <name>` is required, and the
repeated sponsor name outside the label is itself a failure. Enforced wording is in
§6.3. The promise is unchanged; the characters are not.

**A-2 — "This issue also reports on {Sponsor}."** Naming the sponsor in the copy line
fires R-14 for the same reason. Operational wording: "This issue also reports on the
sponsor." (§6.5).

**A-3 — the footer.** The plan's footer sentence ("takes no payment for editorial
coverage, and no sponsor sees an issue before it is sent") is not part of the
canonical 466-character disclosure. The disclosure is compared byte for byte
(R-13), so adding that sentence inside the disclosure block fails the gate; a parity
failure follows on all three artefacts (R-16). Sponsored issues carry the promise in
the slot copy; unsold issues do not state it at all. Launch checklist item 4 exists
to force an explicit decision on this before issue 1.

**A-4 — the Radar CTA block.** The plan puts a three-line Radar CTA at the foot of
every issue. The renderer has no promotional block and the lint has no carve-out for
one. The free issue ships without it; Radar cannot launch until the renderer and the
lint support a labelled promo block the way they support the sponsor slot.

**A-5 — the slot file's fields.** The plan's slot JSON carries headline, body, CTA,
logo and URL. The renderer prints name + one line. Sell what the email can show
(§6.6).

**A-6 — COI-1 and COI-2 are not lint rules.** The plan calls them "the canonical lint
rule ids"; the lint has 22 rules and none is named COI. The machine rule for
sponsorship is R-14. COI-1 is implemented by `tools/apply_sponsor.py`'s item-digest
guard, COI-2 by R-14 plus the human review — which is stronger than a naming
convention, but it should be described accurately.

## Appendix D — why the review fits in 30 minutes

| Task | Count | Unit | Total |
|---|---|---|---|
| open, orient, subject | 1 | 2 min | 2 |
| selection sanity | 1 | 3 min | 3 |
| factual spot-check | 8 | 1.5 min | 12 |
| compliance read | 1 | 3 min | 3 |
| verdict + sign-off | 1 | 2 min | 2 |
| campaign paste, test, schedule | 1 | 4 min | 4 |
| post-send check | 1 | 2 min | 2 |
| ledger row | 1 | 2 min | 2 |
| **total** | | | **30** |

The numbers that make it hold: eight items, 90 seconds each, one link per item, no
re-reading of the whole issue. If the issue grows to ten items the spot-check block
grows to 15 minutes and the budget breaks — which is why the count stays at eight and
why a thin week ships six.

## Appendix E — the materials scope gate

**What it is.** `nmb.relevance.has_materials_signal` decides whether a record is
about a material at all. It is not a ranking feature: a candidate that fails it is
ineligible, and no score can promote it (`nmb/score.py::eligibility_problems`). The
primary-source test and this one are the two hard gates.

**Why it exists.** The first assembled run of the 2026-W49 week selected eight items,
three of which were not materials: door-lock cylinders for a school, container
adapters, and marine fuel. All three arrived through a generic CPV category —
"construction structures and materials; auxiliary products to construction" is shared
with everything else a municipality buys — and all three scored above the selection
floor. An issue with a school locksmith tender in it is not a materials briefing, and
a reader who sees one cancels.

**How it decides.** In order:

1. Bracketed asides are removed ("(excl. glasses)", "(except electric apparatus)") —
   a CPV's parenthesis is an exclusion, not the goods.
2. A materials word must stand as a whole word, with a plural or inflection suffix
   and an optional Nordic compound stem in front: `plastic`/`plastics`,
   `recycl`/`recycling`, `bromssand` is sand. This is stricter than the scorer,
   which matches prefixes and therefore reads `pet` out of "Petroleum".
3. The purchase subject must be a sector category: no CPV at all (a rule, a funding
   call, a capacity announcement) needs the text to carry the material; a sector CPV
   needs a materials word or a category that *is* the material; any other CPV is out,
   however many material words its summary holds.

`REG` and `FUND` items are exempt from step 3 — a rule change or a funding call is a
sector-level event, and the collector only files those it recognised as such.

**What it rejected on 2026-W49** (kept, because the reasoning is the point): door-lock
cylinders (generic CPV, no materials word), container adapters (transport CPV),
marine gas oil (fuel CPV, `pet` does not match "Petroleum"), dental instruments in
stainless steel (medical CPV), lab equipment ("excl. glasses"), litter collection
(service CPV), HVAC/electrical trade goods (generic CPV, no materials word). Kept:
two aggregates frameworks, water-treatment chemicals, distance-heating pipes,
industrial machinery, brake sand. 65 candidates → 6 items.

**A short issue is a signal, not a fault.** The gate prefers four honest items to
eight padded ones. If a week fills to fewer than six, the cause is coverage, not the
gate: read `out/scoring.json` → `rejected[]` and count the reasons beginning "no
materials signal". On 2026-W49 that number is **56** of 65 candidates, with 3 more
below the selection floor, leaving 6 items; the missing buckets are `REG`, `CAPEX` and
`FUND` — none of which TED supplies. See Appendix F.

**To change the scope.** Edit `MATERIAL_GROUPS` or `MATERIALS_CPV` in
`nmb/relevance.py` and add a vector to `tests/test_scope_gate.py`. Do not relax the
matcher to admit one item; add the word the notice actually used.

## Appendix F — source coverage (EUR-Lex added 2026-11-30, task t_a6ec7506)

**Issue 1 was procurement-only because TED was the only live source.** TED is a
tender database; it cannot carry a rule change. `REG` is the bucket the brief is
premised on, so a TED-only issue would misrepresent the product. A regulation
source now exists and is live.

| Source | State on 2026-11-30 | What unblocks it |
|---|---|---|
| TED (EU) | live, unauthenticated, 66 notices for 2026-W49, 331 for 2026-W48 | — |
| EUR-Lex / Cellar (EU) | **live**, unauthenticated SPARQL; 41 sector-3 works in 2026-W48, 26 with an English title, 2 materials acts collected | — |
| Doffin (NO) | clean skip, `DOFFIN_AZURE_KEY` unset; HTTP 401 without a key, verified | free Azure subscription key from <https://dof-notices-prod-api.developer.azure-api.net/> |
| ECHA | HTTP 403 to the stdlib client, queued in `manual_review` | a browser-capable fetch, or an allowed alternate endpoint |
| Nordic funding calls | not implemented | a collector for national programme pages |

**What the EUR-Lex source does.** `nmb/sources/eurlex.py` runs two Cellar queries:
a cheap date scan of sector-3 works in the week (`cdm:work_date_document`) and a
title query for the named works only (English expression). It keeps acts whose
English title carries a materials or substance-control signal, drops corrigenda
(16 of the 41 W48 works were corrigenda) and drops foreign-policy or institutional
acts that merely contain a material word. Items are `category_hint: "regulation"`
by construction, so no keyword rule can move them out of `REG`.

**Date semantics.** The date used is the date printed on the act
(`cdm:work_date_document`). Cellar does not populate `cdm:work_date_publication`
or the OJ-resource publication date for recent acts. The printed OJ day can be one
later than the act's own date (2026/2593: document date 25.11.2026, OJ L of
26.11.2026). The brief files an act by the date on its face; a boundary Sunday can
therefore sit in either of two weeks.

**2026-W48 evidence (live, 2026-11-30).** `python -m nmb.collect --week 2026-W48
--sources ted,eurlex` → TED `fetched=331 new=0 dup=331`; EUR-Lex `ok fetched=41
new=2 dup=0 skipped=39` (`not_materials=23 corrigenda=16`). The two REG items are
2026/2593 (Commission Regulation amending Annex XVII of REACH as regards creosote)
and 2026/2626 (cancelling a biocidal-product authorisation). Re-running added zero
rows and produced a byte-identical `candidates.json`. The pipeline then selected
both — 8 items, 6 `PROC` + 2 `REG`, lint `pass 0 fail 0 warn` — so the issue is no
longer procurement-only.

**2026-W49 evidence (live, 2026-11-30).** The same command for the current week
reports EUR-Lex `no_acts` with a NOTE, not an error: Cellar had no sector-3 act
dated 2026-11-30..2026-12-06 yet, because the Official Journal is indexed with a
lag (latest indexed act that day: 2026-11-27). Doffin skipped without a key and
ECHA stayed blocked. **A week is only launchable once its OJ has been indexed**:
re-run `--sources eurlex` after the OJ is published, and check the `eurlex` line
before signing off.

**Still missing:** a non-TED procurement source (Doffin, needs the free key) and
`FUND`/`CAPEX`. Neither blocks a launch that carries regulation, but a week with
one REG item and six PROC items is thin: check the bucket mix in `scoring.json`
before calling the issue representative.
