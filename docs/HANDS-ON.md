# Hands-on: from a clean clone to issue 1

Written for the owner, not for a developer. Every command below was run on this machine on 2026-12-05 and the output
shown is what it actually printed. Items that need your credentials are marked **YOU** and are the only ones that cannot
be done for you.

Run everything from the repository root, in git-bash.

---

## A. What already works, with no key at all

### 1. Collect a week from TED

```bash
python -m nmb.collect --week 2026-W49 --db data/nmb.sqlite --out out/candidates.json --sources ted
```

Measured output on 2026-12-05:

```
  ted     ok             fetched=316  new=315  dup=1    skipped=0
Candidates for 2026-W49: 315 written to out/candidates.json
DB totals: items=315 raw_items=316 manual_review=0
```

TED needs no credentials. One notice was dropped as a duplicate because its normalised title and date already matched
another record — that is the dedupe working, not an error.

### 2. Prove the collector is idempotent

Run the same command a second time. Nothing new should appear, and the candidate file must not change at all:

```bash
sha256sum out/candidates.json          # before
python -m nmb.collect --week 2026-W49 --db data/nmb.sqlite --out out/candidates.json --sources ted
sha256sum out/candidates.json          # after  -> identical
```

Measured: `DB totals: items=315` unchanged, file hash identical before and after (`9ad09d6e126052c5…`). A collector that
grows its own corpus on every run is the failure this check catches.

### 3. Render an issue and let the gate judge it

```bash
python -m nmb.pipeline --candidates out/candidates.json --out out/issue --count 8
```

Measured:

```
  2026-12-09-01 [PROC] 0.580 (template) Norway - Chemical products: Purchase and delivery of iron and aluminium …
  …
lint: pass - 0 fail, 0 warn
wrote issue.md / issue.html / issue.json
audit: out/issue/scoring.json
```

So the product can produce a complete, lint-clean issue **today**, from TED alone. Doffin and ECHA add coverage, not
existence.

---

## B. The four things that are yours

### 1. The Doffin key — **YOU**, about 20 minutes

Doffin is Norway's notice database and its API needs a free Azure subscription key.

1. Open <https://api.doffin.no> and subscribe to the **Doffin public** product with the Azure account you already have.
2. Copy the **primary** key from the portal (the secondary is for rotation; using it is fine, just be consistent).
3. In git-bash: `setx DOFFIN_AZURE_KEY "the-key"` — then **close and reopen the shell**, because `setx` does not reach
   the one you have open.
4. `python -c "import os;print(bool(os.environ.get('DOFFIN_AZURE_KEY')))"` must print `True`.
5. Re-run the collector in step A.1 **without** `--sources ted`. Done when the line reads `doffin  ok`, and when the
   Norwegian notices you already get through TED appear **once** — TED and Doffin overlap, and the collector stores an
   overlapping notice once.

If Doffin returns 401/403 with the key set, the key has expired or the endpoint moved. Ship without Doffin and renew it;
never add Norwegian notices by hand.

### 2. The ECHA decision — **YOU**, 10 minutes

```bash
python -c "import sqlite3; [print(r) for r in sqlite3.connect('data/nmb.sqlite').execute('select week,source,source_url,reason from manual_review order by id')]"
```

Open one of those URLs in a browser and write down whether it loads. 403 is the expected answer. The decision is then a
sentence in `docs/editorial-policy.md`: **issue 1 ships without ECHA items, and no ECHA item is ever written by hand.**
That sentence is what stops a future you from quietly filling the gap from memory.

### 3. A real classification defect, found and fixed — *done 2026-12-05*

Item 04 of the first rendered issue was a university purchase of a laser microdissection system, drafted as a
market-structure change:

```
  2026-12-09-04 [STRUCT] 0.510 … Laboratory, optical and precision equipments (excl. glasses)
```

The notice text is *"Statsbygg intends to enter into a contract with Ortomedic AS for the acquisition of a Leica LMD7
laser microdissection system … without a prior call for competition."* The classifier matched the bare phrase
`acquisition of` in `nmb/taxonomy.py` on a **purchase of equipment**, so the item carried a paragraph about
competition-authority case files that do not exist.

Fixed by narrowing the rule: an acquisition now counts only when its object names a business, operations, shares, a
stake, a subsidiary, a division or assets, or a legal-form entity (`GmbH`, `AG`, `AB`, `ASA`, `Oy`, `A/S`, `NV`, `BV`,
`plc`, `Ltd`, `Inc`). Two tests hold it: the real notice must classify as `procurement`, and "acquisition of Norrland
Kemi AB" must still classify as `market_structure`. The whole suite (312 tests) passes, and a fresh collection now
renders eight `[PROC]` items with `lint: pass - 0 fail, 0 warn`.

**One editorial question is left open, and it is yours.** With the false bucket gone, that notice no longer appears in
the issue at all — because `PROC` carries the lowest score weight (0.06 against 0.22 for `STRUCT`) and the item falls
below the cut. But a negotiated procedure **without prior publication** is a contract being handed to a named supplier
right now, which is arguably the most actionable thing in the week. Either it earns its own bucket (a direct award) or
`PROC` needs a sub-signal for non-competitive procedures. That is a product decision, not a bug, and it should be written
into `docs/editorial-policy.md` before issue 1 ships.

### 4. Pick the eight — **YOU only**

The pipeline ranks; it does not judge relevance for a reader who knows the industry. Read `out/issue/issue.md`, decide
which items you would actually send, and write down why the ones you drop were dropped. That reasoning is the editorial
policy, and it is the part of this product no scraper can copy.

---

## C. When all four are ticked

`docs/launch-checklist.md` is the list; each box has a done-when that is evidence. Then issue 1 is a real send, and the
ledger starts. Nothing here waits on a language model, a GPU or a paid API.
