# Launch checklist — Nordic Materials Brief

Tick every box before issue 1. Each box has a **done-when** that is evidence, not a
feeling: a command's output, a file that exists, or a decision written down with a
date. Items 1–5 are mandatory; 6–9 are the ones that are cheap now and expensive to
discover after the first send.

Run the commands from the repository root. Recipe: `docs/runbook.md`.

---

## 1. Collector credentials and access

- [ ] **`DOFFIN_AZURE_KEY` is set** with the free Azure subscription key (README §2).
  - Done when: `python -c "import os;print(bool(os.environ.get('DOFFIN_AZURE_KEY')))"`
    prints `True` in the shell that will run the collector, and
    `python -m nmb.collect --week <YYYY-Www>` prints
    `doffin  ok` instead of `skipped_no_key`.
- [ ] **TED is reachable with no credentials.**
  - Done when: the collector's TED line reads `ted ok` and exits 0.
- [ ] **ECHA behaviour is understood, not "fixed".**
  - Done when: you have opened one of the queued `manual_review` URLs in a browser
    and written down whether it loads (`python -c "import sqlite3; c=sqlite3.connect('data/nmb.sqlite'); [print(r) for r in c.execute('select week,source,source_url,reason from manual_review order by id')]"`).
    403 is expected; what matters is that you know the issue ships without ECHA items
    and that you never hand-write one (runbook §5.1).
- [ ] **A clean re-run is a no-op.**
  - Done when: a second identical `python -m nmb.collect --week <same week>` writes
    zero new rows and a byte-identical `out/candidates.json`.

## 2. Lint green on a dry run

- [ ] **The suite passes.**
  - Done when: `python -m unittest discover -s tests -t .` ends `OK`, with no skips
    other than the live-set one.
- [ ] **A full pipeline run is green end to end.**
  - Done when:
    `python -m nmb.pipeline --candidates out/candidates.json --out out --count 8`
    exits 0 and prints `lint: pass - 0 fail 0 warn`.
- [ ] **The gate blocks when it should.**
  - Done when: `python -m nmb.lint` on the repository's seeded fixtures returns exit
    1 for `F-01`…`F-18` and exit 0 for `F-00` and `S-00`
    (`tests/fixtures/lint/`). This is the difference between a gate and a decoration.
- [ ] **Exit 2 is not a pass.**
  - Done when: you have run the gate once with a missing artefact path and confirmed
    exit 2 and no `SUMMARY … exit=0` line (runbook §4.1).

## 3. Commercial plan and ledger initialised

- [ ] **The ledger exists with exactly 21 headers and no data rows.**
  - Done when: `head -1 docs/issue-ledger.csv` lists the 21 fields in
    commercial-plan §6 order and `wc -l docs/issue-ledger.csv` prints `1`.
- [ ] **The verified-subscriber definition has been read and accepted.**
  - Done when: you can state the six conditions V1–V6 without looking, and the list
    tool's export path is known (`data/subscribers/` is the destination).
- [ ] **The kill test is understood as two cells.**
  - Done when: you can write
    `STOP = verified_subscribers[12] < 150 AND sponsor_qualified_cumulative[12] == 0`
    and name the send date of issue 12 as the decision date.
- [ ] **The sponsor slot materials exist before the first sale.**
  - Done when: `out/sponsor_slot.<first-issue-date>.json` has been created as a dry
    run, `python tools/apply_sponsor.py --issue out/issue.json` has been run against
    it, and the audit says `items unchanged: True` with `lint: pass`. Use a
    placeholder sponsor name; do not send that build.

## 4. Disclosure wording approved

- [ ] **The canonical disclosure is approved by the owner.**
  - Done when: the owner has read the 466-character block in
    `docs/editorial-policy.md` (between its HTML-comment markers) **and** the footer
    sentence in `commercial-plan.md` §2, and has written one line in
    `out/launch-decisions.md` either "disclosure approved as written" or the amended
    wording with a date. This is the A-3 decision: the plan's extra promise ("takes
    no payment for editorial coverage, and no sponsor sees an issue before it is
    sent") is not in the canonical text, and appending it would fail R-13.
- [ ] **The disclosure survives rendering byte for byte.**
  - Done when: R-12 and R-13 are silent on a rendered issue and the disclosure is
    byte-identical in `issue.md`, `issue.html` and `issue.json` (runbook §3.4).

## 5. First issue dry-run reviewed end to end

- [ ] **One full issue has been reviewed with the real procedure, timed.**
  - Done when: the §3 blocks were followed on a rendered issue, the elapsed owner
    time was recorded in `out/launch-decisions.md`, and it was **≤ 30 minutes**.
    If it was more, the fix is the review procedure, not the cadence.
- [ ] **The sign-off file exists.**
  - Done when: `out/review-signoff.txt` has a line for the dry-run issue in the §3.5
    format.
- [ ] **The dry run was not sent to the list.**
  - Done when: the campaign was sent only to the owner's own address (or a 3-address
    test list), and the list tool shows no campaign sent to the audience.

## 6. Sending identity

- [ ] **The sending domain is authenticated** in the list tool (SPF and DKIM), so
  mail from the From address is not throttled or filed as spam.
  - Done when: the tool shows the domain as verified, and a test email to a Gmail
    address lands in the inbox with `spf=pass` and `dkim=pass` in the headers.
- [ ] **From name and address are the publication's**, not a personal mailbox.
- [ ] **The unsubscribe mechanism is present in a received copy** and does not
  displace the disclosure (runbook §7.4 check 4).

## 7. List tool configuration

- [ ] **Double opt-in is on** (V1 depends on it).
- [ ] **The signup form asks for the address only**; material families and role are
  asked on the confirmation page (commercial-plan §4).
- [ ] **A test audience exists** for dry runs, so a mistake cannot reach real
  subscribers.
- [ ] **The free-plan ceiling is known:** MailerLite's free plan was verified on
  2026-11-30 at 250 active subscribers and 2,500 emails per month, which covers the
  150-subscriber kill line. The date is recorded because plan limits change; re-check
  before issue 13.

## 8. Sponsor readiness

- [ ] **The rate ladder is written down** (1,500 / 2,000 / 2,500 SEK by subscriber
  band; founder rate 900 SEK, max three issues, only below 1,000 subscribers).
- [ ] **The slot copy template uses the enforced label wording** (runbook §6.3), not
  the plan's literal string, and you know why (Appendix C, A-1).
- [ ] **You know what you cannot sell yet:** no clickable CTA, no logo (Appendix C,
  A-5).

## 9. Calendar and access

- [ ] Recurring blocks: **Mon 16:30** build, **Tue 07:00–07:30** review,
  **Wed 08:00–08:15** send, **Wed 08:20–08:30** check and ledger.
- [ ] The repo, the list tool and the ledger are reachable from wherever the owner
  will actually be on a Tuesday morning (this is a phone problem as much as a laptop
  problem).
- [ ] Passwords/2FA for the list tool are in the owner's password manager, not in the
  repo.

---

**Sign-off.** Issue 1 may be built when §§1–5 are ticked. It may be **sent** when
§§1–7 are ticked and §4's approval line exists in `out/launch-decisions.md`.

| Date | Checked by | Sections complete | Signature |
|---|---|---|---|
| | | | |
