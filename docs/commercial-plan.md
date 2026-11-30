# Nordic Materials Brief — commercial plan

**v1.0 · owner-operated · effective issue 1.** One free weekly issue builds the list; one sponsor slot per issue and one paid tier ("Radar") fund it. Rules: one sponsor per issue, one published price per tier, no comparison or ranking anywhere in the product. **[B]** = number from the brief · **[N]** = introduced here, reason given · **[R]** = revises the brief, reason given. Audit: §7.

## 1. "Verified subscriber" — the only count ever quoted

Every commercial number, including the kill test, reads `verified_subscribers`. Not the list tool's "total contacts", not signups, not open-based estimates. A record counts if **all six** hold at 23:59 CET on the issue's `send_date`:

| # | Condition |
|---|---|
| V1 | **Double opt-in confirmed** — owner clicked the confirmation link within 7 days. Unconfirmed → `pending`, excluded, deleted after 30 days. |
| V2 | **Delivered at least once** — no hard bounce on any send, not suppressed. |
| V3 | **Non-role address** — local part is not and does not start with: `info, sales, office, admin, contact, hello, post, mail, epost, team, support, kundeservice, ordre, faktura, no-reply, noreply, newsletter, presse`. `procurement@` / `innkjop@` are role addresses → excluded. |
| V4 | **Deduplicated** — lowercased, trimmed, `+tag` ignored, collapsed to earliest confirmed record. One person = one record; two real people at one company = two records. |
| V5 | **Not disposable or internal** — no disposable-mailbox domains, no owner/test/alias addresses. Freemail counts; it is a person. |
| V6 | **Still subscribed** — no unsubscribe, complaint or manual removal. |

Pending, bounced, unsubscribed, role, duplicate and forwarded copies never count. A subscriber who never opens still counts: the number measures reach, not attention.

## 2. Sponsorship slot

**Supply — one sponsor per issue.** No co-sponsorship, no second slot, no house ad in the slot, no sponsored item. An unsold slot is fine; two sold slots are not.

**Mechanics.** Fixed anchor: directly beneath the masthead, above item 1. Copy lives in `sponsor_slot.<issue>.json` and is merged by the renderer **after** scoring and commentary are frozen; the scoring step has no read access to that file. Sponsorship is structurally unable to reach item selection, not merely told not to. *(COI-1 — control id, not a lint rule; the machine rule for sponsorship is R-14 and COI-1 itself is the item-digest guard in `tools/apply_sponsor.py`. See Amendment 6.)*

**Caps — what the email can actually show.** Sponsor name ≤80 characters · copy one line ≤320 characters · no other imagery · no HTML/CSS beyond the template. The slot is two lines: the enforced label and the copy line. Prohibited: superlatives or comparisons against competitors or other materials, rankings, recommendations, unsubstantiated claims, anything addressed to a named individual. A headline, a call to action, a logo and a tracked link are **not sold** until the renderer and the gate support them (Amendment 5): the plan priced a slot the email could not print, and selling an unrendered field is a promise the artefact breaks.

**Editorial boundary — a rule, not a preference.** *(COI-2)* Sponsorship is never an input to item selection, ordering, item count, length or commentary. No copy approval, no pre-send preview, no veto, no post-send edit, no softening or removal of an item a sponsor dislikes — a sponsor who asks for any of these is declined and the slot is not sold. If a sponsor's own public announcement qualifies as an item on identical terms it runs unchanged and the sponsor pays nothing extra; if it does not qualify, the sponsorship does not make it qualify. If a sponsor appears in editorial in the same issue, the slot copy gains one clause: *"Paid placement. This issue also reports on the sponsor."* — never the company name, because naming it a second time fails the pre-send gate (R-14, see Amendment 1).

**Labelling — exact strings, enforced by the gate.** Slot label, above the sponsor copy, ≥12 px, body weight, template colour (never the sponsor's), on two lines with no substitution:

```
Sponsored: {Sponsor}
Paid placement. One sponsor per issue. This slot does not affect which items we select or what we say about them.
```

The first line is fixed by R-14: the literal, case-sensitive string `Sponsored: <name>` must appear exactly once, outside every editorial item, and the sponsor's name must appear nowhere else — not in the copy, not in a headline, not in a subject line, not in a logo alt text. Footer, every issue, sponsored or not: the canonical standing disclosure from `editorial-policy.md` §5 (466 characters, published byte for byte, and the only footer text permitted). It already states the owner's industry role, that sponsored placements are labelled and never appear inside a news item, and that commentary is AI-drafted and reviewed before sending; R-13 fails the build on any second footer sentence, so the promise lives there and not in a second paragraph. *(Amendment 2 and 3.)*

**Price ladder.** Benchmark 1,500–2,500 SEK per issue at 1,000–2,500 subscribers **[B]** → **1,500** SEK at 1,000–1,499 · **2,000** at 1,500–1,999 · **2,500** at 2,000–2,500. **Founder rate 900 SEK, max three issues, only below 1,000 subscribers [N].** At 300 subscribers 900 SEK is 3.00 SEK per subscriber-issue against the benchmark's implied 1.50 at 1,000 — a premium CPM on purpose, because the honest-CPM price of 225 SEK would not clear a sponsor's own approval and could not be sold at all. What is sold beyond reach is scarcity: one slot, four countries, no competitor alongside. **[R]** the brief prices the slot only from 1,000 subscribers; below that we sell at the founder rate rather than not sell, because the kill test needs sponsor interest to be *measurable* at 150.

**Terms.** Invoiced on the send date, 14 days, single issue, no auto-renewal. Issue not sent → no invoice, prepayment carried to the next sent issue. The sponsor gets one post-send aggregate report (recipients, opens, slot-link clicks) and never subscriber-level data.

## 3. Radar — the paid tier

**490 SEK/month, or 4,900 SEK/year (ten months) [N]; founding-member price 390 SEK/month for the first 25 paying subscribers, held 12 months.** 490 is mid-band **[B]** (300–800) and under the 500 SEK line at which many Nordic managers can expense a subscription without a purchase order — not at 300, because a consumer-sized price turns a scope conversation into a value conversation.

**What Radar adds — vertical and timing, not features:** (1) **your material families, not ours** — at signup the subscriber declares 1–3 of metals / polymers-composites / battery materials / coatings-adhesives / ceramics-glass / recycling and secondary raw materials, plus a role; Radar filters the same weekly candidate set to those with no item cap, where the free issue is capped at 6–8 items chosen for sector-wide breadth; (2) **the near-misses** — items below the free-issue cut still ship, each with one line on why it scored where it did; (3) **closing dates as a list** — every open call, procurement and consultation with a deadline, sorted by date, with materials scope; (4) **seventeen hours of lead** — Tuesday 15:00 CET against Wednesday 08:00 CET; (5) **the quarterly vertical read** — which regulation is moving in your material family and the next compliance date, from the same corpus, no new research. **Deliberately absent:** API, seats, dashboard, custom alerts, archive search — a prospect asking for those wants a database, and the honest answer is Mercell. Radar must add ≤10 minutes per issue; if it needs more, a Radar section is cut, never the free issue's review time.

**Positioning against Mercell** (their Norwegian pricing page, read 2026-11-30): Local **1,935** · National **3,770** · Business Plus **5,310** NOK/month **[B, verified unchanged]** ≈ **2,030 / 3,954 / 5,570 SEK** at 1.0489 SEK/NOK (ECB, 2026-11-27) **[N]**. Radar at 490 is 24% of their entry tier and 8.8% of their top tier.

**Radar is not a cheaper Mercell.** Mercell monitors published tenders: one county or the whole country, per user, 12-month term, with historical awards, competitor win rates, expiring contracts and sales leads. Radar reports materials regulation (REACH/SVHC, RoHS, ELV, CBAM, ESPR), standards, capacity and investment, funding and market structure across Sweden, Norway, Denmark and Finland in English, filtered by material family, interpreted in ~150 words **[B]** per item. A buyer who must find and bid on tenders in their county needs Mercell; Radar does not replace it, and the one-pager says so. A buyer who needs to know what changed in materials regulation and supply this week has no product today — Mercell does not cover it. The price gap is a consequence, not the pitch: narrower scope, lower price. The claim is **vertical depth in one material family plus four-country Nordic coverage**, which a general tender database cannot produce because selection here is a materials judgement, not a keyword filter.

## 4. Funnel

Free weekly issue, Wednesday 08:00 CET **[B]**, builds the list. One CTA block at the foot of every issue — the same three lines weekly, no other promotion: `Radar: this issue, filtered to your material families, with the closing dates, Tuesday 15:00 CET. 14 days free, no card.` **Not shipped yet:** the renderer has no labelled promotional block and the gate has no carve-out for one, so issues 1..n carry no Radar CTA until that block exists (Amendment 4). The free issue is the list-building product on its own; Radar is sold into the warm list, which cannot exist before the first issues do.

1. **Signup** — one field, double opt-in. Material families and role are asked on the confirmation page, not in the form; the address is the ask.
2. **Trial** — 14 days **[N]**, no card, one per address, sized so two Tuesday Radar sends fall inside it.
3. **Conversion ask** — day 12, one email, one paragraph: what the trial covered, then 490 SEK/month or 4,900 SEK/year, cancel any time. No discount, no countdown, no second chase.
4. **Paid** — monthly card, cancel any time, no contract. Annual offered, never pushed.
5. **Churn** — the cancel reason is read every time. "Not relevant to my materials" means the declared families were wrong: fix the signup question, not the price.

**Sponsor outreach trigger: the issue after verified subscribers reach 150** — deliberately the same line as the kill test, so there is never a window where the list is too small to approach a sponsor but large enough to survive the kill test on sponsor interest. Below 150: inbound only, and a reply counts from issue 1. At 150+: one outbound approach per week to a named person at a named company from a fixed 20-company prospect list, standard one-pager, founder rate quoted. Sponsor interest is created only by a reply, never by a send.

## 5. Kill criteria — two ledger cells

**Decision date:** the send date of issue 12, the 12th issue actually sent — skipped weeks do not count. If fewer than 12 issues have been sent by week 26 after issue 1, the test runs on that date against the latest ledger row.

```
K1 = verified_subscribers[issue == 12] < 150
K2 = sponsor_qualified_cumulative[issue == 12] == 0
STOP = K1 AND K2
```

**Sponsor conversation** (`sponsor_conversations_*`): a non-automated reply from a named person at a named company mentioning sponsorship, advertising or a slot — inbound or replying to our outreach. Not counted: auto-replies, out-of-office, bounces, "great issue" with no sponsorship ask, an approach with no reply. **Qualified** (`sponsor_qualified_*`): that reply requests **one of exactly four things** — rate card, media kit/audience numbers, available issue dates, or a call. A "not now, revisit later" decline is a conversation and not qualified. Closed list; no judgement at evaluation time. **[R]** the brief's "zero sponsor interest" is defined this way because "interest" left open is the one number that could be argued either way at the decision meeting.

**Post-mortem**, within 14 days of a STOP, sections in this order, none omitted: (1) what shipped — issues, dates, sources, items per issue; (2) verified subscriber curve by issue, split by acquisition channel; (3) engagement, noting explicitly where measurement was unavailable or machine-inflated; (4) sponsor interest log — conversations, qualified, price quoted, outcome; (5) Radar funnel — trials, conversions, churn reasons; (6) falsified hypotheses, one line each naming the ledger row that disproves it; (7) what is kept, and the three conditions under which it restarts. **On STOP** the engine is kept — collectors, dedupe, lint, renderer maintained at zero send cost, no issue sent — and the list gets one final email saying the brief is stopping and why. **Watch item, not a kill criterion:** fewer than 5 Radar trials started by issue 12 means Radar is re-scoped before issue 13; it stops nothing and does not satisfy K2.

## 6. Ledger — `docs/issue-ledger.csv`

One row per **sent** issue, written before the next issue is sent. Fields: `issue_no, send_date, verified_subscribers, new_verified, unsubscribes, sponsor_status, sponsor_conversations_new, sponsor_qualified_new, sponsor_conversations_cumulative, sponsor_qualified_cumulative, sponsor_revenue_sek, slot_rate_quoted_sek, sponsor_link_clicks, radar_trials_started, radar_paid_conversions, radar_paid_active, radar_mrr_sek, open_rate_pct, click_rate_pct, engagement_source, notes`. `verified_subscribers` = the §1 count at 23:59 CET on `send_date`. `sponsor_status` ∈ `none | founder | paid`. Cumulative columns must equal their own previous value plus this issue's `_new` value — validated, not trusted. Open/click are recorded only with `engagement_source` naming the tool and whether opens include machine opens (Apple MPP); they are directional and **never** a kill variable. Blank means "not available", never zero — except where zero is the truth. `radar_mrr_sek` is month-end recurring revenue, not cash.

## 7. Numbers audit

| Number | Source | Status |
|---|---|---|
| 1,500–2,500 SEK/issue | brief | **used** as list ladder (§2) |
| 1,000–2,500 subscribers | brief | **used** as ladder brackets; founder rate added below 1,000 **[R]** (§2) |
| 900 SEK founder rate | new | absolute-price rationale in §2 |
| 300–800 SEK/month | brief | **used** as band; 490 chosen, 390 founding-member (§3) |
| 1,935–5,310 NOK/month | brief | **verified unchanged** on Mercell's page 2026-11-30 |
| 2,030 / 3,954 / 5,570 SEK | new | 1.0489 SEK/NOK, ECB 2026-11-27 |
| 12 issues | brief | **used**; 12th sent, skipped weeks excluded, week-26 stall rule **[N]** (§5) |
| 150 verified subscribers | brief | **used** unchanged and reused as the outreach trigger (§4) |
| zero sponsor interest | brief | **revised** to the closed four-request definition **[R]** (§5) |
| 14-day trial | new | sized to hold two Tuesday sends (§4) |
| ≤30 min owner time | brief | **used**; Radar capped at +10 min to protect it (§3) |
| Tue 07:00 / Wed 08:00 CET | brief | **used**; Radar at Tue 15:00 (§3) |
| ~150 words per item | brief | **used** (§3) |

Nothing from the brief is left unused. `COI-1` (structural separation) and `COI-2` (editorial independence) are **control ids, not lint rule ids** — the gate has 22 rules and none is named COI; the machine rule is R-14, COI-1 is the item-digest guard in `tools/apply_sponsor.py`, and COI-2 is R-14 plus the human review (Amendment 6).

## 8. Amendments — where the plan was overruled by the gate

The pre-send gate is a hard constraint from the brief: it fails the build on a conflict-of-interest or sourcing violation. Where the plan's printed text could not pass it, the gate wins and the plan changes here. Each amendment names what moved and why, so a reader can tell a later edit from a silent one. All six were verified against the live artefacts on 2026-11-30.

1. **Slot label.** Was `SPONSORED · Paid placement by {Sponsor}. …`; now the two lines in §2. R-14 requires the literal `Sponsored: <name>` once outside every item, and fails on the name appearing a second time — `Paid placement by {Sponsor}` supplied that second occurrence. Demonstrated on the 2026-12-09 issue: the old string produces **four** R-14 failures (two per artefact — label missing, then name repeated outside a labelled block); the enforced two-line label produces none.
2. **Sponsor-in-editorial clause.** Was `"This issue also reports on {Sponsor}."`; now `"Paid placement. This issue also reports on the sponsor."` Same reason: the name cannot repeat outside the label.
3. **Footer sentence.** Was a second sentence about the owner's role and no-payment. Removed. The canonical 466-character disclosure is compared byte for byte (R-13) and is the only footer the gate allows; it already makes the owner's-role and sponsor-separation statements. "No sponsor sees an issue before it is sent" survives as an operating rule in §2 (no pre-send preview), not as a footer.
4. **Radar CTA block.** Deferred, not deleted. No labelled promotional block exists in the renderer and no lint carve-out exists for one, so no issue can carry it yet. Radar cannot launch before that block ships; the free issue does not depend on it.
5. **Slot fields.** The plan's headline, CTA, logo and tracked link are **not sold**. The renderer prints the label and one copy line. A priced field the email cannot render is a broken promise, so the slot is sold as labelled placement, not as a display ad.
6. **COI-1 / COI-2 naming.** Described as control ids with named implementations (§7), because calling them lint rule ids misdirects anyone reading the gate's output.

Two items in this section are still open for the owner: whether to accept the canonical disclosure as the whole footer (item 3), and whether to fund a renderer promo block so Radar can sell (item 4, item 5).
