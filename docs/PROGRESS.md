# Saral – Progress

Each step links to its learning note. The planner updates this file at the end of every step. Work goes straight onto `main` — no step branches, issues, or PRs (step 001 is the one exception, from before that decision). Steps can be split further when they turn out to be bigger than expected.

## Status — updated 2026-10-30

> **Since 2026-10-29:** 017b-1 … 017b-6b (HNSW ef_search, best-cosine alias fusion, alias as the
> API default, one round trip, connection pool) and the **hosted Neon reload** (`49fe918`: privacy
> drops verified there, so the "hosted still holds them" line below is SUPERSEDED). 017b-7a ran
> the smoke answers under alias retrieval: 6 answered (was 4), 28 claims. **017b-7b judged them:
> u0 w0, the gate passes** (g17 p5 x6; 1 missed refusal, q03). The off-target claims point at
> corpus staleness (an MRP-era passport FAQ) more than at retrieval. **017h dropped that brochure**
> (rule 6, `superseded`; local 29,812 chunks): q07 now refuses honestly; q03 still refuses because
> a second document repeats the old fee table. **017i dropped that one too** (local 29,786): q03 now
> answers correctly from the 2083 charter, but the validator rejects it because the model wrote
> 34/66 as Nepali number words. **017j closed that gap as a safety fix** (rule 7d: numbers in
> words are rejected unless the source wrote them). **017k-1 added `answer_v2`** (digits verbatim,
> one pairing per claim; default still v1) and found single answer runs are noise: no sampling
> temperature is set. **017k-0 set it to 0** (also in the live API): answered/abstained is now
> identical across two runs (21/21), but v1 answers only 2/21 — one bad claim rejects a whole
> answer. **017l: the developer chose "retry once"** — one validator-guided repair (5 retries, 1
> served: q14, 0 wrong claims). **017k-2 promoted answer_v2** (temperature 0, retry on: answered
> 5 vs 3, grounded claims 16/13 vs 8, 0 wrong claims). Hosted not reloaded. **Next: the hard gate
> before 023 — IRD FAQ chunk 246's legacy-font text**, then the hosted reload, then deploy. **017m-1
> sized it:** real but small — ~31 chunks of `ird.gov.np/faq/` + 1 mofa. **017m-2 repaired it** with a
> developer-approved table (local 29,785 chunks; detector 17 -> 0). Next: 017d/017e, finish 019, hosted reload, 023.

> **Since 2026-10-22:** 018c (`POST /report`), 019d (real Home photos), 017-1 (66-question eval
> set, URL scorer), 017-2 (labels approved; baseline vector 22/47, alias 27/47; Romanized 2/16),
> and **017g (privacy, both halves)**: 50 more documents of third-party personal data (candidate
> lists, sanctions lists, staff transfer lists) out of the LOCAL index, 30,451 -> 29,827 chunks.
> **The hosted Neon DB has not been reloaded and still holds them.** Next: 017b retrieval tuning
> on the frozen 017-2 labels — first settle approximate-search noise (now ±2 questions/rebuild).
> The detail below is the 2026-10-22 snapshot.

> ### ⚠️ THE CRAWLED CORPUS NO LONGER EXISTS
>
> The `D:` drive failed on **2026-10-15**. The repo was re-cloned to `E:\Projects\Saral` and
> nothing committed was lost — `main` was already pushed through `09cb8cb`. But `data/` is
> gitignored, so **every crawled and processed file is gone**: `nepalpassport`, `ssf`, the partial
> `moha` and `nepalpolice` runs, and the one site that had been processed end to end. `data/raw`
> and `data/processed` are empty.
>
> **SUPERSEDED 2026-10-19:** both trees are full. The 011b re-crawl below rebuilt `data/raw`
> larger than it was before the failure (36,091 MB across 136,493 files), and **all 17 sites are
> now processed end to end through step 010b** — see "Processing is FINISHED" below. The drive
> failure cost time, not ground.
>
> Also rebuilt from scratch: `.venv`, `.env` (secrets re-entered), the Nepali `tessdata`, and the
> `immigration` + `election` CA intermediates. The local Postgres `saral` database lived on `C:`
> and survived — schema intact, `db.check_db` clean, 0 documents / 0 chunks, which is where it
> already stood. **No longer empty since 2026-10-20:** 013b loaded it to 8,701 documents and
> 36,644 chunks (308.6 MB). **Reloaded by 017a on 2026-10-21: 8,515 documents / 31,397 chunks,
> 368.2 MB** (423.8 MB before the cleanup).

**Phase 1: 32 of 37 steps done** (31→32 because **022 is now COMPLETE** as a frontend-only form; the UI steps 019–022 are done, 018c's endpoint is not).

> **The two step counts on this page measure different things — recounted and reconciled
> 2026-10-22, having looked contradictory for weeks.** This headline counts the **main numbered
> steps only**, summing the four section headers below: Setup 4/4 + Crawling and processing 18/19
> + RAG 5/7 + Website 1/7 = **28 of 37**. The RAG "/7" is 012, 013, 014, 015, 016, 017, 017b.
> The area table further down **also counts the repair sub-steps** (017a, 017a-2, 017c, 017d,
> 017e, 017f), which is why it reads **31 of 43**. Both are right; neither was ever labelled, so
> adding a repair step moved one number and not the other and looked like an arithmetic bug.
> **A new repair step does not change this headline's denominator** — 017f did not take it to 38.

Step 015 is COMPLETE as of 2026-10-20 — all six sub-steps
(015a keyword search, 015b-1 ranking cost, 015b-2 RRF fusion, 015b-3 the measurement, 015c-1 the
alias table, 015c-2 the alias measurement). Retrieval now works and has been measured honestly.
**016 is COMPLETE as of 2026-10-22** — all five sub-steps (016a-1, 016a-2, 016b-1, 016b-2, 016c);
this line said "in progress" until 2026-10-22 and was stale. The corpus
cleanup, numbered **017a**, is also done (2026-10-21, out of sequence at the developer's request):
the index went 36,644 -> 31,307 chunks and it bought **no measured retrieval gain**. All 13 held
documents were reviewed in **017a-2** (7 dropped, 6 queued for re-OCR), which also established
that **this eval carries +/-1 question of noise from an HNSW index rebuild alone** — so no
one-point claim on it means anything. **017c is COMPLETE as of 2026-10-21**, both sub-steps.
017c-1 corrected the figure this file had carried twice — the genuine footprint is **~11 documents
/ ~313 chunks**, not 17/306 or 16/354, neither of which could be reproduced — and 017c-2 shipped
the safety floor, taking the index to **30,894 chunks** (-413) with **0 OCR chunks touched**.
The index was **reloaded 2026-10-21** to 30,894 chunks / 363.5 MB, and the eval reads
**9/20 hit@5, unchanged on all three measures** — so 017c, like 017a, bought no measured retrieval
gain, on a set where 8 of 100 slots are unjudged and +/-1 question is noise. **016b is done (2026-10-21): the ask CLI and the first 21 live Gemini calls.** The gate passed
— q21 abstains — and the span rule survives contact with a real model: of 21 questions exactly
one failed grounding validation, and **that one failure was a fabricated verbatim span that a
plain substring test caught**. The one-call grounded pass rate is **4/21**, and 12 of the 17
abstentions say the sources do not cover the question at all, so **the bottleneck is retrieval,
not generation**. **016c confirmed that reading, on better evidence — see below.**

**016c is COMPLETE as of 2026-10-22** ([note](learning/016c-answer-quality.md)) — all six passes
as ONE step at the developer's request, **offline end to end: zero LLM calls and no prompt
change**. The 11 served claims judged against their full cited chunks read **g=7, p=2, x=2,
u=0, w=0**: the gate (zero ungrounded) passes, but that number alone would have misled, which is
why a fifth verdict code exists. The step's two holes are closed (number pairing, the arbitrary
span floor) and its deepest finding is one no automated rule we have can see: **a claim can be
faithful to its chunk and still be the wrong answer.** It also turned up a **privacy exposure
that is now step 017f** and a **measurement problem that undercuts 017b**. Next is 017's 50+
question eval set, then the website. Phase 2: 0 of 8.

**The repair work is scheduled, not optional (developer's call, 2026-10-21).** 017a and 017a-2
took 5,337 chunks out of the index because their text cannot answer anything; some of that is
real service content whose only defect is a broken text layer. **017c is done** (raw Preeti: **~11
documents / ~313 chunks** measured in 017c-1, quarantined by 017c-2's floor — quarantined, not
repaired). **017d** (re-OCR the 6 queued documents and the
Preeti documents conversion cannot save) and **017e** (triage the 102 damaged documents 017a
dropped, then OCR the high-value subset) all land **before 023 Deploy**. A dropped document is
not a repaired one. 017c-1 sharpened what 017d inherits: conversion machinery already exists and
**240 of its 244 sidecars are quarantined**, so re-OCR, not conversion, is the realistic route.

**What 015 settled, in one place.** Vector search is the default retrieval path: hit@5 **9/20** on the
smoke set. The vector+keyword hybrid was built, measured and **not shipped** (7/20 — worse). Alias
expansion over query variants is **directionally positive but unconfirmed** (10/20, precision@1 5→6,
MRR 0.327→0.375), resting on a single rescued question at a sample size where one question moves a
rate by 5 points. **No retrieval constant has been tuned**, deliberately: see 017b.

**The developer's decision, 2026-10-20: stop tuning retrieval and build what a citizen sees.** Day 11
of a one-month build had 26 of 35 Phase 1 steps done but **zero** of the 7 website steps, and the last
four retrieval sub-steps bought about one question of measurable gain. Retrieval tuning is now a
scheduled step (**017b**) that runs after the site is visible and **before 023 deploy**, when there
will be a 50+ question eval set that can actually resolve a 2-point change. Phase 3 (753 local levels + 77 DAOs) is out of
scope this month by decision, not by oversight.

## 017f is FINISHED, 2026-10-22 — index and git history both

**Scope:** done as ONE step at the developer's request, exceeding CLAUDE.md's ~5 file / ~200 line
guidance, as 016c also did. [Learning note](learning/017f-personal-data.md).

**The history half is done too (2026-10-22, developer's explicit go-ahead).** `git filter-repo
--invert-paths` over the four report paths removed **every historical version** of
`eval/reports/015b-hybrid.{json,md}` and `015c-alias.{json,md}`, then `git push --force origin main`
(`0aec66f` -> `a133da5`, all SHAs from `c4a4aec` onward rewritten). Verified by cloning the remote
fresh: the four paths appear in **no** commit, the only `PA#######` tokens left in any blob are the
11 synthetic test fixtures, and there are **no** `Passport no:` / `National identification no:` /
`a.k.a.:` hits anywhere. Path-scoped, never pattern-scoped: a `PA\d{7}` sweep would have scrubbed
numbers while leaving names, and would have rewritten the synthetic fixtures in
`tests/test_redact_reports.py` across all of history. Backups outside the repo: a mirror clone at
`E:\Projects\_saral_mirror_prerewrite_20261022.git` and `saral-all-refs.bundle`. **GitHub Support
ticket #4892028 was filed 2026-10-22, status Open**, asking for server-side garbage collection of
the unreachable objects and removal of cached views — a force-push only unlinks them; they stay
fetchable by SHA until GitHub's own collection runs. Support's own triage page confirmed the
request is the documented path and that no fork or `refs/pull` copies apply here. **Until that
ticket is actioned, the honest description is "removed from history, still recoverable by SHA",
not "deleted".**

> ### ⚠️ The four reports were NOT restored, because the redaction was too narrow
>
> The plan was to re-commit the redacted copies after the rewrite. Checking them first showed that
> **`scripts/redact_reports.py` had missed the sanctions documents entirely.** It redacts by ROSTER
> membership — the 64 documents with 3+ `PA#######` tokens — so the **5 UN sanctions documents were
> never in its set**, and their excerpts survived intact: names, aliases, nationalities, dates and
> **passport numbers in a different format** (a `Passport no:` label followed by nine digits) that
> `PA\d{7}` cannot see. 50 records in `015b-hybrid.json` alone referenced a rule-5 document.
> **"0 `PA#######` tokens" was never the same claim as "no personal data"**, and 017f's own
> working-tree redaction (`d7d13a6`) rested on exactly that conflation. The four files are therefore
> **deleted outright** rather than restored. They are regenerable eval reports, not source.
>
> - [ ] **carried: `scripts/redact_reports.py` still redacts by roster membership only.** Before it
>   is used again it must take the full rule-5 document set (roster + sanctions, 69 documents) and
>   match more than one passport format. Until then its output must not be treated as clean.
> - [x] **`eval/reports/016c-worksheet.md` deleted 2026-10-22** (developer's call). Gitignored and
>   never committed, so never exposed; it held the full roster text with 37 passport numbers. It was
>   the ONLY file on disk still containing a rule-5 document URL. Regenerable with `--worksheet`.

**What shipped.** Rule 5, `personal_data`, in `rag/selection.py`, applied after rule 4 and keyed on
`source_url`: a **roster** is a document any of whose chunks carries **3 or more DISTINCT
`PA#######` tokens** (64 documents); a **sanctions list** is a document any of whose chunks carries
both **`DOB:` and `POB:`, case-sensitive** (5 documents). Every chunk of a matching document is
dropped, and the rule overrides a damage hold and a `keep` verdict — there is no escape hatch for
personal data.

**Measured, and the books balance.** The cut is **exactly 69 documents / 443 chunks**, predicted
before the loader ran and matched to the unit: index **30,894 -> 30,451**, database 363.3 -> 357.7 MB,
`db.check_db` clean. After the reload: **0 roster chunks, 0 strict-rule sanctions chunks.** Suite
**1904 passed / 1 skipped**, `ruff check` clean apart from the pre-existing `BLE001` in
`processing/extract_docs_run.py`, review **APPROVE** with no must-fix.

**Retrieval cost: zero, and this time that is the expected result rather than a disappointment.**
The smoke set's top-5 source URLs are **byte-identical** before and after, and none of the 54
documents it retrieves was quarantined. Unlike 017a and 017c there was no accuracy/coverage trade to
weigh: a roster cannot answer a service question.

> ### The two personal-data counts measure different things — reconciled 2026-10-22
>
> This file carried **277 chunks / 72 documents** while `scripts/redact_reports.py` found **64**.
> Both were right. **277 / 72** is "any chunk with at least one `PA#######` token". **240 / 64** is
> the roster rule, 3+ distinct tokens, which is what `redact_reports.py` uses. Quarantining those 64
> documents **by URL** takes **365** chunks, not 240, because sibling slices of the same roster carry
> names and parents' names with no visible number. Add the 5 sanctions documents and the total is
> **69 documents / 443 chunks**. Neither figure was ever labelled, which is why they looked like a bug.

**Developer decision, 2026-10-22: the 8 documents carrying only 1-2 `PA#######` tokens are KEPT.**
The 3-token threshold is what spares them, and a test pins it so nobody "fixes" it later. The
residual risk, stated plainly rather than left implicit: **one or two passport numbers can still be
one real person's record.** This was a decision taken against the planner's recommendation to drop
them, and it can be revisited without touching the rule — only the threshold.

**The bookkeeping defect came back a third time.** The first implementation passed every test in
`tests/test_selection.py` while omitting rule 5 from `_print_selection` in `rag/embed_run.py`, so the
printed subtotals stopped reconciling with the kept count — **the identical omission 017c-2 made,
which left the subtotals 413 short.** What caught it within one run is that
`test_selection_report_subtotals_add_up_to_kept` builds its expectations from every `RULE_*` constant
in `vars(selection)`, so it fails automatically when a rule is added and the report line is not. Green
logic with broken bookkeeping is now this project's most repeated failure mode.

- [ ] **carried, PRIVACY, the detector has an unpinned edge:** `PA\d{7}` has no trailing boundary, so
  `PA12345678` matches as `PA1234567`. Eight-digit numbers that share their first seven digits
  **collapse into one distinct token**, so three of them would not trip the 3-token threshold. Today's
  corpus is entirely seven-digit so nothing is missed now; a test pins the behaviour. It is a silent
  failure mode if the format ever changes.
- [ ] **carried to 017, a tooling gap this step could not work around: a privacy problem found in a
  RETRIEVED-BUT-NOT-CITED chunk is un-auditable after the fact.** The planner could not reproduce
  016c's original sighting that q10's **rank-1** was a roster: `eval/reports/016b-answers.jsonl`
  records only **cited** sources and q10 abstained, so it has none, and the 016c worksheet records
  structured source lines only for the 11 **served** claims. Neither preserves the full top-5 of an
  abstention. The fix was verified by other means — 0 rosters remain in the index — **not** by
  reproducing the sighting, and that distinction belongs in the record.
- [ ] **still unsized, unchanged from 016c:** citizenship numbers, phone numbers, and name+date-of-birth
  tables with no `DOB:` marker. Size each pattern before deciding, the way 017c-1 sized raw Preeti.

## 016c is FINISHED, 2026-10-22 — the gate passes, and the number that passes it is not enough

**Scope:** all six passes of 016c's agenda as one step (developer's call, 2026-10-22), **offline
end to end — zero LLM calls, and `rag/prompts/answer_v1.md` is untouched**, so the 016b report
stays attributable to the same prompt version. Suite **1886 passed, 1 skipped**.

**The 11 claims the live model served, judged against the FULL text of every cited chunk:**

| | count |
|---|---|
| `g` grounded | **7** |
| `p` overstated or narrowed | **2** |
| `x` faithful to the chunk, wrong answer | **2** |
| `u` ungrounded | **0** |
| `w` recombined | **0** |

**The gate was "zero ungrounded claims" and it passes — and on its own that number would have
been misleading.** q13's two claims quote the cited chunk exactly ("By using Employer Portal you
can register the contributor" is verbatim Step 9), so they are not ungrounded. But Steps 6–11 of
that chunk address an **employer**, and the question was a citizen asking how *they* register:
served as the answer it sends a citizen to a portal they cannot log into. Hence a fifth verdict
code **`x`**, and a scorer line reading **"SHOULD NOT HAVE BEEN SERVED (u + x): 2"** so it cannot
hide behind a clean `u`. **016a-2's validator and the original four-code scale both compare claim
against chunk; neither can see question against answer.** That chunk is also degraded OCR of a
2021 newsletter's screenshots, so our only English SSF answer rested on it.

**Rule 3 was vindicated, against the planner's own argument.** The planner first cross-referenced
the 16 refusals against the existing retrieval verdicts, found **7** had an `r`-marked chunk in
the top 5, and argued on that basis for loosening rule 3. Reading the full chunks reversed it:
**all 8 refusals judged are correct (`c`), 0 missed.** q15 is the clearest — its `r` chunk really
is a section titled "Procedure of Obtaining Nepali Driving Licence", but for **foreign mission
officials and their spouses**, by note verbale. Answering from it would have produced exactly the
q13 defect. Rule 3 prevented an off-target answer. Recorded as a hypothesis the evidence killed.

**Pass B: presence is not pairing.** Rule 4 proves a span is present; rule 5 only asks whether a
number appears *somewhere* in a cited chunk, so a fee table satisfies it under any shuffle of its
own values — verified live against the real `immigration.gov.np` chunk. Three rules now:
**7a** span tightness (closes "$30 for 90 days", does **not** close the swap — a swapped claim
asserts the same five numbers, so the span is equally tight), **7b** one pairing per claim (kills
the swap), and **7c** ambiguous number reuse, which the reviewer found *after* 7a/7b shipped:
`"30 days costs $30"` passed both and is false. Method worth keeping: the reviewer's proposed
multiset fix was **tested and does not work** (claim and span are both `{30: 2}`), and two
positional designs were rejected at planning for needing a constant fitted to one example. What
worked was rejecting **by construction** — if a claim asserts the same number twice, label and
value cannot be told apart, so abstain.

**Pass C deleted a constant instead of tuning it.** 016b-2 carried "the span floor is a GUESS" as
something to tune. All 13 real model spans measured: the shortest is **32 characters / 4 tokens**
against a floor of 8, so **nothing had ever come within 24 characters of it** — the sample near
the boundary was zero and tuning would have been fitting noise. Replaced by a structural rule
(≥2 tokens, ≥1 carrying a letter or digit), which keeps the purpose and removes the cliff where
`रू. ५००` was rejected while `रु. १०००` passed.

**Pass D could not go where the carried note said.** The note proposed folding ब/व into `_norm`
"as it already folds whitespace", but `_norm` calls `normalise_for_search`, which runs at **load
time** to build `chunks.text_search`, with `chunks.text_search_tsv` a STORED generated column over
it. Changing it would desynchronise **30,894 stored rows** and need a full reload, so the fold is
local to `rag/answer.py`. Corpus evidence: `ब्यक्तिगत` 67 / `व्यक्तिगत` 971, `ब्यवसाय` 51 /
`व्यवसाय` 1330, `बिदेश` 120 / `विदेश` 1869.

**The measured cost, not presented as free.** Of the 11 served claims exactly **1** is now
rejected — q14's, which was **correct**. The developer accepted that explicitly: the validator
cannot verify a pairing, so abstaining is the safe direction. The other 10 are unaffected.

> ### ⚠️ 017b's planned sweep rests on marks this step found unreliable
>
> The retrieval verdicts are wrong in **both** directions. q01's rank-1 chunk is marked `p` yet
> produced five grounded claims that fully answer the question; q02, q10 and q15 are marked `r`
> yet answer nothing. The cause is in those files' own provenance: they were judged from
> **"title + office_name + up to 300 characters"**, and the relevant content often sits deeper.
> **hit@5 = 9/20 is therefore an undercount of unknown size**, and 017b's `RRF_K` / `FUSE_FETCH`
> sweep is scored against exactly these marks — so it would be fitting noise in both directions.
> This is a stronger reason to wait for 017's 50+ questions than the sample-size argument already
> recorded, and those questions must be judged from **full chunks**, not excerpts.

## 013a and 013b are FINISHED, 2026-10-20

**The local database holds the embedded corpus.** `python -m db.load_chunks --yes` fills it from the
vector cache in about 40 s, and every number below is measured, not estimated.

| | |
|---|---|
| documents / chunks | **8,701 / 36,644** |
| NULL or wrong-dimension embeddings | **0 / 0** |
| whole database | **308.6 MB** (predicted ~345 MB; CLAUDE.md alerts at 400, hosted cap 500) |
| `chunks` + its indexes | 293.9 MB — HNSW alone 94.4 MB, GIN full-text 39.8 MB |
| `documents` + its indexes | 6.4 MB |
| load / HNSW rebuild / ANALYZE | 27 s / 5 s / 6 s (Phase A verification 17 s) |
| top-5 cosine search | **59 ms**, and the planner really uses `idx_chunks_embedding_hnsw` (`Index Scan`, confirmed with `EXPLAIN ANALYZE`) against 99 ms exact and a 3–4 s Gemini call |
| tests | 1,447 passed, 1 skipped (the pre-existing `SARAL_RUN_MODEL_TESTS` gate) |

**013a, the overnight embedding run** (2026-10-19 22:49 → 2026-10-20 06:32, exit 0, verdict
`COMPLETE`): 36,240 distinct embedded strings cached, 768 of them already present from the pilot, so
35,472 were embedded that night with **0 failed batches**. It took **8 h 43 m**, well past the ~6.2 h
estimate, because `bge-m3` on this CPU at 6 threads sustained only **1.28 chunks/s / 516 tok/s** —
use that rate, not the estimate, to budget any future CPU re-embed. The cache is 36,240 rows /
162.2 MB at `data/embeddings/cache.sqlite`, content-addressed on the sha256 of the exact embedded
string, so re-chunking later only re-embeds what actually changed.

**013a still owes its learning note.** Commit `bbf75b8` landed without steps 5 and 6 of the per-step
loop, so there is no `docs/learning/013a-*.md` and this file said nothing about 013a until now. The
material is all here and in `rag/embed_run.py`; the note is an outstanding chore.

**What 013b decided, beyond loading rows:**
- **Verify before you truncate.** Phase A writes nothing and refuses the whole run on: a
  `content_hash` mapping to more than one `source_url` (or the reverse), chunks of one document
  disagreeing on a document-level field, a `chunk_index` that is not exactly 0..n-1, a vector
  missing from the cache or the wrong size, an unparseable `crawl_date`, an empty `office_name_ne`,
  or **any NUL in any string field** (008b's rule: a NUL is proof a character was lost, so it is
  never stripped). On today's corpus all of these pass, which is the point of checking.
- **One transaction for `DROP INDEX` + `TRUNCATE` + both `COPY`s**, because Postgres DDL is
  transactional, so a failure or Ctrl-C rolls back to the previous rows *with* their index. The slow
  `CREATE INDEX` is deliberately outside it, which makes "data committed, vector index missing" a
  real recoverable state — so the loader now **names** it and tells you to rerun. `db.migrate` will
  never repair it: migration 001 is already recorded and never runs again.
- **Migration 002** adds `citation_urls TEXT[]` and `office_name_en TEXT` to both tables, nullable.
  NULL `citation_urls` means "cite `source_url` alone" (~99% of rows, so NULL beats storing a
  one-element array 36,000 times). `office_name` keeps the **Nepali** name (decision 2026-10-19);
  the English column is added now because adding it after the hosted upload would mean rewriting
  36,644 hosted rows.
- **`document_type` is an annotation, not a gate.** 004's comment said "do not upload unclassified
  chunks", but `document_type` is NULL on all but **318** of 36,644 chunks, so that rule as written
  would block almost the whole corpus. Restated: `rag/selection.py` is the gate.
- **Full truncate-and-reload, not upsert.** At 8,701 documents it costs ~40 s and sidesteps 004's
  consistency rule entirely (change a document's metadata and its chunks must be rewritten, or they
  keep citing a stale `crawl_date`). Incremental upsert is left to 013c, where a full reload gets
  expensive.
- **`citation_urls` has two sources, and the number to trust is 381.** Exactly **381 chunks across
  22 documents** carry an extra citation URL, and every extra URL sits on the *same host* as the
  row's own `source_url`. `rag/selection.py`'s docstring reports 12 content hashes / 244 chunks for
  its cross-site rule, which is less, for two reasons worth remembering: that rule compares the
  `site` folder, **not** the URL host (`donidcr` and `mowcsc` both serve PDFs from
  `giwmscdnone.gov.np`), and step 010a's per-site dedup writes the same field earlier in the
  pipeline. Nothing was changed over this; just do not read 244 as the count of rows with extra URLs.

See [013b](learning/013b-loading-postgres.md).

## 013c is FINISHED, 2026-10-20 — and the host is Neon, not Supabase

**Step 013 is complete.** The hosted database holds the same 8,701 documents and 36,644 chunks as
local, and a vector search against it is verifiably index-backed.

**The host changed.** CLAUDE.md had said Supabase since day one; it now says Neon (that file is
local-only, so the change is in no commit). Checked live on 2026-10-20: Supabase free gives
**500 MB per project** and pauses a project after 7 days idle, needing a manual restore. Neon free
gives **1 GB per project**, 100 CU-hours/month, compute autoscaling to 2 CU / 8 GB RAM, and
scale-to-zero after 5 minutes with automatic wake. The database is already 306.5 MB and 015's
trigram index adds 50-100 MB, so Supabase's cap would have been nearly full before Phase 2 started.
Switching cost nothing: same Postgres, same pgvector, only the connection string differs.

**Measured, not estimated:**

| | |
|---|---|
| Hosted server | Postgres **17.11**, pgvector **0.8.0** — exact Postgres match with local |
| Upload | verify 2.9 s, load **66.8 s**, HNSW build 13.4 s, ANALYZE 4.3 s |
| Rows | 8,701 documents / 36,644 chunks — identical to local |
| Vector integrity | 0 NULL, 0 wrong-dimension, halfvec round trip worst cosine **1.000000** |
| Size | **306.5 MB of 1 GB** (chunks 292.6, documents 6.2) |
| Index weight | HNSW **94.4 MB** + FTS **38.8 MB** — a third of the database is index, not content |
| Planner | `Index Scan using idx_chunks_embedding_hnsw`, identical top-5 either way |
| Search cost | server-side **0.5 ms** indexed vs **100.6 ms** exact = **~200x**; wall clock 78 ms vs 172 ms = 2.2x |
| Latency floor | a bare `SELECT 1` takes **78 ms** (Nepal → `ap-southeast-1`), so the indexed query is *all* network. **Hosted retrieval is latency-bound, not compute-bound** |
| Cold start | 140 ms to wake after idle — discard the first query of any measurement |

**Three things this step got right, and one it got wrong.**

Right: the `--target {local,hosted}` guard (`check_target_host` in `db/migrate.py`) runs *before any
connection*, because `load_chunks` TRUNCATEs and Neon's free plan keeps only a **6-hour** history
window with no instant restore. Right: the guard's messages name only the host, never the URL, and a
test asserts a fake password never reaches them. Right: the guard refuses a `-pooler` host, because
Neon's pooled endpoint runs PgBouncer in transaction mode, which silently drops session-level `SET` —
the measured default `maintenance_work_mem` on this project is **64 MB**, so the HNSW build would
have crawled with no error and no warning.

**Wrong: this file predicted that "~300 MB over a home uplink is not one clean COPY"** and planned
incremental upsert by `content_hash` plus resume support for 013c. It was one clean COPY: 66.8
seconds, single transaction. The planned complexity was never needed. Incremental upsert is still
worth building for re-crawls, but it was not 013c's problem. Measure before building for a
difficulty you have only assumed.

**Also dropped: migration 003 (row level security).** It existed only because Supabase exposes
`public` tables through a REST API that an anon key could write to. Neon exposes no such API, so the
migration has no reason to exist. Choosing a host deleted a planned piece of work.

## 017a-2 is FINISHED, 2026-10-21 — the verdicts become data, and the metric moves on its own

`rag/damaged_reviewed.toml` is where the human verdict on a damaged document lives, read by
`rag/selection.py`. Three verdicts: `drop`, `reocr` (dropped from the index AND queued for step
009's render-and-OCR repair, because `unicode_damage.py` never repairs text) and `keep` (which
also rescues a document the rule gets wrong, held or not). A verdict never resurrects a chunk the
class rule dropped — the damage rule runs last.

| | |
|---|---|
| verdicts | **13 documents / 90 chunks: 7 drop (45ch), 6 reocr (45ch)** — developer, 2026-10-21, on the planner's recommendation after reading each document's worst chunk |
| index | 31,397 -> **31,307** chunks; database **366.6 MB**; held-for-review list now **empty** |
| re-OCR worklist | 6 documents / 45 chunks, printed by `rag.embed_run --dry-run`: queued, not lost |
| validation | exact key sets; raises on unexpected top-level keys, missing keys, unknown keys, an unknown verdict, an empty reason, a duplicate URL. A missing file is an empty mapping, not an error |
| tests | 65 in `tests/test_selection.py`; suite **1664 passed / 1 skipped**; `ruff` clean; 5 mutations measured, each fails a test |

**THE METRIC MOVES WITHOUT THE CORPUS MOVING. +/-1 question from an HNSW rebuild alone.**
Re-scoring after the 90-chunk drop read hit@5 **8/20**, and q07 ("passport kasari banaune") had
lost its only relevant hit. Two checks before blaming the cleanup:
1. `rag/selection.py` at 1e8ada0 (pre-017a) and now keep **identical chunk sets** for both
   documents involved, so neither rule touched either one.
2. Reloading the **identical** data again — same corpus, same code, same cached query vectors,
   only a fresh HNSW graph — put hit@5 back to **9/20** and MRR to 0.327.

q07's relevant chunk fell rank 5 -> 6, displaced by a chunk scoring 0.5358 against 0.5338, a
**0.0020** cosine gap. **When a metric moves after a change, the first question is whether it can
resolve a move that size; the way to answer it is to re-run the unchanged configuration.** This is
the same argument 017b already makes about tuning at a 20-question sample, now with a measured
cause. Recorded in `eval/reports/017a-scores.md`.

**The file is generated, not transcribed.** The URLs are percent-encoded Devanagari up to 200
characters; hand-copying 13 of them is a typo that silently un-reviews a document. The generator
**refused to run** when one title matched no rule (ऐप vs एप, U+0910 vs U+090F) instead of
mislabelling it.

**Three verdicts worth naming:** `NDRRMA_कार्यविधि` dropped — systematically destroyed, and an
internal committee procedure rather than a citizen service. `सापटी माग फारम` queued for re-OCR —
a required-documents list, and it has lost characters outright (व्यि� carries a replacement
character). `अवकाश भुक्तानी फारम` queued — its text contains **raw unconverted Preeti**
(`Gff]6M lgj[Qe/0f of]hgfdf`), which CLAUDE.md forbids embedding at all. That last one is what
turned into 017c.

**Carried:**
- **`db/load_chunks.py`'s self-match check is probabilistic.** "nearest neighbour of chunk id N is
  itself" runs `ORDER BY embedding <=> %s LIMIT 1` with the HNSW index and **no `hnsw.ef_search`
  setting**, on a different probe chunk each run, so it asserts an approximate result as an exact
  fact. It failed once during this step and passed on every rerun; the data was never in question
  (round trip 1.000000, no NULL embeddings, every other check PASS).
- **Open question for 017:** 014b recorded q07's top-5 as 0.5401 / 0.5369 / 0.5345 / 0.5343 /
  0.5338 with no 0.5358 chunk in it, although that chunk scores above three of those and is in the
  same index today. With deterministic cosine over unchanged vectors, that run missed it — and
  014b's own approximate-versus-exact recall check still reported 100%. Whether that check can
  catch a miss of this shape must be settled before 017 scores 50+ questions.
- The 6 re-OCR documents need step 009 run over them, and the chunker must then prefer the OCR
  record (`unicode_damage.py` already warns that a fixed document otherwise stays quarantined).

See [017a-2](learning/017a2-damage-verdicts.md).

## 017a is FINISHED, 2026-10-21 — the corpus is 14% smaller and retrieval did not move

Two rules in `rag/selection.py`, which decides what is embedded and uploaded and **deletes
nothing**: the widened `annual_report` pattern, and a new document-level Preeti-damage rule.
Developer decisions, 2026-10-21: the damage cut is **10%**, and damaged documents naming service
content are **held for human review** instead of dropped. Done out of sequence, during 016, at the
developer's request.

| | |
|---|---|
| index | 36,644 -> **31,397** kept chunks (-14.3%); 8,515 documents |
| removed | 1,787 + 560 annual/progress-report chunks, **2,900** Preeti-damaged chunks = 5,247 |
| held for review | **13 documents / 90 chunks** — awaiting the developer's verdict |
| database | 423.8 -> **368.2 MB**; `db.load_chunks --yes` every check PASS; `db.check_db` no failures |
| retrieval (vector) | hit@5 **9/20**, p@1 **5/20**, MRR **0.327** — *identical* to before. recall@5 100%, rank-1 20/20 unchanged |
| concentration | questions with all 5 hits from ONE document: **2 -> 4, worse** |
| tests | 50 in `tests/test_selection.py`; suite **1649 passed / 1 skipped**; `ruff` clean; 6 mutations measured, each fails a test |

**The headline result is "no measured gain", and 014b's prediction was wrong.** 014b wrote that
"cleaning the corpus may buy more than any ranking change in 015". On these 20 questions every
number is unchanged. They are also a **floor**: 8 of 100 top-5 slots are now unjudged content,
deliberately left unjudged, because a cleanup should not grade itself. See
`eval/reports/017a-scores.md`.

**Corrected by 017a-2:** read "unchanged" as "within noise", not as proof of no effect. 017a-2
measured the same corpus three times across index rebuilds and got 9/20, 8/20, 9/20. The
conclusion survives and is in fact stronger — this eval cannot resolve a one-question change at
all — but the word "identical" was doing work it had not earned.

**What it did buy, stated narrowly.** The 2,900 damaged chunks genuinely cannot be read. The
annual-report chunks are low-value rather than empty — some carry FAQ appendices, which is exactly
how they reached q01's top 5. And the risk of serving garbled text is **reduced, not removed**: the
90 held chunks are damaged service documents still in the index on purpose.

**Concentration got worse, which makes the per-document cap more justified, not less.** Removing
documents pushes the top-5 onto fewer survivors. 014b argued for the cap; 017a strengthens it.

**A 560-chunk document escaped the first widening over one vowel.** Its slug reads वार्षिक प्रगती
प्रतिवेदन with the long ी where every pattern used the short ि, and it was still holding two of
q01's five slots *after* the counts had agreed with my prediction. It was found by reading q01's
output, not by trusting the totals. **A pattern over Nepali text must allow for spelling variation
a human reads straight past, and counts matching a prediction do not mean a rule is complete.**

**Title rules are blind to a third of the index:** 12,446 kept chunks across 5,235 documents have
no title at all, which is why URL-path matching is what caught both `Annual_20xx.pdf` files and the
82-chunk डाउनलोड document that 014b called uncatchable.

**Review found two real defects, both confirmed by mutation.** A test of the rule ordering was
*vacuous* — it used two documents, and the share is keyed on `source_url`, so neither can affect
the other in any order; it passed with the rule deliberately broken. Measurement then showed the
docstring's claim was the vacuous part: 0 of 10,179 documents carry more than one title, so on
today's data the ordering changes nothing, and the test is now built as a guard for a future
chunker that titles chunks individually. And `SERVICE_SIGNALS`'s English alternatives matched
inside longer words (`form` in "Information", `fee` in "feedback"); word boundaries added. No held
document relied on the loose match, so the list is unchanged at 13 — a latent fix, not a behaviour
change.

**Carried:**
- **The developer's verdict on the 13 held documents** (90 chunks). The four worth a look:
  `निर्देशिका / कार्यविधि` (24ch), `NDRRMA_कार्यविधि` (21ch), `सापटी माग फारम` (6ch),
  `अवकाश भुक्तानी फारम` (5ch). Eight of the thirteen are SSF vacancy syllabi that matched on सेवा
  meaning "service group", not citizen service.
- **`--mode hybrid` no longer runs.** The keyword plan guard fails because the planner now prefers
  a sequential scan over `idx_chunks_text_search_tsv` on the smaller table (7,723 matching rows of
  31,397). The index exists and `db.check_db` passes it. **Nothing was weakened to make the guard
  pass.** To 017b, with the fusion re-measurement.
- **Two unmeasured holes in the damage rule:** a long mostly-clean PDF with a damaged appendix
  averages below 10% and is kept whole (the case where "damage is uniform across a text layer"
  does not hold); and `MIN_DAMAGE_WORDS = 50` lets documents shorter than about one chunk escape
  judgement, cost bounded but uncounted.
- **The review list is printed, not persisted.** `held_for_review` lives on `Decision` and reaches
  no file; a rerun is the only way to see it again.
- The hosted DB is untouched and still on migration 003: it has never held this corpus at all.

See [017a](learning/017a-corpus-cleanup.md).

## 016a-1 is FINISHED, 2026-10-21 — the answer's language, settled before the model sees the question

`rag/language.py` labels a query `ne` / `rn` / `en`, so 016's answer step is **told** the language
instead of letting Gemini infer it. **Developer decision, 2026-10-21: `ne` -> Nepali, `rn` -> Nepali
in Devanagari, `en` -> English.** CLAUDE.md's rule ("Romanized Nepali -> Nepali or English, matching
the user") left the Romanized case open; it is now closed, because asking a model to transliterate
Devanagari office names is how invented spellings of real offices get into answers.

| | |
|---|---|
| gate | all **21/21** developer-assigned `lang` labels in `eval/questions/smoke.jsonl` (10 ne / 5 rn / 6 en) |
| rule order | Devanagari share >= **0.5** -> ne; else an `rn` marker (14 function words, or an `aliases.toml` `rn` spelling matched as an `extract_terms` token sequence) -> rn; else en |
| tests | 16 new; suite **1624 passed / 1 skipped** (1620 before); `ruff check` clean on both files |
| mutation-tested | threshold -> 0.3 fails 1 test, -> 0.7 fails 1, an empty alias loader fails 3; the restored file passes 16 |

**The 21/21 is partly circular, and the number should be read that way.** All five Romanized smoke
questions are caught by function words, and that word set overlaps the very questions it is scored
against. The alias-spelling path is covered only by unit tests. 017's real questions are the first
honest test of the `rn` rule.

**Three tests were added after review, because the first twelve survived mutation.** The threshold
passed with 0.5 changed to 0.3, and the multi-word test (`my janma darta`) passed through the
single-word alias `darta` without exercising sequence matching at all. That is the third time in this
project, after 015b-2's sort key and 015c-1's empty TOML table: **a passing test shows the code
agrees with the test, not that the test is able to fail.**

**Why 0.5 and not `processing/metadata.py`'s 0.6:** that threshold judges whole documents of hundreds
of words. A query is a handful, so one Latin word ("PAN", "passport") swings the share hard. The
measured pair that pins it: `राहदानी passport` is 0.467 (en) and `राहदानीको passport` is 0.529 (ne).

**Carried:**
- `AliasTable` exposes no public accessor, so `_alias_rn_spellings()` reads the private `_concepts`.
  Add `AliasTable.rn_spellings()` in 016a-2 if that step touches `aliases.py`.
- `sulk` / `shulk` are `rn` spellings in `aliases.toml` and "sulk" is an English word — a latent
  false positive. A data issue in the TOML, not a code bug.
- ~~**An unidentified test failed once in 12 full-suite runs**, on a run taking 107 s against a normal
  ~50 s.~~ **IDENTIFIED 2026-10-21 during 017c-2: it is
  `tests/test_crawler_resume.py::test_a_killed_crawl_leaves_a_job_that_a_resume_refuses`.** It runs a
  real crawl in a subprocess with a 120 s timeout, so it is timing-sensitive under CPU load, exactly
  as suspected here. It failed twice more during 017c-2 — the second time on a run that again took
  **107 s against the usual ~48 s**, with an `embed_run` dry-run competing for CPU — and passed
  **46/46** in isolation every time. The suspicion in this note was right; `-rfE` was what captured
  the name. **The correlation is now exact: 4 occurrences by the end of 016a-2, every single one on a
  run of ~107 s, and never once on a ~48 s run.** **Worth a real fix before 023:** a test that cries
  wolf during a repair pass is how a genuine failure gets waved through, and it has now cost four
  false alarms.
- `tests/test_ocr.py:735` skips without tesseract, so the suite reads **1624 / 1** on a machine with
  it and 1623 / 2 without. Not a regression — it explains a count mismatch between two runs.

See [016a-1](learning/016a1-query-language.md).

## 015c-2 is FINISHED, 2026-10-20 — aliases help a little, and one of my own marks was wrong

One RRF leg per alias variant (`vector:N`, plus `keyword:N` when enabled) through 015b-2's `fuse()`,
three modes measured in one pass, and the 34 newly surfaced hits judged into
`eval/verdicts/015c-model.json`. **Step 015 ends here.**

| mode | hit@5 | precision@1 | MRR@5 |
|---|---|---|---|
| `vector` (baseline) | 9/20 | 5/20 | 0.327 |
| **`alias_vector`** | **10/20** | **6/20** | **0.375** |
| `alias_hybrid` | 10/20 | 5/20 | 0.331 |

On the **11** questions that can differ from baseline (q07–q16, q18): 4/11 → **5/11** → 5/11. By
language: `ne` 5/9 for all three modes (identical by construction); `rn` 2/5 → **3/5**; `en` 2/6 flat,
and **English MRR slips 0.250 → 0.222**, so "loses nothing" is true of hit@5 and precision@1 and false
of English MRR. Verdict coverage **100%** on all three modes. Suite 1608 passed / 1 skipped.

**The correction, which is the most useful thing in this step.** The first result was **11/20, rescuing
q08 and q09**. The planner had marked q08's `नेपाल-नागरिकता-नियमावली-२०६३` chunk 4 `r`, judged — like
every mark — from **300 characters of a 1,914-character chunk**. The reviewer read the whole thing:
the provision requires applying to the CDO **"संविधानसभाको निर्वाचन हुनुअगावै"**, before the
Constituent Assembly election, a window that closed around **2008**. As today's answer to "how do I
get a citizenship certificate" it would send a citizen down an expired route — worse than unhelpful in
a project whose first rule is that a wrong answer costs a real person time and money. The mark was also
**inconsistent with the planner's own scale**: chunks 0, 13 and 23 of the same question were `p` for
equally related content. Downgraded to `p`, the gain fell from two questions to one. **An evaluation
result is only as strong as its weakest judgement call, and a borderline label that happens to support
the hypothesis under test deserves more scrutiny, not less.**

**What is solid.** q09's rescue is real and was verified from the full chunk: the National ID
department's own notice naming the **77 district and 42 area administration offices**, now at fused
rank 1 (its date is OCR-garbled, so currency is unverified — a user needs a staleness caveat).
The mechanism works: q08's keyword legs are `{keyword:0: 0, keyword:1: 30, keyword:2: 30}`. And the
Devanagari guarantee held **mechanically** — all 10 single-variant questions have `alias_vector`'s
top-5 identical to `vector`'s first five, in order, and the JSON build raises rather than writing if
that ever fails.

**Two caveats on reading these numbers.** 015b-2's agreement dominance still holds and is *stronger*
with more legs (a chunk in two legs scores ≥ `2/90`, beating any single-leg chunk's `1/61`) — but the
variants are **near-duplicates of one query**, so agreement between them is far weaker evidence than
agreement between a vector leg and a keyword leg. More legs means more cheap agreement. And a
**hypothesis, untested**: `alias_hybrid`'s `keyword:0` runs the Romanized original against a Devanagari
corpus, returns 30 low-signal hits and carries the same weight as the good legs, which would explain
losing q02. Dropping `keyword:0` for non-Devanagari queries would test it.

**Settled from 015c-1's open question:** `office` fired on exactly one question (q09, the rescue) and
`online` on one (q10); two of the 21 concepts never fired. Thin evidence either way — recorded, not
acted on, and **no table tuning** was done.

See [015c-2](learning/015c2-measuring-aliases.md).

## 015c-1 is FINISHED, 2026-10-20 — a vocabulary table that cannot drift into invention

A hand-curated cross-script alias table plus `expand_query()`. **Nothing calls it yet** — fusing the
variants and measuring whether they help is 015c-2. This step built and *verified* a table; it did
not show that retrieval improved.

| | |
|---|---|
| why | the keyword leg is dead for Romanized input: `nagarikta` matches **0** chunks, `नागरिकता` **712**, `प्रमाणपत्र` **970**. q08 selects four terms perfectly well and still returns nothing, because **no chunk contains the Latin spellings** — no ranking change can fix that |
| the proof it works | `keyword_search` on q08's original query: **0 hits**. On its Devanagari variant: **30** (the k cap) |
| table | **21 concepts, 147 spellings**; TOML via stdlib `tomllib`, no new dependency |
| corpus-verified | all **29** `ne` spellings occur in the corpus, `कार्यालय` 4,268 down to `प्यान` 21; a DB-gated test keeps it true |
| no regression risk to `ne` | all 10 Devanagari smoke questions expand to **exactly one element**, so aliases cannot fire on them |
| checks | suite **1592 passed / 1 skipped**; `ruff check .` clean but for the long-standing `BLE001` elsewhere |

**The corpus check earned its place immediately.** `नवीकरन` returned 0 and `ऑनलाइन` returned 0, so the
file uses `अनलाइन` (555) instead — two plausible-looking spellings that would have sat in the table
contributing nothing. A vocabulary table is exactly the artifact that rots in silence: a wrong entry
crashes nothing, it just never fires. The `en` and `rn` spellings have **no** corpus backing and the
file says so; that asymmetry in what we actually know is recorded rather than papered over.

**A bug caught in review: variants must keep the sentence.** The first implementation rebuilt variants
from `extract_terms()`, so q09 came out as the term bag `राष्ट्रिय परिचयपत्र कार्यालय parchha` — "ko
lagi kun … jane" gone, and with it the question's intent. Harmless for the keyword leg, wrong for the
vector leg, which embeds the variant text as given. **The alias substitution has to be the only
difference between a query and its variant**, or 015c-2 measures how `bge-m3` handles term bags
instead of whether aliases help. It now reads `राष्ट्रिय परिचयपत्र ko lagi kun कार्यालय jane parchha`,
with the user's own casing and punctuation preserved.

**A silent-failure mode, also from review: a check that cannot fail is not a check.** The loader read
`data.get("concepts", {})`, so a typo'd `[concept.passport]` section loaded as an **empty table and
raised nothing** — and the shipped-table test still passed, because it only asserted that loading did
not raise. It now raises on zero concepts and on any unexpected top-level key, verified on files
written to trip it (`unexpected top-level keys in alias file: ['concept']`). This is 015b-2's
score-blindness bug wearing different clothes.

**Documented limitations, each now pinned by a test** so the docstring cannot quietly go stale: alias
phrases match **adjacent words only** (`labour ko permit` does not match), which is exactly where the
two views of a "word" still differ — the alias index drops stop words, the query split keeps them;
**"citizen's charter" can never match**, because the apostrophe leaves the possessive `s` as its own
token, so that spelling was **removed** from the `en` list with a comment saying why (a spelling that
can never fire is worse than an absent one, since it reads as coverage); the query is normalised
before splitting, so unmatched text in a variant carries the NFC/joiner/digit folding, which is fine
because a variant is a *search* string never shown to a citizen; and mixed-script variants occur
("birth certificate" → "birth प्रमाणपत्र").

**Open question, deliberately left to measurement.** The reviewer argued for cutting `office` and
`online`: `कार्यालय` matches 4,268 chunks (~12% of the index) and the keyword leg applies no IDF, so a
ubiquitous term can swamp a precise one. They were **kept** — q09's whole question is *which office to
go to* and the vector leg needs `कार्यालय` to express it — and **015c-2 will report per-concept firing
counts so this is settled on evidence rather than taste.** Also deliberately absent:
Devanagari→English expansion, since 015b-3 found the English report and handbook chunks to be a large
share of the keyword leg's noise, and importing that into the 9 already-working questions is not worth
a guess.

See [015c-1](learning/015c1-alias-table.md).

## 015b-3 is FINISHED, 2026-10-20 — the measurement worked; the hybrid did not

Split because judging sat in the middle: **3a** produced the raw record (both legs at depth 30, the
fused top-5, per-question `overlap`, and every top-5 hit no verdict covered), **the planner judged
those 117 hits**, then **3b** scored it. The step succeeded. The hypothesis did not survive it.

| mode | hit@5 | precision@1 | MRR@5 |
|---|---|---|---|
| **vector** (baseline) | **9/20** | **5/20** | 0.327 |
| keyword alone | 6/20 | 3/20 | 0.202 |
| **fused** | **7/20** | 5/20 | 0.292 |

Fusion lost **q02, q07, q14** and rescued **q01**. By language it never wins: `ne` 5/9 both, `rn` 2/5
vector vs 1/5 fused, `en` 2/6 vs 1/6. Verdict coverage **100%** on all three modes, so no number
rests on an unjudged hit. Suite 1563 passed / 1 skipped.

**Agreement turned out not to mean relevance, and fusion threw away correct answers.** Of the 100
fused top-5 slots, **66 are both-legs chunks and only 6 of those are relevant** (32 are `p`); 15 are
keyword-only, of which **12 are `n` and 1 is `r`**. **7 chunks marked `r` that sat in vector's top 5
are absent from the fused top 5** (q02, q03, q04, q07, q14 twice, q19). q14 is the clearest: its two
relevant chunks were vector ranks **1 and 4** but keyword ranks **16 and 20**, and the agreement
weighting dropped both. hit@5 by overlap group: 0 overlap (4 q) 2/4 vs 2/4; **1-4 overlap (5 q) 1/5
vector vs 0/5 fused**; 5+ overlap (11 q) 6/11 vs 5/11.

**`ts_rank` has no IDF, so common words win.** q09 ("rastriya parichaypatra ko lagi kun office jane
parchha") returned a keyword leg made **entirely of procurement tender notices** — "office" is
common and tender boilerplate repeats "Name of the Office:" — and three reached the fused top-5, one
at **rank 1**. q18 matched `PVT. LTD.` across pages of recruitment-agency name lists. q19 pulled a
customs bonded-warehouse form and an RTI request form into fused ranks 2 and 4. Keyword did win
somewhere: **q10** ("PAN number online kasari banaune") gained three relevant chunks including the
actual OTP registration flow, which vector had missed.

**Part of the noise is a corpus problem we already committed to fixing.** 22 of the keyword leg's 95
top-5 slots (23%) are categories CLAUDE.md's own **Skip** rule excludes — tender notices, press
releases, annual/progress reports, firm name lists — and **21 of those 22 are `n`**. But over half
the remaining `n` marks are *legitimate* documents ranked wrongly (a consular handbook for a driving
licence question), which cleanup will not touch. New marks came out **r=7, p=37, n=73**, against
014b's vector-only r=15, p=34, n=56 — relevant at **6% versus 14%**.

**The sensitivity that bounds this finding.** The three lost questions are exactly where borderline
`p`-vs-`r` calls decide the outcome. q07's only `r` is a **014b** mark (a Passport Brochure
fee-by-mission list) that is a stretch as an answer to "passport kasari banaune"; had it been `p`,
fused would be **8/20 against 9/20** rather than 7/20. **The direction survives every plausible flip;
the size does not.** Both verdict sets are model-judged, not human-verified. A 20-question set judged
by one model can show fusion is not clearly better — not by how much.

**Decided:** vector stays the default (nothing shipped hybrid, so this is a finding, not a revert);
the fusion code stays, because **015c needs it to fuse query *variants***, where both legs are
vector-quality and the agreement bias helps instead of hurting; **no constant sweep** — at 20
questions one question moves a rate 5 points, so tuning here fits noise, and 017's 50+ set is the
place, picking on one split and confirming on a held-out one; no per-document cap yet.

**Known gaps:** `hnsw.ef_search` is `max(40, 2k)`, so 014b's k=5 searched at 40 and this run's
depth-30 fetch at 60 — 4 questions' vector top-5 (q09, q11, q17, q18) differ from the set 014b
judged, though vector still reproduces 9/20 and 5/20 exactly. `eval/reports/015b-hybrid.json` is
1.28 MB and committed because `015b-model.json` names it as `source_results`; at 017's 50+ questions
drop `title`/`office_name`/`excerpt` from the two full-depth legs and keep excerpts only on the fused
and `unjudged` lists. The verdict file's provenance records that marks were judged from 300
characters while the committed JSON stores a 200-character excerpt, so the file cannot show
everything the judge read. `_KEYWORD_SQL`'s `ORDER BY rank DESC, id` tie-break remains unstable
across a reload, so these runs are not comparable across one.

See [015b-3](learning/015b3-measuring-fusion.md).

## 015b-2 is FINISHED, 2026-10-20 — fusion by position, and a test that could not fail

`rag/fuse.py` fuses the vector and keyword lists by rank position: `1/(60 + rank)` summed over the
legs that returned a chunk, keyed on `(source_url, chunk_index)`. `hybrid_search()` and a
`--mode {vector,keyword,hybrid}` CLI sit on top. **No measurement here** — that is 015b-3.

| | |
|---|---|
| suite | **1550 passed / 1 skipped** (1533 before 015b-1); `ruff check` clean on all four files touched |
| ordering | `(-rrf_score, best rank, source_url, chunk_index)` — total, because the key pair is unique per chunk; `math.fsum` makes the sum independent of leg order |
| degrade | the stop-words-only query `के कसरी गर्ने` selects no terms, so all 5 hits came back `vector only` in pure vector order |
| provenance | every `FusedHit` carries `ranks` (leg name -> 1-based rank), which is what 015b-3 counts keyword-only contributions with |
| deviation | `docs/PROGRESS.md` had specified a positional `list[Hit]`; **a named mapping of legs was used instead**, deliberately, because positional lists cannot carry the leg name |

**The constants make this agreement-first, not rank-first — know that before reading 015b-3's
numbers.** At `RRF_K=60` and `FUSE_FETCH=30` the best possible single-leg score is `1/61` =
**0.016393** and the worst possible both-legs score is `2/90` = **0.022222**, so *every* chunk both
legs returned outranks *every* chunk only one leg returned, whatever the positions; within a leg,
rank moves the weight by only **1.48x**. This follows from the constants, not from RRF — at depth 100
a both-legs pair at ranks 100/100 scores `2/160` and loses to a single-leg rank 1. Two real runs show
it: one fused top-5 was led by hits at vector 11 / keyword 15 and 16 / 16, pushing each leg's own
rank-1 hit to third and fourth; another had **all five** hits in both legs, including chunks at vector
rank **30** and **24** displacing better-ranked vector hits purely by also appearing in the keyword
list. **The constants were deliberately not tuned** — tuning before measuring just fits 21 questions.
So the fused top-5 is mostly a statement about where the two legs agree, and if the keyword leg is
noisy, noise landing in both top-30s outranks a good vector hit. 015b-3 measures exactly that.

**A test that cannot fail is not evidence.** The first score-blindness test fed two legs with
identical orderings and different score scales — but the scores fell in the *same order* as the
ranks, so a function sorting by `score` produced the same answer. The reviewer proved it by mutation:
it copied `rag/` to a scratchpad, wired `hit.score` into the sort key there, and all 15 tests still
passed. The fix was two tests — scores that *disagree* with rank, and exactly-tied hits whose scores
point *against* the documented tie-break — re-verified by mutation on a throwaway copy: 16 pass
clean, `score` as a tie-break fails the exact-tie test, `score` as the primary key also fails the new
anti-correlated test. To prove a function ignores a value, make that value disagree with the right
answer and then watch the test fail.

**Known gaps:** `_KEYWORD_SQL` breaks `ts_rank` ties with `ORDER BY rank DESC, id` and `chunks.id`
renumbers on every reload, so keyword ranks — and therefore fused scores — can shift across a
`load_chunks` reload; **fused runs must not be compared across a reload**, and this is the same class
of bug the fusion key was designed to avoid, one layer down. `math.fsum` is exact but does not make
mathematically equal sums from differently rounded terms compare equal, so a true tie could be
decided by one ulp rather than by the documented chain (deterministic, rare, unfixed; `Fraction`
would be exact). `FusedHit.ranks` is a mutable dict in a frozen dataclass, cosmetic. One hybrid run
put three of five hits on `nepalpassport.gov.np`, which is the deferred per-document cap showing up
again. Hybrid search is local-only until the hosted DB gets 003 + 004 and a reload.

See [015b-2](learning/015b2-rrf-fusion.md).

## 015b-1 is FINISHED, 2026-10-20 — the ranking cost, paid once at write time

Migration 004 stores the tsvector in a generated column, so `ts_rank` reads it instead of rebuilding
it for every matching row. The same commit renames `Hit.similarity` to `score`. **No result changed** —
that was the acceptance criterion, not a footnote. RRF fusion is 015b-2; the four numbers are 015b-3.

| | |
|---|---|
| keyword time, the 21 smoke questions | **5.492 s -> 0.579 s** (9.5x) |
| worst question | q05, **10,481 matching rows**: 0.593 s -> **0.098 s** |
| after the fix | median **21 ms**, p90 70 ms, max 98 ms; 10 of 21 under 20 ms |
| results | **all 21 top-5 identical** — same `(source_url, chunk_index)`, same order, same `ts_rank` to six decimals, same matching-row counts |
| size | 341 -> **423.8 MB**; `chunks` 326 -> 409.18 MB; the new GIN is 35.62 MB and replaced a 38 MB expression index; net **+83 MB** against the 800 MB alert |
| plan | `Bitmap Index Scan on idx_chunks_text_search_tsv` |
| checks | suite 1533 passed / 1 skipped; `ruff check` clean on every changed file |

**A speed fix is measured by its output not changing.** The before-capture had to be taken *before*
the migration, because no artifact of the 015a keyword run had been kept — that report was never
committed. Both captures ran the same 21 questions over the same connection and were diffed on
`(source_url, chunk_index, round(score, 6))`. Skip that diff and a quietly reordered top-5 would
travel into 015b-3's measurement looking like a fusion effect.

**The most common terms cost the most, which is the opposite of the intuition.** A GIN index finds
matches in milliseconds; `ts_rank` then needs a tsvector per matching row, and building it inline
re-parses the full text of each one. q05 matched 10,481 rows, so it was the slowest — a popular word
is the expensive case, not the easy one.

**A missed target, accepted rather than solved.** The plan set worst-case under 20 ms; the broadest
query is 98 ms. The remaining cost is no longer parsing but reading ~23 MB of stored tsvectors for
10,481 candidate rows. The only real lever left is ranking a capped candidate set, which was rejected
because an arbitrary cap makes the top-k irreproducible — and this list becomes 015b-3's regression
gate. 015b-2's over-fetch of ~30 per leg does not change the candidate count.

**`::regconfig` is not what makes the expression legal**, which is worth recording because the
migration comment first claimed it was. Tested on PostgreSQL 17.11: `to_tsvector('simple', s)` is
accepted (the unknown literal resolves to the two-arg form, which is IMMUTABLE), the cast form is
accepted, and the **one-arg `to_tsvector(s)` is rejected** — it reads the run-time
`default_text_search_config` and is only STABLE. The cast stays because it pins the config visibly in
the DDL, not because it is required.

**004's comments were edited after it had been applied**, which changed the file checksum and made
`db.migrate --status` print `MODIFIED`; the recorded checksum was then updated by hand. Safe *only*
because the DDL was byte-identical and nothing needed re-applying. Normally a checksum mismatch is
exactly the alarm you want, and a DDL change belongs in a new migration instead.

**Known gaps:** `db.check_db --target hosted` now **fails on the renamed index** — hosted is
deliberately still on migration 003 and has no keyword search at all until 003 + 004 and a reload
land there, so that failure is expected, not a regression; hosted projects to roughly 390 MB
afterwards, which is arithmetic rather than a measurement. The DB-backed tests cannot actually skip
on a missing `DATABASE_URL`, because `load_dotenv()` reads it straight back out of `.env` — 014a's
design, not something this step broke. `text_search` was kept (~30 MB) although the stored tsvector
makes it redundant for matching, because 015c's alias work and any later trigram matching want a
normalised copy.

See [015b-1](learning/015b1-ranking-cost.md).

## 015a is FINISHED, 2026-10-20 — the keyword half, and a cost that was not the search

One shared `normalise_for_search()` applied to documents *and* queries, plus Postgres full-text
search over a new normalised column. RRF fusion is 015b; the alias table is 015c.

| | |
|---|---|
| why normalisation first | **15,958 chunks (43.5%)** mix Devanagari and ASCII digits, so `2081` cannot match `२०८१`; 297 carry ZWNJ and 1,148 ZWJ, and **all are `is_ocr=False`** — 009 strips joiners in the OCR path, the HTML path keeps them |
| AND over selected terms | hits for **9 of 21** questions (4 with five), **2 ms** mean |
| OR with `ts_rank` | hits for **20 of 21** (20 with five), **0.24 s** mean — **the default** |
| plan | `Bitmap Index Scan on idx_chunks_text_search_fts` |
| `chunks.text` untouched | 25,571 rows still hold Devanagari digits and 1,148 hold ZWJ in `text`; **0 of each** in `text_search`, no NULLs |
| size | 308.6 → **341.1 MB** (new column ~39 MB; new GIN 37.6 MB replaced the old 40 MB one) |
| q08 (`nagarikta pramanpatra kasari banaune`) | **0 keyword hits in both modes** |
| tests | 30 new; full suite **1,531 passed, 1 skipped** (planner's own run) |

**A cost that looks like the search is often the ranking.** OR being 120x slower than AND is not
because OR is expensive: the GIN index finds matches in milliseconds, and then `ts_rank` recomputes
`to_tsvector` over the **full text of every matching row** before sorting. Measured: 0.10 s for a
query matching 547 rows, 0.30 s for one matching 2,014. AND was fast because it matched few rows.
**When timing a search, separate "find the candidates" from "score the candidates."** 015b fixes it
with either a stored `tsvector` generated column or a capped candidate set before ranking.

**OR is the default on coverage, not precision.** AND returns *nothing at all* for 12 of 21
questions, which is worse than slow. `ts_rank` applies no IDF or length weighting, so ranking is
crude and long OCR chunks full of common words can rank high — which is a real risk of **poisoning**
the fused list rather than improving it, and is why 015b must measure keyword-alone, vector-alone and
fused separately.

**`chunks.text` stays byte-identical and a second column holds the normalised copy.** Every answer
cites its source, so a citizen must see the government's bytes and not ours; display and citation use
`text`, only matching uses `text_search`. Cost: about 39 MB.

**`ts_rank` is not comparable with cosine.** One `Hit.similarity` field now means cosine on the
vector path and `ts_rank` on the keyword path — different scales with no shared meaning. Accepted for
015a because nothing mixes them yet; **015b renames it to `score` in the same commit as the fusion**,
and the fusion function must take `list[Hit]` and never read the score, with a test that feeds
identical rankings carrying wildly different scores and demands an identical result.
**Corrected by 015b-1/015b-2:** the rename landed in 015b-1, a step *before* the fusion; and `fuse()`
takes a **named mapping** of legs, not a positional `list[Hit]`, because the leg name is what 015b-3
counts keyword-only contributions with. The score-blindness test was also not enough as specified —
identical rankings with different scales pass even for a function that sorts by score, so it needs
scores that *disagree* with rank.

**Python's `\w` cannot tokenise Devanagari** — it splits words at vowel signs (category M), so
`नागरिकताको` becomes fragments. The tokenizer classifies by Unicode category L/M/N instead, and a
test pins that word staying whole. The stop list is tuned by **measurement, not linguistics**; `s`
is a genuine token Postgres emits from possessives like `department's`, so dropping it is correct.

**Known gaps:** the 0.24 s ranking cost is explained but not fixed — **fixed in 015b-1**; relevance here was eyeballed from
excerpts rather than measured, because `expected_url_substrings` is still empty, so the honest signal
is coverage and not quality; **the hosted database still needs migration 003 and a reload** before
hosted keyword search works (local only was done); `आ.व.` tokenises to single letters on both sides,
harmless but weak signal; and the plan guard checks one query in the test and the first question with
terms in the eval run, so a very common-term query could still pick a sequential scan.

See [015a](learning/015a-keyword-search.md).

## 014b is FINISHED, 2026-10-20 — the index loses nothing, and a score cannot say "I don't know"

21 questions **chosen by the developer** (from candidates grounded in measured corpus coverage) run
through both the HNSW index and an exhaustive exact scan. `eval/run_retrieval.py` writes
`eval/reports/014b-baseline.md`, a worksheet with a blank `- verdict:` line under all 105 hits.

| | |
|---|---|
| question set | 21: **10 ne / 5 rn / 6 en**; 16 `answerable`, 4 `thin`, 1 `not-in-corpus` |
| mean recall@5 | **100.0%** over the 20 scored questions; rank-1 agreement **20/20** |
| per language | ne 9, en 6, rn 5 — 100% recall and full rank-1 agreement in all three |
| approximate plan | `Index Scan using idx_chunks_embedding_hnsw (cost=818.61..77996.88 rows=36644)` |
| exact plan | `Sort -> Seq Scan on chunks (cost=0.00..7690.05 rows=36644)` |
| all 5 hits from ONE document | **2** — q17 customs (predicted: 428 chunks in 29 documents) and q06 PAN (not predicted) |
| true negative q21 | top similarity **0.5476** |
| timing | cold load 8.68 s, total 12.87 s; a fully cached run 4.08 s |
| tests | 20 new; full suite **1,501 passed, 1 skipped** (verified by the planner's own run) |

**A similarity score is not an "I don't know" detector. This is the step's main product finding.**
q21 asks how to get a household drinking-water connection. The phrase धारा जडान appears in **0
chunks** of the corpus, and its top hit still scored **0.5476** — *higher* than q07
("passport kasari banaune"), an answerable question correctly served from राहदानी विभाग at
**0.5401**. Any single global cutoff that rejects the water question also rejects the passport
question. The reason: 360 of the 417 खानेपानी chunks are प्रधानमन्त्री तथा मन्त्रिपरिषद्को
कार्यालय policy material (नीति परिक्षण प्रतिवेदन, the constitutional schedule 5-9 jurisdiction
report, the economic survey) — topically adjacent policy prose, the hardest false positive to
threshold away. **016's "I am not sure" rule cannot be a score threshold.**

**A metric that can read 100% must be proven not to be tautological.** Both lists must demonstrably
come from different code paths, and the proof is the query plan, not the flag you set. The first
version guarded only the exact side, which left the symmetric failure wide open: drop
`idx_chunks_embedding_hnsw` and **both** paths sequentially scan, the guard still passes, and recall
reads 100% while measuring nothing. The reviewer found that hole. Now the approximate path must show
the HNSW mark and the exact path must not, and both are checked on every run. A related fix: the
EXPLAIN helper originally repeated the two `SET LOCAL` statements instead of sharing them, so the
guard could have verified different settings from the query that produced the numbers — one shared
`set_exact_mode(conn)` now serves both.

**Document concentration matters more here than recall.** The index loses nothing at k=5 (confirmed
by the reviewer at k=50 and k=200 with `ef_search` up to 400), so no index tuning is worth building.
But 2 of 20 questions returned all five hits from a single document, and a single source cannot
corroborate itself when CLAUDE.md requires citations and warns that sources conflict. **015 should
weigh a per-document cap; keyword search alone will not deliver it.**

**Two labelling errors, both the planner's, both corrected by measurement.** q19
("मेरो नगरपालिकामा जन्मदर्ता कसरी गर्ने?") was first marked `not-in-corpus` on the *assumption*
that a municipal framing put it out of scope; the corpus actually holds **636 chunks of व्यक्तिगत
घटना दर्ता content, 620 from राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग**, so the federal framework is
there and only the municipal counter is not. The developer relabelled it `answerable` and chose q21
as the replacement true negative. q21's first note then claimed "1 chunk in the entire corpus", which
overclaimed — the precise phrases are absent, but the broader word खानेपानी appears in 417 chunks.
**Measure before you label, and record which phrase you measured.**

**A tool whose output is annotated by hand must not clobber it.** The runner overwrote the worksheet
on every run, silently destroying verdicts. It now refuses without `--force`, and refuses *before*
loading the model or opening a connection.

**`exact` has a limit, and the report says so:** both paths compare 16-bit `halfvec` distances, so
the exact path is exhaustive over halfvec distances, not infinite-precision truth.

**CORPUS-QUALITY FINDING, recorded not fixed: 83 documents / 1,935 chunks — 5.3% of the corpus —
are annual or progress reports that `rag/selection.py`'s `annual_report` rule failed to catch.**
Found because q01's ranks 2-4 were OCR'd annual reports carrying FAQ appendices. The rule matches
`annual.{0,3}report` plus two Devanagari phrasings, so it misses English "progress report",
"annual progress statement" and filenames like `Annual_2078_79.pdf`; one PDF titled डाउनलोड
("Download") alone contributed 82 chunks. Fixing it means editing the rule, re-running selection and
reloading both databases — its own step.

**RELEVANCE, JUDGED 2026-10-20 (model-judged by the planner, NOT human-verified).** All 105 hits
carry an `r`/`p`/`n` verdict in the worksheet: **15 r, 34 p, 56 n**. Over the 20 scored questions:

| | |
|---|---|
| questions with **at least one** relevant hit in the top 5 | **9 of 20 (45%)** |
| questions with **no** relevant hit at all | **11 of 20 (55%)** |
| questions returning nothing even *partly* useful (0 r and 0 p) | **5** — q08, q09, q12, q18, q20 |
| precision@1 | **5 of 20 (25%)** |
| precision@5 | **15 of 100 hits (15%)** |
| by language, questions with ≥1 relevant hit | **ne 5/9 (56%), rn 2/5 (40%), en 2/6 (33%)** |
| q21, the true negative | **0 relevant hits — correct behaviour** |

**So recall@5 is 100% and usefulness is 45%.** The index is perfect and the retrieval is not; those
are different claims and only the second one matters to a citizen. English is the *worst* language,
not the best, because the corpus is overwhelmingly Nepali and English queries drift to whatever
English text exists (immigration visa pages, consular handbooks, IRD reform plans).

**Diagnosed failures worth carrying into 015:**
- **q12 (English, passport documents): 0 of 5.** It returned national-ID forms and visa requirement
  tables — no passport-department content at all — even though the Passport Brochure's document list
  *is* in the corpus; it is q07's hit 5 and q03's hit 1. A cross-language ranking failure on content
  we already hold, which is exactly what keyword matching on "passport" should fix.
- **q20 (office address and phone): 0 of 5, and a textbook false positive.** All five hits are
  passport *application form* chunks whose field labels read Address / District / Phone No. / Email.
  Semantically adjacent, entirely the wrong entity: the form asks the applicant for their address,
  not the department's.
- **q06 vs q10, same service, opposite outcomes.** The Nepali "how to get a PAN" collapsed onto five
  *definition* chunks of `ird.gov.np/faq/`, while the Romanized "PAN number online kasari banaune"
  surfaced the actual registration procedure from the same page. The answer was there and ranking
  buried it — a per-document cap plus keyword matching should both help.
- **q17: the right document, destroyed by OCR.** All five hits are the correct एकीकृत भन्सार महसुल
  दरबन्दी २०८३।०८४, but the chunks are number soup. This vindicates 009b's rule that no fee is
  auto-publishable.
- **q19 is the best result in the whole set** (3 r, 0 n) — the question the planner had first
  mislabelled as having no source. The correction was right.
- **q15's only good hit comes from the Consular Handbook** (§9.13, Procedure of Obtaining Nepali
  Driving Licence), not from यातायात व्यवस्था विभाग, whose chunks are the written-exam question bank.

**SECOND CORPUS-QUALITY FINDING, larger than the annual reports: 4,426 chunks (12.1%) across 440
documents contain a word beginning with a matra**, which is impossible in valid Devanagari and is the
signature of Preeti bytes reinterpreted as Unicode — 008b's quarantine class. **4,116 of the 4,426
are `is_ocr=False`**, so they came from PDF *text layers*, not OCR. The worst single document (283
chunks, an OPMCM Supreme Court implementation report) filled all five slots of q08 at the lowest
scores in the set, 0.46. Caveat: the test flags a chunk containing *any* such artifact, so the
wholly-garbled documents are a subset. Together with the 1,935 annual-report chunks, roughly 17% of
the index is material that arguably should not be searchable. **Cleaning the corpus may buy more
than any ranking change in 015.**

**Remaining gaps:** these verdicts are **model-judged and await the developer's own verification**,
which Phase 1's gate requires; `expected_url_substrings` is deliberately still empty, because the
regression gate should not be set by a model; `--target hosted` has still never been run for either 014a or 014b; the
1,935 annual-report chunks are recorded, not removed; the 417 broader खानेपानी mentions were not
judged one by one; and the cold-run timing wording is covered by a unit test rather than a real cold
run.

See [014b](learning/014b-retrieval-baseline.md).

## 014a is FINISHED, 2026-10-20 — vector search, and a timing label that lied

`python -m rag.search "passport kasari banaune" --k 5` embeds a question with the same model and
pinned revision the documents used, then asks Postgres for the k nearest chunks by cosine distance.
No LLM, no keyword search, no API — those are 015, 016 and 018.

| | |
|---|---|
| corpus searched | 8,701 documents / 36,644 chunks, 0 NULL embeddings |
| top hit, "passport kasari banaune" | **0.5401**, राहदानी विभाग, "राहदानी नियमावली, २०७७-१" — all top 5 from that office, 0.5401 down to 0.5338 |
| cold run | model load 8.58s / embed 0.09s / connect 0.09s / **query 0.06s** |
| cached run (twice, identical) | model load 0.00s / embed 0.00s / connect 0.15s / **query 0.02s** |
| planner | `Index Scan using idx_chunks_embedding_hnsw`, `Order By: (embedding <=> '[...]'::halfvec)` |
| `hnsw.ef_search` | server default **40**; set to `max(40, 2k)` per transaction, verified to revert to 40 after it ends |
| tests | 15 new; full suite **1,481 passed, 1 skipped** |

**The 1,447 test figure in the 013a/013b section above is stale, not a regression.** The
pre-existing suite collects 1,467 tests; 013c added tests without updating that figure. 1,466
passed + 1 skipped + 15 new = 1,481.

**A measurement's label is part of the measurement.** The first version of the CLI reported one
combined `database 0.17s`. Splitting it showed the query is **0.02 s** and the rest was connection
setup — and 013b had measured this same search at 59 ms, so the combined number made the query look
three times slower than it is. It matters more hosted, where connect is dominated by the ~78 ms
round trip to Singapore while the indexed query is ~0.5 ms server-side: one number would report a
network cost as a database cost. Caught by the planner *after* the reviewer had approved the step.

**What the step decided:**
- **The query gets no prefix.** Documents were embedded as `"<title line>` + blank line + `<text>"`;
  that prefix was a title, not an instruction, so attaching a fake title to a question would pull
  the query away from the text it should match. "Add the same prefix everywhere" is the intuitive
  wrong answer.
- **The operator must match the index's operator class.** `<=>` against `halfvec_cosine_ops`; the
  wrong operator does not error, it silently seq-scans all 36,644 rows. So a test asserts the
  `EXPLAIN` output rather than a human reading it once.
- **The connection is read-only**, so Postgres itself rejects writes and safety does not depend on
  every query written later being correct.
- **A separate `data/embeddings/query_cache.sqlite`**, so the document cache keeps meaning "cache
  rows == corpus". `VectorCache.get()` ignores model and revision, so membership in
  `cached_keys(model, revision)` is checked first — a vector from different weights is not
  comparable and must count as a miss.
- **Hits are labelled by `office_name`, never URL host:** 19,014 of 36,644 chunks (52%) come from
  the one shared CDN host `giwmscdnone.gov.np`, published by several different offices.

**No metadata or location filters, deliberately — and a trap recorded for 028.** pgvector applies a
`WHERE` clause *after* the HNSW scan has chosen its candidates, so a filtered query can return
fewer than k rows, or fall back to a sequential scan. Nothing consumes filters until 028, and
013c's lesson was not to build for an assumed difficulty. **028 must not rediscover this.**

**Retrieval quality is still unjudged, and that is 014b's whole job.** The top-5 scores cluster
within 0.006 of each other and sit near 0.54, not 0.8. Romanized Nepali did reach the right office
through `bge-m3` alone — what the "no transliterator" decision bet on — but whether the right
*chunk* ranks first is unmeasured, and HNSW is approximate: **this corpus's recall has never been
measured.**

**Known gaps:** no automated test for `--no-cache` (verified by hand — query-cache row count and
mtime unchanged to the nanosecond); the exit-1 "chunks table is empty" branch has never been
executed, since that would mean truncating the database; **`--target hosted` is wired through the
existing host guard but has never been run, so hosted search is NOT verified.**

See [014a](learning/014a-vector-search.md).

## How 013c will work, and what the developer must do first, 2026-10-20

> **SUPERSEDED 2026-10-20 — kept for the record.** 013c is done; the section above says what
> actually happened. This plan named **Supabase**, a 500 MB cap and a migration 003 for row level
> security. The host became Neon, the cap became 1 GB, and migration 003 was dropped. The plan's
> estimate that the upload needed resume support was also wrong.

**013c is blocked on one browser task, not on any unknown.** Everything else below is decided.

### Step 1 — the developer, in a browser (about 5 minutes)
1. Create the Supabase project on the **free plan**. The free plan allows **2 projects per
   organization**, so do not burn both on experiments.
2. Choose the region closest to Nepal (Singapore / `ap-southeast-1`) — every retrieval query pays
   that round trip.
3. **Save the database password shown at creation.** It is displayed once.
4. Copy the connection URI from Project Settings → Database. Three forms exist and they are not
   interchangeable: **direct (5432)**, **session pooler**, and **transaction pooler (6543)**. Take
   the direct or session one. The transaction pooler breaks psycopg's automatic prepared statements
   (already recorded in `db/README.md`); it can be used later for the read-only API with
   `prepare_threshold=None`.
5. Put it in `.env` as **`HOSTED_DATABASE_URL`**, and add the name with an empty value to
   `.env.example`. Do not reuse `DATABASE_URL`.

### Step 2 — the safety rail, before anything uploads
`python -m db.load_chunks` **TRUNCATEs documents and chunks.** Today it reads `DATABASE_URL`. If the
hosted URL were ever pasted there, a routine local reload would wipe the hosted database, and if the
local URL were pasted into the hosted variable the upload would silently rewrite the local one. So:
two separate variables, and each tool refuses a target belonging to the other side (`load_chunks`
refuses a non-local host; the uploader refuses `localhost` / `127.0.0.1`). This is the first thing
013c builds, before any upload code.

### Step 3 — schema, then data
1. Apply the migrations against the hosted URL (the runner needs a way to point at it — a
   `--database-url` flag or an explicit env override, not a hand-edited `.env`).
2. **Verify before uploading** with `python -m db.check_db --max-mb 400` against the hosted URL. It
   already prints the pgvector version and performs a real `halfvec(1024)` round trip through the
   adapter. `halfvec` needs **pgvector ≥ 0.7.0**; Supabase announced support for it, but confirm it
   on the actual project rather than assuming, and check whether the extension landed in the
   `extensions` schema (if so, `halfvec_cosine_ops` only resolves while that schema is on
   `search_path`).
3. Upload **both tables**: `chunks.document_id` has a foreign key to `documents`, so a chunks-only
   upload cannot work. Measured cost: 293.9 MB of chunks with indexes plus 6.4 MB of documents,
   about **300 MB** against a 400 MB alert and a 500 MB cap — and step 015's trigram index
   (50–100 MB) still has to fit inside the remainder.
4. Drop the HNSW index, upload, rebuild — the same sequence as 013b, for the same reason.

### What is genuinely harder than 013b
- **The HNSW rebuild on free-tier compute.** The index is 94.4 MB locally, and locally we set
  `maintenance_work_mem = '1GB'` to build it. A free-tier instance will not honour that, so the
  build will be slower and may need a smaller setting or different HNSW parameters. This is the most
  likely place 013c goes wrong.
- **~300 MB over a home uplink is not one clean COPY.** It needs batching, and a resume that does
  not restart from zero — which is where the incremental upsert keyed on `content_hash`, deliberately
  deferred from 013b, actually gets built.
- **Row level security (migration 003).** Tables in `public` are exposed through Supabase's REST
  API, so RLS with a read-only policy is required, or the public anon key could write to them.

### Two external facts that change the product, not just this step
- **Free projects pause after 7 days of inactivity.** The data is kept, but the project must be
  manually restored from the dashboard, so a quiet week takes the site down in a way the frontend's
  cold-start loading state does not cover. Worth a decision before launch, not after.
- **Egress limits are unclear.** Third-party sources give 500 MB, 2 GB and 5 GB for the free plan
  and disagree with each other, so check Supabase's own pricing page before relying on any figure.
  Retrieval reads are small, but the 2.2 GB model and 300 MB upload are not.

## A NUL is proof of lost text, 2026-10-19 (008b)

Found while measuring the hosted cost of the chunks: **PostgreSQL cannot store `U+0000` in a `text`
column**, and 4 chunks did contain one, so step 013's upload would have crashed. The interesting
part is what the NUL turned out to be.

`pypdfium2` emits NUL where a PDF font has **no mapping for a glyph**, so a NUL marks a character
that was *lost* — not noise:

- `लागु औषध प्रयोगकता<NUL>हरुको` should read `प्रयोगकर्ताहरुको`; the NUL stands where `र्` was.
- `उ<NUL>ोग, वािणज्य तथा आपू<NUL>त <NUL> मन्त्रालय` should read `उद्योग, वाणिज्य तथा आपूर्ति मन्त्रालय`.

**So the fix was not to strip it.** Stripping would have deleted the evidence and kept the damaged
word. Instead 008b now treats any NUL as **proof** of damage, which forces `severe` and routes the
document to OCR — and OCR reads the pixels, so the characters come back. Verified: the moha record
now reads `प्रयोगकर्ताहरुको` correctly.

**Why that one signal is decisive while every other one is weighted.** 008b's other signals (the
ि/े ratio, known bad forms, doubled consonants) are heuristics *about text that is present*, so they
have thresholds and a `partial` severity. A NUL is proof that text is *absent*. There is nothing to
weigh: one NUL is one character already gone, and OCR is the only way to get it back.

**The detector was mostly right already.** Measured over all 10,882 extracted records: 6 contain
NULs (7,850 characters), and **4 of the 6 were already routed `ocr`** on other evidence. Only two
slipped through, both at a NUL density too low to trip any threshold — 28 NULs over 5 pages
(`moha`) and 50 over 1 page (`ocr.gov.np`). Being strict therefore cost 6 pages of extra OCR, and
all 6 records now route to OCR.

Corpus effect: 49,392 chunks and 10,179 records unchanged, tokens 20,574,379 → **20,574,374**
(−5), and **0 NULs in chunk text**. Both rebuilt sites still pass the round-trip invariant.

**Honest limit:** the recovered moha document is a district table, and its OCR body is noisy — stray
Latin fragments (`TATA`, `SL`, `deat`), some garbled rows, a few wrong digits. District names are
mostly right. The lost characters are recovered, but **no numeric cell in it may be quoted without
checking the source PDF**, which is the standing rule for every fee and figure in this corpus.

**Carried to 013:** the uploader must **reject** a NUL loudly rather than crash mid-load. We now
know they can occur, and failing closed at the boundary is cheaper than discovering it 9 hours into
an embedding run.

## Office names verified, 2026-10-19 (chore on 010b, no new concept so no learning note)

**All 12 `TODO_VERIFY` office names are filled in, and 0 of 49,392 chunks carry the placeholder.**
`documents.office_name` is `NOT NULL` and every citation shows it, so this was a user-facing string
on 64% of the corpus, not a backlog item. `office_name` is filled from the **Nepali** name
(developer's decision, 2026-10-19); both names stay on every chunk so a later migration can add an
English column without re-tagging. Re-running `metadata_run` then `chunk_run` on the 12 sites left
the corpus totals **exactly** unchanged (49,392 chunks / 20,574,379 tokens / 125.37 MB) — as it must,
since only metadata changed and no chunk text moved.

**What "verified" now means, because it did not mean this before.** A name counts as verified only
if it **occurs in that site's own crawled text**. Two values already recorded as verified failed
that test the first time it was applied:

| site | stored value | occurrences in its own text |
|---|---|---|
| `opmcm` en | "Office of Prime Minister and Council of Ministers" | **0** — the site writes "Office of **the** Prime Minister…" (9 records) |
| `mowcsc` en | "Ministry of Women, Children, Gender and Sexual Minorities, and Social Security" | **0** |

- **`mowcsc` carried two different ministry names**, and the stored pair was the rarer one paired
  with an English name the site never uses. Now `महिला, बालबालिका तथा ज्येष्ठ नागरिक मन्त्रालय`
  (30 records) / "Ministry of Women, Children and Senior Citizens" (3) by the developer's decision.
  The longer `महिला, बालबालिका, लैङ्गिक तथा यौनिक अल्पसङ्ख्यक र सामाजिक सुरक्षा मन्त्रालय` (13
  records) may be a later rename; the comment in `site_rules.toml` keeps that question visible.
- **`ird` is "Inland Revenue Department", not "Department of Inland Revenue"** (0 occurrences). The
  name does not *start* with its head word, so the first search — which looked for `Department
  of …` and `Ministry of …` — could not see it at all. **A pattern that assumes where a name
  begins will silently miss the ones shaped differently**; the fix was an exact-phrase count per
  candidate, which is also what produced the two zero-occurrence findings above.
- **`moest` writes "Ministry of Education, Science & Technology"**, never "and" (0 occurrences), so
  the `&` is kept as the site's own form.
- **`ocr`'s English name rests on one record** ("Office of the Company Registrar", 2 occurrences).
  Exact and consistent with its Nepali name (41 records), but thin, and the comment says so.

**Recorded, not fixed: 931 of 10,628 records (8.8%) have a GUESSED language.** Their
`language_source` is `site_default`, which is why `metadata_run` exits 2 on ten of the twelve sites.
That is pre-existing and unrelated to the office names — the language is measured from the text, not
the office — but `language` is a retrieval filter, so 931 records can be filtered into or out of an
answer on a guess. Worth revisiting when retrieval is tuned.

## 012 is FINISHED, 2026-10-19

**All 17 Phase 1 sites are chunked.** `python -m processing.chunk_run <processed run dir>` writes
`chunks/chunks.jsonl`, `chunks/skipped.json` and `chunks/index.json` per run. No database is
touched and nothing is embedded — that is 013.

| what | count |
|---|---|
| chunks | **49,392** |
| bge-m3 tokens | **20,574,379** |
| records chunked | **10,179** |
| records that produced no chunk | 690 |
| chunk text | 125.4 MB |
| the `halfvec(1024)` vectors this implies | 101.2 MB |

The 690 records that produced nothing are each named with a reason in `skipped.json`: 427
`below_letter_floor` (under 30 letters — the "No contents found." and "Updated: <date>" stubs,
including the HTML shells of PDFs shown in an `<iframe>`, whose PDF *is* chunked separately), 240
already quarantined upstream, 22 empty once the shared FAQ was stripped, 1 incomplete OCR.

### The chunk count is 35% above the estimate, and the reason is a biased sample

The plan was built on **3.78 chars per bge-m3 token**, measured over 184 records — but by sampling
the first 4,000 characters of records longer than 1,500 chars. That under-weighted the digit- and
table-dense PDFs, where tokens are far denser. The whole-corpus figure is **2.91** (`customs`
2.58), so the real output is **49,392 chunks, not the ~36,500 predicted**, and 013's embedding run
is **~11 hours, not 8**. This is the same error 011g recorded from the other direction, where the
nine sites that finished first were the nine small ones: *a sample drawn for convenience is sorted
by the thing you are trying to measure.*

### The ladder follows the corpus, because the corpus has almost no structure

Blocks → lines → sentences → hard word window, walked only as far as needed. **9,171 of 10,628
records contain no blank line at all**, so paragraph splitting was never available; only 1,457 have
one. Inside records over 2,000 chars, lines run median 39 characters / p90 89, so the **line** is
the real boundary. The sentence level exists for the 254 lines over 1,000 chars, and the hard
window fired on just **20 records (156 chunks)** in the whole corpus. Settings: target 512 tokens,
overlap 77 (15%), hard cap 1,024, atom limit 947, letter floor 30. bge-m3 accepts 8,192 tokens, so
nothing is ever truncated.

### Every chunk is a slice of its page, and that is checked

Each chunk records `overlap_chars`, the number of its leading characters repeated from the previous
chunk. So dropping that prefix and rejoining a record's chunks in order must reproduce the source
text **exactly** — verified on all 10,179 chunked records, on all 17 sites. That invariant is what
lets a citation quote a chunk and be sure the words are really on the page. Verified independently
of the step's own tests: a real-tokenizer recount of all 49,392 `token_count` values, no chunk over
the cap, no empty chunk, no first chunk carrying overlap, and every metadata field equal to
`tags.json`.

**`embed_prefix` is stored as its own field and `text` is never modified.** A chunk from the middle
of the 683-page customs tariff says nothing about customs duty, and 005 found all 86 of
nepalpassport's `/process/` pages share one identical `<title>` with no headings at all — so the
title is worth embedding. But 013 decides that, because changing what was embedded costs a full
re-embed, while the database stores clean `text` so citations and the full-text index see the real
page text.

### What review caught, recorded because the lesson outlives the fix

- **A silent-corruption bug in the hard word window.** It split an over-long run with
  `re.findall(r"\S+\s*")`, which never matches *leading* whitespace, so for a piece starting with
  spaces or a tab the windows did not rejoin to their input. Since position is tracked by summing
  atom lengths, every later slice was then misaligned — chunks could cut mid-word and **quote text
  that is not on the page**. Reproduced with `"   " + "alpha " * 100`, fixed to `r"\s*\S+\s*"`
  plus an assertion inside the splitter. No record in the current corpus triggered it (all 17
  round-tripped before the fix, and the output is byte-identical after it), but an indented
  minified line or a flattened table cell in a re-crawl would. **Lesson: when correctness rests on
  "the pieces rejoin to the whole", assert it in the splitter that can break it — the failure mode
  is silent drift, not a crash.**
- **An alarm that could never be cleared.** Exit 2 first fired on any use of the hard window, which
  is the *designed* path for an over-long run, so `moha.gov.np` would have exited 2 on every run
  forever and the signal would have been learned-ignored. Exit 2 now means only a chunk over 1,024
  tokens, or a record above the letter floor that produced no chunk; hard-window use is reported as
  counts in `index.json` instead.
- **The change ran to 887 lines** (`chunk.py` 423, `chunk_run.py` 145, `tests/test_chunk.py` 319)
  against CLAUDE.md's instruction to stop and report at about 200. The coder should have stopped.
  Review judged the size mostly inherent — splitter, packer and overlap are about 250 lines, and
  the rest is the index/report building the budget decision below needs — so it was recorded rather
  than re-split. Worth watching rather than ignoring.

### 013 cannot upload all of this, and now there are numbers

If every chunk were uploaded the hosted database would come to roughly **424 MB**: 125 MB text +
101 MB vectors + ~12 MB denormalized metadata + ~142 MB HNSW + ~44 MB full-text GIN. That is past
the project's own **400 MB alert** and under Supabase's 500 MB cap — and **015's planned trigram
index (004 estimated 50–100 MB) would push it over**. So 013 has to *select*, and `index.json`
carries per-site, per-`document_type` and per-language breakdowns of chunks, tokens and text bytes
so the choice is made on measurement rather than instinct.

**`document_type` cannot carry that selection:** it is null on **49,074 of 49,392 chunks (99.4%)**,
because only `nepalpassport.gov.np` has `document_types` patterns in `site_rules.toml`. Measured on
the other 16 sites, only 31.0% of records even have a usable title (not blank, not a bare number
like `3`, not a CMS menu label like `डाउनलोड`), and title plus decoded URL slug together classify
28.9%, leaving 71.1% null. Backfilling it is cheap *after* embedding — it is a denormalized column,
so an `UPDATE`, not a re-embed — which is why 012 went first (developer's decision, 2026-10-19).

## Processing is FINISHED, 2026-10-19

**All 17 Phase 1 sites are processed through step 010b.** Every one ran on the best crawl run
available for it — verified, not assumed: `update_crawl_coverage.pick_best_run` and the run
actually processed agree for all 17, which is the trap the handoff warned about (the run with the
most manifest rows is the `www.`-duplicated one for 8 sites).

| what | count |
|---|---|
| HTML pages kept and extracted | **8,587** |
| documents extracted | **2,282** |
| documents OCR'd | **1,399** |
| documents with Preeti converted | **244** |
| fee-table worksheets written | **111** |
| tagged metadata records | **10,628** |
| kept documents we could not read | **219** |

### What was decided along the way, and what it cost

**The OCR queue was triaged before it ran (developer's decision, 2026-10-19).** Measured at
36,965 pages — 56 hours serial — and bucketing it by what the documents *are* showed the project
was about to spend two days of CPU on content CLAUDE.md's own skip list names: 6,240 pages of
staff transfer and posting notices, 3,087 of journals and plans, 2,223 of annual and audit
reports, 1,716 of exam results, 1,309 of tenders. Skipping them is not only cheaper but more
accurate — a transfer notice in the corpus is something retrieval can surface *instead of* a
service answer. Of eleven customs tariff editions only the current one (२०८३।०८४) is kept: six
superseded tariff books beside it would let a 2077 rate come back as today's.

**405 documents had no usable title** (`5`, `2`, `pdf 1.pdf`). Their first pages were OCR'd to
identify them rather than guessing, and listing all of mowcsc's 182 changed the fix: that CMS
puts a menu label where the title belongs, so real service content arrives titled `डाउनलोड` or
`3`. A blanket "no title, no OCR" rule would have dropped thirty कार्यविधि, निर्देशिका, नीति and
महासन्धि documents. Keep rules now match the **filename** as well as the title.

**Step 009b, the fee-table cross-check, is declined by five sites** (`customs`, `dofe`,
`donidcr`, `nepalpolice`, `opmcm`). It was the binding constraint on the whole corpus: 9,616
tables between them, roughly 17 CPU-hours, more than all the page OCR put together — while every
cell it writes is `verified: false` and unpublishable until a human checks it against the PDF.
Each declining site records what it skipped in `tables/not_attempted.json`, and the table content
is still in the corpus as OCR prose flagged `tables_recovered: false`. Reversible per site when
fee verification begins. The twelve sites that already ran it keep their worksheets.

**Tesseract is now pinned to one core per process.** Unpinned it spread one page over all 16
threads, so ten instances meant ~160 threads on 16 cores. Measured: 16 threads make a page
**0.99x** faster — that is, not faster at all — while holding the CPU at 87% and overheating it.
With `OMP_THREAD_LIMIT=1`, cores used equals instances running; three pinned instances beat ten
unpinned ones (115 vs 97 pages/min) on under a fifth of the CPU.

### Known gaps, recorded rather than fixed

- **219 kept documents could not be read** (167 `.xlsx`, 48 `.doc`, 3 `.xls`, plus files the
  source itself serves broken). Every one is listed in that site's `text/unextractable.json`, so
  the gap is countable instead of silent. `opmcm` links a PDF `giwmscdnone.gov.np` truncates: a
  `HEAD` returns `Content-Length: 56631`, exactly the bytes we stored, so there is nothing to
  re-fetch.
- **Every fee table is `verified: false`.** No fee is publishable until a human checks it against
  the source PDF. This is the rule, not a backlog item.
- ~~**11 sites still have `TODO_VERIFY` office names.**~~ **Resolved 2026-10-19** — all 12 values
  measured against each site's own text and filled in; 0 chunks carry the placeholder. See the
  "Office names" section above. The old estimate that follows was right about the mechanics and
  wrong about the stakes: it was 64% of the corpus, in a field every citation shows a citizen.
  ~~Fixing one costs a single `metadata_run`
  re-run, seconds.
- **The depth limit still cuts 3,526 URLs** (`mofa` 1,840, `customs` 599, `dofe` 533, `ird` 250,
  `opmcm` 170, `moest` 134). Deferred by decision, not resolved.
- **1,615 pages of untitled documents were OCR'd anyway** on the four triaged sites, because
  nothing in a title or filename distinguished them from service content. Mostly journals and
  reports by sample; a quality item for chunking rather than a settled question.

**012 (chunking) is finished too — see the section above. Next step: 013, embeddings.**

## 011b is FINISHED, 2026-10-17

**All five partial sites were continued to exhaustion in one 6h window.** None hit the deadline;
every one stopped because its own frontier ran dry, and **not one request failed**:

| site | before | after | gained | ended with |
|---|---|---|---|---|
| `nepalpolice` | 4,993 | **14,675** | +9,682 | `nothing_left_in_reconstructed_frontier` |
| `ird` | 1,037 | **2,670** | +1,633 | `nothing_left_in_reconstructed_frontier` |
| `mofa` | 1,032 | **2,498** | +1,466 | `nothing_left_in_reconstructed_frontier` |
| `customs` | 1,135 | **2,109** | +974 | `nothing_left_in_reconstructed_frontier` |
| `moest` | 1,084 | **1,206** | +122 | `nothing_left_to_fetch` |

**+13,877 pages, 0 failures.** The corpus is now **32,116 pages / 4,526 documents / 36,091 MB**,
against 18,537 pages at the start of the day. `moest` is the only one whose ending is a claim about
the *site*: it ran on `-a resume=`, continuing Scrapy's real saved queue. The other four ran on
`-a reconstruct_from=`, so "nothing left" means only that the frontier reassembled from stored pages
ran dry — a page the killed process fetched but never stored could still hide a branch. That
distinction is why `crawl-coverage.md` labels them `complete (rebuilt frontier)` rather than
`complete`.

### Two definitions of "complete", and the generated one wins

This file previously said **12 of 17 sites are complete**. The generated record says **1**. Both
were computed honestly and they measure different things:

- the narrative counted a site complete when **its own report said the frontier was exhausted**;
- `scripts/update_crawl_coverage.py` refuses to print "complete" over **any** discarded URL, and
  counts both the depth limit and our own host policy as discards.

The generated rule is the stricter and the better one, so **1 of 17 is the number to quote**
(`election.gov.np`, the only site that discarded nothing). It is also conservative to the point of
bluntness: the host-policy figures are dominated by off-domain links — `nepalpolice` alone "refused"
479,722, which are overwhelmingly other `.gov.np` hosts and social media we never intended to
crawl. Those are not missing content. Read the generated table for what each site actually
discarded rather than the headline count.

### The depth limit is now the one real gap, and it grew

It is the only discard that is **our own setting** rather than a site's. Finishing these five
tripled it, because pages we had never reached turned out to sit deep:

| site | behind depth 15 |
|---|---|
| `mofa` | 1,840 |
| `customs` | 599 |
| `dofe` | 533 |
| `ird` | 250 |
| `opmcm` | 170 |
| `moest` | 134 |

**3,526 URLs**, up from ~1,009 before this run. `nepalpolice` is at 0: its frontier reached
everything within the limit. Still a decision, not a bug — see the open items below.

## 011b re-crawl result, 2026-10-16/17 (the earlier attempts)

**The corpus is back and larger than it ever was: 18,537 unique pages, 4,467 documents, ~9.9 GB.**
The pre-failure corpus was 1,721 MB. Live numbers are in
[`crawl-coverage.md`](crawl-coverage.md), regenerated from disk; this is the narrative.

**12 of 17 sites are COMPLETE** (their own report says the frontier was exhausted): `moha` 2,079 ·
`opmcm` 1,252 · `mowcsc` 1,201 · `donidcr` 992 · `dofe` 978 · `ssf` 889 · `immigration` 683 ·
`ocr` 321 · `dotm` 284 · `nepalpassport` 151 · `nepalconsular` 121 · `election` 11.

**5 are PARTIAL**, all because a run was stopped rather than because the site resisted:
`nepalpolice` 4,993 (the long pole, ~1,672 documents) · `customs` 1,433 · `moest` 1,078 ·
`mofa` 1,032 · `ird` 1,037. Each needs a fresh run, not a resume: every stop was a hard kill, which
`crawler/jobdir.py` refuses to resume by design.

**`nepal.gov.np` was removed from the set** (developer's decision, 2026-10-16). See note 9 in
[`crawl-targets.md`](crawl-targets.md): 0 anchors and 0 paths in its Next.js payload, so it needs a
rendered browser, and its own og:description describes content the keep/skip rule skips. Phase 1 is
17 sites. **Three were added** the same day -- `moest`, `mowcsc`, `opmcm` -- chosen from the real
`.gov.np` hosts our own crawled pages link to, each confirmed by a direct request.

**It took three attempts, and the reasons are worth keeping.** Attempt 1 ran 2h with a config that
discarded every document link on 8 sites. Attempt 2 ran 2h30 before being stopped to apply the
fixes. Attempt 3 ran 2h50 of a 10h window before Claude Code's memory reaper killed the runner and
all 9 spiders (the machine was briefly short of RAM while the session idled); 4 of those 9 had
already finished cleanly by then.

**Six defects were found and fixed by crawling, not by reading code.** Each one looked like a clean
finish until it was measured:

1. **The shared CMS CDN was missing from 8 sites' `asset_hosts`** -- `dofe` discarded 179 document
   links, `ocr` 102, and between them they fetched zero PDFs while reporting success. Commit
   `57bd4d0`.
2. **`giwmscdntwo.gov.np` is a dead mirror.** It resolves, completes TLS, then closes every
   request, while `giwmscdnone` serves the identical path -- verified on 10 of 10 failed URLs.
   `DEAD_MIRRORS` redirects it. Commit `56b0b64`.
3. **`www.<host>` was treated as a second server.** Scrapy keys the delay AND the dupefilter on the
   hostname, so `nepalpolice` was fetched 2,984 times as itself and 2,990 as `www.`, 96% of paths
   twice, at one request per 1.2s against a 2s floor. Commits `85300c9`, then `106b5cc` when the
   SITEMAP path turned out to bypass the fix and `opmcm` was still doing it.
4. **Stale `http://` links on a site's own host.** `ssf` lost 13 requests to timeouts; repairing the
   scheme took it from 417 pages to **889**. Commit `57bd4d0`.
5. **URLs with credentials in the authority** reached requests and `coverage.json`, which is
   committed. Stripped before any request or log. Commit `6d28712`.
6. **The coverage record itself was dishonest three ways**: it picked each site's "best" run by
   manifest ROW count, so a duplicate-inflated run beat a clean one; it printed "crawling now" for
   processes that were dead; and it timed the window from the oldest crawl on disk, understating the
   remaining time by four hours. Commits `a23f4b7`, `ddebfb3`, `ef9f84d`.

**Known gaps that are NOT ours to fix:** `nepalpolice` publishes ~40 document links to
`http://192.168.12.53/`, a private address on its own network, so those files are unavailable at
source; `ebulletin.election.gov.np`'s robots.txt cannot be read, so nothing there is requested; six
responses exceeded the 64 MB cap (transfer notices, recruitment results, a magazine) and are
recorded with URLs in `crawl-coverage.md`.

**Open, measured, and worth a decision:** the depth limit cut 533 URLs on `dofe`, 172 on `ird` and
134 on `moest` -- unlike every other gap, that one is purely our own setting.
`foreignjob.dofe.gov.np` holds `/Home/RecruitmentAgency`, which `crawl-targets.md` row 7 names as a
target service for that site, on a host we never request.

| Area | Done | Left |
|---|---|---|
| Setup (001–004) | 4 / 4 | — |
| Crawling + processing (005–011) | 18 / 19 | 011c |
| RAG (012–017f) | 8 / 13 | 017, 017b, **017d, 017e, 017f (repairs, all before deploy)** |
| Website (018–024) | 5 / 7 | 023, 024 |
| Phase 2 (025–032) | 0 / 8 | all |

**This table counts repair sub-steps; the Phase 1 headline at the top does not.** Phase 1 here is
**31 of 43** (4+18+8+1 of 4+19+13+7), against **28 of 37** at the top, which counts main numbered
steps only. Both are right — see the note under that headline. Adding a repair step such as 017f
moves this table and leaves the headline alone.

**No site is processed end to end any more.** `nepalpassport.gov.np` had been (119 records, 118
cleared for chunking and tagged, 5,878,631 characters reduced to 371,312 after dedup) — that output
was in `data/processed` and is gone.

**Next step: 012, chunking.** 011b is finished and nothing in the crawler is blocking it.

If a site ever needs continuing again, it is a **continuation, not a recrawl** — and every site
stopped by a deadline now wants `-a resume=`, which `scripts/run_crawls.py` picks per site by
itself. 16 sites are finished and must NOT be touched; `--only` is what keeps them untouched.

```powershell
.venv\Scripts\python.exe scripts\run_crawls.py --deadline 6h `
    --reconstruct-from 2026-10-16T165127Z `
    --only nepalpolice.gov.np customs.gov.np ird.gov.np mofa.gov.np moest.gov.np
```

**Run `2026-10-16T165127Z` is the one to continue for all five**, and not because it is the newest.
For `nepalpolice` an older run shows 7,929 manifest rows against its 4,993 — but 3,965 of those are
`www.` twins of the same paths, so the newer run has *more* real pages (4,993 against ~3,995). For
`customs` the older run genuinely holds ~300 more unique pages and is still the wrong one: it
predates `DEAD_MIRRORS`, so every document it linked to the dead CDN twin failed. Verified before
use: rows == distinct URLs and zero `www.` hostnames on all five.

Measured outstanding URLs, from `python -m crawler.frontier` (which writes nothing) — two of the
earlier estimates were wrong, and `moest` by a factor of ten:

| site | outstanding | delay | time |
|---|---|---|---|
| `nepalpolice` | 9,668 | 2s | ~5.4h, the constraint |
| `mofa` | 1,133 | 10s | ~3.1h |
| `ird` | 789 | 10s | ~2.2h |
| `customs` | 515 | 10s | ~1.4h, should complete |
| `moest` | 46 | 10s | ~7m, should complete |

`moest`'s believed 442 was its *depth-limit drop* count (402), a different number that sits beside
it in the report. A restart from the seed would instead have cost 2.8–3.1h **per site** to re-fetch
what is already on disk, ending a 6h window with less data than it started with.

**012 (chunking) is ready to start** — 32,116 pages and 4,526 documents are on disk, and
`data/processed` is still empty. Of the two things that came first, one is done:

1. ~~**The nine-CLI `processed_root()` chore.**~~ **DONE 2026-10-17**, commit `0e11ca0`, see
   [`011f`](learning/011f-one-run-directory-guard.md). `processing/run_paths.py` holds one shared
   guard and all nine go through it; each now refuses a run directory it would neither read nor
   write, with exit 1 and both acceptable paths named. Eight of the nine already had a check and it
   was the wrong one — it caught a misconfigured root and missed a scratch copy, which is exactly
   the 010b case. `classify_run` and `dedup_run` had none at all.
2. **Decide the depth limit**, since it is the one gap that is our own choice (above). Still open.

**That follow-up is closed** (`0e11ca0`). All nine CLIs and `metadata_run` now refuse a run
directory that is neither the raw run nor the processed one. The guard lives in
`processing/run_paths.py` rather than in `classify_run.py` as review suggested, because
`ExtractionError` had to move there too: a path check should not import an HTML extractor to report
a bad path, and a guard raising a class defined in `extract_run` would have made the two modules
import each other. `extract_run` re-exports the name, so the eighteen existing imports are
untouched.

**Launcher work done alongside it** (`ae1dcd4`, `d7d2b60`, `c4ab911`, see
[`011e`](learning/011e-continuing-a-killed-crawl.md)). `scripts/run_crawls.py` could only start a
crawl from the seed, so continuing the five partial sites meant hand-written `scrapy` commands that
threw away the lane computation keeping two sites off one shared host. It now takes
`--reconstruct-from <run>` and works out **per site** whether that means `-a resume=` (its queue was
saved) or `-a reconstruct_from=` (it was hard-killed), because the two are not interchangeable and
passing the wrong one kills that spider in seconds while the launch still looks healthy. Both
lessons behind that are in the note: a 60s run used to *validate* `reconstruct_from` closed one site
gracefully and thereby made it resumable instead, and the launcher's silence during the frontier
replay was twice read as a hang and answered with Ctrl+C, which on Windows reaches every spider in
the console process group.

**Blocked on a human, not on code.** No amount of further coding resolves these:
- The two `नागरिक बडापत्र` PDFs must be compared by eye. They score Jaccard 0.278 on their OCR
  text, so no automated step can tell whether they are two different charters or one charter whose
  two OCR readings diverged — [010a](learning/010a-dedup.md).
- **No fee is publishable** until someone checks `tables/` against the digital PDFs. 009b produces a
  cross-check worksheet, deliberately not an extractor — [009b](learning/009b-fee-tables.md).
- The Preeti document (`राहदानी निर्देशिका २०७१`) stays quarantined until the `0f`/`if` mapping
  question below is settled — [008e](learning/008e-transposed-glyphs.md).

## Phase 1 – Federal core (Days 1–18)

Steps were completed out of numeric order where a step turned out to be bigger than planned and was
split (009 and 009b landed before 008d and 008e). This list is in numeric order; each line links its
learning note.

### Setup — 4 / 4 done
- [x] 001 Repo structure, venv, requirements, .gitignore, .env.example — [issue #1](https://github.com/aashishdangal/Saral/issues/1) · [PR #2](https://github.com/aashishdangal/Saral/pull/2) · [note](learning/001-project-setup.md)
- [x] 002 Gemini API test request from Nepal (verify key, region, quota) — [note](learning/002-gemini-api-test.md)
- [x] 003 Embedding backend on Windows (CPU baseline; GPU deliberately deferred) — [note](learning/003-embedding-backend.md)
- [x] 004 Local PostgreSQL + pgvector setup, documents/chunks schema — [note](learning/004-db-schema.md)

### Crawling and processing — 18 / 19 done
- [x] 005 First Scrapy spider for one federal site, raw storage with crawl dates — [note](learning/005-first-spider.md) · [targets](crawl-targets.md)
- [x] 005b Flight-payload URL discovery + page title hints — [note](learning/005b-crawler-discovery.md)
- [x] 005c Asset-subdomain documents (the Acts and charter PDFs) — [note](learning/005c-asset-documents.md)
- [x] 006 Page filtering (keep service info, skip news/galleries/tenders) — [note](learning/006-page-filtering.md)
- [x] 007a HTML text extraction (chrome removal, payload text, provenance) — [note](learning/007a-html-extraction.md)
- [x] 007b PDF and .docx extraction, with font evidence for 008 — [note](learning/007b-document-extraction.md)
- [x] 008a Preeti→Unicode converter (genuine legacy font, the one document) — [note](learning/008a-preeti-conversion.md)
- [x] 008b Wrong-Unicode DETECTION + quarantine (repair deferred to 009 by OCR) — [note](learning/008b-unicode-damage.md)
- [x] 008c Route each document to ocr / preeti_convert / usable — [note](learning/008c-document-routing.md)
- [x] 008d Applied 008a's converter to राहदानी निर्देशिका २०७१ — converted but QUARANTINED (`safe_to_chunk: false`) — [note](learning/008d-preeti-applied.md)
- [x] 008e Repaired transposed `]`/`{` glyphs in the SOURCE (not 008a's matra placement — that diagnosis was withdrawn) — [note](learning/008e-transposed-glyphs.md)
- [x] 009 OCR of the 12 routed documents (157 pages) — [note](learning/009-ocr.md)
- [x] 009b Fee-table dual-source cross-check (worksheet for a human; no fee is auto-publishable) — [note](learning/009b-fee-tables.md)
- [x] 010a Dedup: canonical copy of the shared body, fail-closed routing, near-duplicate report — [note](learning/010a-dedup.md)
- [x] 010b Metadata tagging — the fields step 004's schema requires — [note](learning/010b-metadata.md)
  - [x] `language` **measured from the post-strip text**, never from the crawler's `language` field (it reads `ne` for 150 of 151 records: the site's *declared* language, not a reading of the text). Result: 106 ne / 11 en / 1 mixed
  - [x] fallback chain body → title → site default, with `language_source` recording which link fired (92 body, 26 title, **0** site_default) and exit 2 if any record is a pure guess
  - [x] `ne` cut-off moved 0.9 → **0.6** (developer decision 2026-10-13): 0.9 sat 0.002 from real data. 0.6 sits 0.029 from the nearest value — better, still not mid-gap; `language_share` is stored per record so drift is visible
  - [x] `document_type` from first-match-wins title/path patterns in `site_rules.toml`; 14 types matched, **1 NULL** (`नियोगमा सम्पर्क`), never guessed into `other`
  - [x] `office_name_ne` **and** `office_name_en` both carried (developer decision 2026-10-13); 013 picks one, no migration here. Both verified present in the crawled text
  - [x] `crawl_date` from the manifest's **latest** `fetched_at` (the schema says "when we last fetched it"); a missing or non-ISO date fails the run rather than being invented
  - [ ] **carried to 013:** which name fills the single `office_name` column
  - [ ] **carried to 016:** `fees` is T&C text, not a fee schedule — never a source for an actual amount
  - [ ] **considered, not added:** a `contact` type for `नियोगमा सम्पर्क` (office contact info, which CLAUDE.md's keep-list names); it stays NULL and is still chunked
- [x] 011a One config-driven spider, with a budget, priority ordering and honest coverage reporting — [note](learning/011-config-driven-crawler.md)
  - [x] `passports.py` 165 lines → a 15-line alias of `gov_site`; all 15 Phase 1 domains in `crawler/sites.toml`
  - [x] `crawler/replay.py` proves a refactor against a *stored* crawl with no network: 0 manifest rows unrequested, 0 decision differences
  - [x] request budget + `coverage.json`, with `stopped_because` separating stopped-early from finished
  - [x] priority ordering (HTML/PDF before images) — ordering, never skipping, because scanned circulars are posted as JPEGs
  - [x] snapshots + `recover_coverage`, so a killed crawl still has a report; unknowns are `null`, never `0`/`false`
  - [x] 64 MB response cap (oversize is *recorded*, not silently dropped) and a per-run disk-backed `JOBDIR` with explicit-only resume
  - [x] `no_links_discovered`, so a site we could not reach is not reported as one we finished
- [x] 011b Crawl the 15 Phase 1 federal sites — **DONE 2026-10-17** by the re-crawl after the drive failure: `data/raw` came back larger than before (36,091 MB across 136,493 files) and **all 17 sites are processed end to end** through 010b. The "3½ done" line here was stale from before that re-crawl
  - [x] ~~re-crawl `nepalpolice` (hard kill is not resumable) and finish `moha` (~10%)~~ — both done in the re-crawl
  - [ ] **still open:** `nepal.gov.np` needs its own discovery work — payload present (6 chunks, 5,542 chars) but **0 links**; content sits behind client-side API calls, the problem 005b solved for the passport site
  - [ ] **still open:** the depth limit, recorded in the 011b section as the one real coverage gap
  - [ ] save the CA intermediates for `immigration` + `election`, and check whether election's leaf expired on 2026-10-10 (no intermediate fixes an expired leaf)
  - [ ] 6 sites not yet started: `ird`, `ocr`, `dofe`, `mofa`, `nepalconsular`, `customs`
- [ ] 011c `schema_version` is stuck at 1 across three report shapes — add one tested classifier in `crawl_report.py` so 012 and 006 cannot misread moha (which has `in_progress: None`) as unfinished
- [x] 011d Crawl every Phase 1 site at once, bounded by one wall-clock window — [note](learning/011d-parallel-crawl-runner.md)
  - [x] `scripts/run_crawls.py`: lanes computed by **shared host** (union-find), so `donidcr` + `dotm` stay sequential over `giwmscdnone.gov.np` while the other 13 run side by side — derived from `sites.toml`, never hardcoded
  - [x] every spider bounded with `-s CLOSESPIDER_TIMEOUT`, a *graceful* stop, so each run writes its `coverage.json` and stays resumable; `JOBDIR` is never passed from outside
  - [x] MEASURED during a real two-site parallel run: `nepalpassport` 2.52 s, `verification1` 2.03 s, `ssf` 2.01 s between requests — every host at or above the 2 s floor, so the speed-up costs the servers nothing
  - [x] `--dry-run` prints the plan and launches nothing; `--only` limits to named domains
  - [x] defaults to running **every** lane: with a smaller pool the unlucky lanes hold no slot and crawl nothing, and heaviest-first means those would be `moha` and `nepalpolice`

### RAG — 5 / 7 done
- [x] 012 Chunking — the first consumer of **both** `dedup/plan.json` and `metadata/tags.json`. **Done 2026-10-19:** 49,392 chunks from all 17 sites ([note](learning/012-chunking.md))
  - [x] skip every record with `include_in_chunking: false`, and refuse to run if `counts.reasons` holds `ocr_missing`, `preeti_missing` or `route_unknown`
  - [x] strip each record's `strip_block_shas` by calling **`dedup.remove_lines`** — satisfied by reusing `metadata_run.authoritative_texts()` whole, which is the same call 010b measured language on, so 012 added no second implementation that could drift
  - [x] chunk the shared body once, from its owner
  - [x] copy the owner's `url`, `duplicate_urls` **and** `shared_body_carrier_urls` into chunk metadata — verified: all 46 owner chunks carry all 79 URLs
  - [x] every chunk inherits its document's metadata from `tags.json` — verified field by field on all 49,392 chunks
  - [x] honours 007b's rule to embed the text **or** the rows, never both: 012 never reads `tables/`, and the text layer already contains the cells
- [x] 013 Document embeddings (local `bge-m3`) + upload to the hosted DB — **DONE 2026-10-20, all three of a/b/c**
  - [x] **013a Select and embed, resumably. Done 2026-10-20** (ran overnight 2026-10-19 22:49 → 06:32, verdict `COMPLETE`): 36,240 vectors / 162.2 MB in the content-addressed cache, 0 failed batches, 8 h 43 m at 1.28 chunks/s. **Learning note still owed** — see the 013a/013b section above
  - [x] **013b Load the local Postgres. Done 2026-10-20:** 8,701 documents / 36,644 chunks / 308.6 MB ([note](learning/013b-loading-postgres.md))
    - [x] `halfvec(1024)`; drop the HNSW index, bulk load, then recreate it (migration 001 will not do this for you) — and the loader names the "data committed, index missing" state instead of hiding it
    - [x] the float32 → float16 narrowing is verified, not assumed (20-vector cosine round trip, worst case 1.000000)
    - [x] `rag/selection.py` is the upload gate; `document_type` (NULL on all but 318 of 36,644) is an annotation
  - [x] **013c Upload to the hosted DB. Done 2026-10-20:** 8,701 documents / 36,644 chunks / **306.5 MB of Neon's 1 GB** ([note](learning/013c-uploading-to-neon.md))
    - [x] **the host is Neon, not Supabase** — 1 GB vs 500 MB, and no 7-day idle pause. CLAUDE.md updated (local-only file, so in no commit)
    - [x] `HOSTED_DATABASE_URL` in `.env`, empty in `.env.example`, never reusing `DATABASE_URL`
    - [x] `--target {local,hosted}` on `db.migrate`, `db.load_chunks` and `db.check_db`, with `check_target_host` refusing a mismatch **before any connection opens**
    - [x] the guard refuses a `-pooler` host: PgBouncer transaction mode drops session `SET`, and the measured hosted default `maintenance_work_mem` is only 64 MB, so the HNSW build would have silently crawled
    - [x] guard messages name the host only — a test asserts a fake password never reaches them
    - [x] migrations 001 and 002 applied to the hosted database; pgvector 0.8.0 is >= 0.7.0, so `halfvec` works
    - [x] verified: 0 NULL / 0 wrong-dimension embeddings, halfvec round trip 1.000000, and `EXPLAIN` shows `Index Scan using idx_chunks_embedding_hnsw` (server-side 0.5 ms vs 100.6 ms unindexed, ~200x)
    - [x] `db.check_db`'s budget moved from 400/500 MB (Supabase's cap) to 800/1024 MB (Neon's)
    - [x] the post-failure rerun hint now carries `--target`, so a hosted failure cannot tell the operator to reload local
    - [x] ~~incremental upsert by `content_hash`, plus resume: ~300 MB over a home uplink is not one clean COPY~~ — **wrong prediction.** It was one clean COPY in 66.8 s. Still worth building for re-crawls, but it was not 013c's problem
    - [x] ~~migration 003: row level security~~ — **dropped.** It existed only because Supabase exposes `public` tables via REST. Neon does not, so there is nothing to lock down
    - [ ] **carried to 014:** hosted `maintenance_work_mem` is 512 MB by choice (the vector graph is ~75 MB); revisit only if the graph outgrows it
- [x] 014 Vector search (pgvector, cosine) — **DONE 2026-10-20, both 014a and 014b**
  - [x] **014a `rag/search.py`: query embedding + cosine top-k, index-backed and measured** ([note](learning/014a-vector-search.md)) — query **0.02 s**; `Index Scan using idx_chunks_embedding_hnsw` asserted by a test, not eyeballed; `hnsw.ef_search` held at `max(40, 2k)` so a large `--k` cannot quietly lose recall; read-only connection; query vectors cached separately from the document cache
  - [x] **014b the retrieval baseline. Done 2026-10-20** ([note](learning/014b-retrieval-baseline.md)) — 21 developer-chosen questions (10 ne / 5 rn / 6 en); mean recall@5 **100.0%**, rank-1 **20/20**, so the index loses nothing and needs no tuning; **2 questions returned all 5 hits from one document**, which is the argument for a per-document cap in 015
    - [x] both sides of the recall comparison are plan-guarded: the approximate path must show `Index Scan using idx_chunks_embedding_hnsw`, the exact path must not — guarding only one side leaves 100% recall available as a tautology
    - [x] **a similarity score cannot detect "no source":** the true negative scored **0.5476** against an answerable question's **0.5401**, so 016's "I am not sure" rule must not be a threshold
    - [ ] **carried to 015:** the developer fills the 105 blank `- verdict:` lines and `expected_url_substrings`; that turns `eval/reports/014b-baseline.md` into the regression gate 015 must beat
    - [ ] **carried to its own step:** 1,935 chunks (5.3%) of annual/progress reports leaked past `rag/selection.py`'s `annual_report` rule
- [x] 015 Keyword search + hybrid with RRF — **COMPLETE 2026-10-20, all six sub-steps.** The hybrid was measured and **not shipped** (9/20 → 7/20); alias expansion is directionally positive but unconfirmed (9/20 → 10/20 on one rescued question). Vector search remains the default retrieval path, and **no constant was tuned** — that is 017b's job, once 017 has enough questions to resolve a small change
  - [x] **015a keyword search + one shared normalisation. Done 2026-10-20** ([note](learning/015a-keyword-search.md)) — the `simple` config (Postgres has no Nepali stemmer); 009's joiner constraint finally honoured by one `normalise_for_search()` applied to documents *and* queries; OR default on coverage (20 of 21 questions vs AND's 9); `chunks.text` left byte-identical with a separate `text_search` column; 341.1 MB
    - [x] `pg_trgm` index still **not** created — nothing needs it yet, and the GIN index on the normalised column is what the measurements wanted
    - [x] ~~**carried to 015b:** the 0.24 s is `ts_rank` re-parsing `to_tsvector` per matching row~~ — **done in 015b-1** with a stored generated column; the capped candidate set was rejected (irreproducible top-k)
    - [x] ~~**carried to 015b:** rename `Hit.similarity` to `score`~~ — **done in 015b-1**
    - [ ] **carried to the hosted DB:** migration 003 + a reload, or hosted keyword search does not work
  - [x] **015b-1 the ranking cost, and one name for the score. Done 2026-10-20** ([note](learning/015b1-ranking-cost.md)) — migration 004's stored generated `tsvector`; keyword time **5.492 s -> 0.579 s** over the 21 questions (worst 0.593 -> 0.098 s at 10,481 matching rows), **all 21 top-5 identical** including `ts_rank` to six decimals; 341 -> 423.8 MB; `Hit.similarity` -> `Hit.score`
    - [ ] **carried:** the worst case is 98 ms, not the planned 20 ms — the rest is reading ~23 MB of tsvectors for 10,481 candidates, and the only lever left (capping) was rejected
    - [ ] **carried to the hosted DB:** migrations 003 **and 004** plus a reload; until then `db.check_db --target hosted` fails on the renamed index by design, and Neon needs the DIRECT connection string for the table rewrite and the GIN build
  - [x] **015b-2 RRF fusion. Done 2026-10-20** ([note](learning/015b2-rrf-fusion.md)) — `rag/fuse.py` with `RRF_K=60`, `FUSE_FETCH=30`, `fusion_key()` on `(source_url, chunk_index)`, frozen `FusedHit(hit, rrf_score, ranks)`; `hybrid_search()` and `--mode {vector,keyword,hybrid}`; suite **1550 passed / 1 skipped**; the degrade path verified at the CLI (stop-words-only query returns pure vector order, every hit `vector only`)
    - [x] the score-blindness invariant is pinned by tests that **fail under mutation** — the first version passed even with `hit.score` as the sort key
    - [x] a named mapping of legs instead of the positional `list[Hit]` this file first specified, so provenance survives into 015b-3
    - [x] ~~**carried to 015b-3:** fused hit@5 measures *agreement* at these constants~~ — **measured in 015b-3**: agreement does not mean relevance (6 `r` in 66 both-legs slots), and nothing was tuned
    - [ ] **still carried:** `_KEYWORD_SQL`'s `ORDER BY rank DESC, id` tie-break is unstable across a reload (`chunks.id` renumbers), so fused runs are not comparable across one
    - [ ] **still deferred:** the per-document cap — one hybrid run put 3 of 5 hits on one host, but adding a cap now would confound 015b-3
  - [x] **015b-3 the four numbers. Done 2026-10-20** ([note](learning/015b3-measuring-fusion.md)) — **the answer is no.** vector **9/20** hit@5 / 5/20 p@1 / 0.327 MRR; keyword 6/20 / 3/20 / 0.202; fused **7/20** / 5/20 / 0.292. Fusion lost q02/q07/q14, rescued q01, and never wins on any language split. 100% verdict coverage
    - [x] **015b-3a** `--mode hybrid` writes the worksheet *and* a machine-readable record (both legs at depth 30, per-question `overlap`, single-leg counts, and every unjudged top-5 hit); refuses to overwrite either file without `--force`
    - [x] **the planner judged the 117 newly surfaced hits** → `eval/verdicts/015b-model.json` (r=7, p=37, n=73; model-judged, **not** human-verified)
    - [x] **015b-3b** `eval/score.py` joins results to verdicts on `(question_id, source_url, chunk_index)`, raises on a conflicting mark, and treats an unjudged hit as *unknown* rather than a miss — flagging any affected number INCOMPLETE
    - [x] **yes, a crude `ts_rank` poisons the fused list:** q09's keyword leg is entirely procurement tender notices ("office" matched "Name of the Office:"), three of which reached the fused top-5, one at rank 1
    - [ ] **carried to the cleanup step:** 22 of the keyword leg's 95 top-5 slots are CLAUDE.md **Skip** categories (tenders, press releases, annual reports, firm lists) and 21 of the 22 are `n` — but over half the other noise is legitimate documents ranked wrongly, which cleanup will not fix
    - [ ] **carried to 017:** re-measure fusion after the cleanup, and only then consider a `RRF_K`/`FUSE_FETCH` sweep — chosen on one question split and confirmed on a held-out split
    - [ ] **carried to 017:** trim `eval/reports/015b-hybrid.json` (1.28 MB now, ~3 MB at 50+ questions) by dropping `title`/`office_name`/`excerpt` from the full-depth legs
  - [x] **015c-1 the alias table and query expansion. Done 2026-10-20** ([note](learning/015c1-alias-table.md)) — 21 concepts / 147 spellings in `rag/aliases.toml`; **all 29 Devanagari spellings corpus-verified** (`कार्यालय` 4,268 … `प्यान` 21) and a DB-gated test keeps it so; `expand_query()` substitutes in place so a variant differs from the query **only** by the swapped aliases; q08's keyword leg goes **0 hits → 30** via its Devanagari variant; all 10 `ne` questions expand to one element, so they cannot regress
    - [x] ~~q08 "returns 0 hits from both vector and keyword search"~~ — **that was wrong.** Its *vector* leg returns 5 hits (014b judged them); the *keyword* leg is empty, because no chunk contains the Latin spellings. Term selection works fine: four terms
    - [ ] **carried to 015c-2:** per-concept firing counts, to settle whether `office` (`कार्यालय`, 4,268 chunks) and `online` earn their place or just add IDF-less noise
    - [ ] **carried past the cleanup:** no Devanagari→English expansion yet — it would import exactly the English report/handbook noise 015b-3 measured into the 9 questions whose keyword leg already works
  - [x] **015c-2 fuse the variants and measure. Done 2026-10-20** ([note](learning/015c2-measuring-aliases.md)) — `variant_search()` builds one leg per variant; `alias_vector` **10/20** hit@5 / 6/20 p@1 / 0.375 MRR against vector's 9/20 / 5/20 / 0.327, and `alias_hybrid` 10/20 / 5/20 / 0.331. `rn` 2/5 → 3/5; `en` flat at 2/6 with MRR slipping 0.250 → 0.222; `ne` identical by construction. 100% verdict coverage
    - [x] **a planner mark was corrected after review:** q08's citizenship-rules chunk 4 was marked `r` from a 300-character excerpt; the full 1,914 characters carry an expired "before the Constituent Assembly election" deadline, so it is `p`. The gain fell from two questions to one, and from 11/20 to 10/20
    - [x] the Devanagari guarantee is **mechanical**, not hoped for: all 10 single-variant questions match baseline exactly, and the JSON build raises if they ever do not
    - [ ] **carried to 017b:** the untested hypothesis that `keyword:0` (a Romanized query against a Devanagari corpus) is what costs `alias_hybrid` q02 — test by dropping it for non-Devanagari queries
    - [ ] **carried to 017b:** variants are near-duplicates, so agreement between them is weak evidence; any constant sweep must account for that
- [x] 016 Answer generation with Gemini — citations with crawl dates, and "I don't know" when retrieval is weak or sources conflict. **COMPLETE 2026-10-22** (016a-1, 016a-2, 016b-1, 016b-2, 016c)
  - [x] **016a-1 the query language classifier. Done 2026-10-21** ([note](learning/016a1-query-language.md)) — `rag/language.py`, 21/21 on the smoke labels, mutation-tested from both sides of the 0.5 threshold; **developer decision: `rn` is answered in Devanagari Nepali**
  - [x] **016a-2 the prompt, the JSON contract and the grounding validator. Done 2026-10-21** ([note](learning/016a2-answer-contract.md)) — `rag/answer.py` + `rag/prompts/answer_v1.md`, **entirely offline: zero live LLM calls**, so the step cost nothing against the free tier and every rule is unit-tested. 80 tests in `tests/test_answer.py`, suite **1765 passed / 1 skipped**, `ruff check` clean, **32 hand mutations across two rounds all caught**, review **APPROVE** with no must-fix. Contract: `{abstained, language, claims[{text, source_ids, span}], abstain_reason}`. Validator rules: keys/types; abstain-claims consistency; every `source_ids` entry exists (ids 0 and negative rejected); **span must be a substring of a CITED chunk**; **every number in the claim must appear in a cited chunk**; `language` must equal the code-decided label. Then **any problem means abstain** — serving a failed answer is never correct. Developer decision 2026-10-21: **spans + digits**, office-name grounding deferred to 016c
    - [x] **the abstain rule reads no score, and it is proven, not asserted.** `Hit.score` appears nowhere in `rag/answer.py`. A test forces every score to 0.0 then 1.0 and requires identical verdicts **and** identical problem lists; it is **non-vacuous** because the four verdicts are `[True, False, False, False]`. 014b's finding is why: q21 scored **0.5476**, *above* an answerable question's **0.5401**, so no threshold separates them — but a string check against cited text cannot be fooled that way
    - [x] **a rule can be perfectly enforced and still demand nothing — the step's real lesson.** The span rule worked, had tests, and survived 21 mutations. Review then found that a span of **`।`** passed: the Devanagari danda ends almost every Nepali sentence, so it is a substring of nearly every chunk. Since only digits were otherwise checked, **a claim containing no numbers was checked by nothing at all.** The planner reproduced it (`।`, `प`, `रा`, `सेवा` all passed) and its closure. Fixed with `MIN_SPAN_TOKENS = 2` / `MIN_SPAN_CHARS = 8` and a `span_too_short` code. **Mutation testing proves a test can fail; it says nothing about the weakest input that satisfies the rule.** That is a different question, and it is the one to ask of every validation rule from here on
    - [x] **Nepali groups numbers by lakh, and the first comma rule did not.** `१,००,०००` tokenised as `{'1','00000'}`, which would have caused false abstains on exactly the fee amounts this product exists to report. Now `१,००,०००`, `1,00,000`, `100000`, `१००,०००` and `100,000` all fold to one token; `150000` still correctly fails. Digits fold both directions (`१०००` == `1000`) reusing `rag/normalise.py`, and numbers match as **whole tokens** so `10` does not match inside `1000`
    - [x] **a model copies its example.** The first prompt showed an **English** example for every language. A small model follows the example's language, and the `language` check cannot catch it because the model fills that field itself — it would return `"language": "ne"` with English prose. Now a per-language example block, plus an explicit line that the examples show only the SHAPE
    - [x] **the prompt forbids numbering claims or steps**, because "Step 2 is ..." would be rejected by the number rule — and procedural steps are the most common shape of answer this product gives, so that would have abstained constantly on good answers. Steps go in separate ordered claims
    - [x] **the model is never shown a URL.** It gets id, title, office, crawl_date and the OCR flag and cites by **id**; the app resolves `hits[id - 1]` to the real URL and crawl date. A model that copies URLs mangles them, and CLAUDE.md requires real links with crawl dates. The 1-based numbering is duplicated by convention between `build_prompt`'s `enumerate(start=1)` and the validator's `hits[sid - 1]`, so a test now pins that the prompt labels the second hit `id: 2`
    - [x] **two guards the brief did not ask for, kept:** a **prompt-injection guard** (SOURCES and QUESTION are data, not instructions — every chunk is crawled from the open web) and an **OCR caution** (abstain rather than repeat a doubtful digit from an `is_ocr` source). The second is unenforceable by code but leans the safe way
    - [ ] **carried to 016c: the span floor is a GUESS.** 2 tokens / 8 characters, untuned, with a visibly arbitrary cut — a bare `रू. ५००` is 7 characters and is **rejected** while `रु. १०००` is 8 and passes. There is no corpus of real model spans yet; 016c is the first chance to tune it, and the code comment says so
    - [ ] **carried to 016c: the prompt promises more than the validator enforces.** Prompt rule 3 forbids inventing a fee, deadline, document name **or office name**, but only numbers and spans are machine-checked. Office-name grounding was deliberately deferred
    - [ ] **carried to 016c: the validator cannot check that a claim's MEANING matches its span.** A real span attached to a wrong claim, with no numbers in it, passes. Only measurement catches that
    - [ ] **carried: word-numbers are not detected** ("one thousand"), and a date like `2081` is treated as a number that must also appear in a cited source. A list written `5,10` folds to `510`. All conservative — they can only make a comparison stricter, never invent a match
    - [x] **closed by 016b-2: live behaviour is now measured.** Gemini does copy verbatim Devanagari spans, the span floor was never hit, and the one validation failure in 21 questions was a **fabricated** span, not a paraphrase
  - [x] **016b the CLI and the first live calls. Done 2026-10-21** — split in two 2026-10-21 because the whole thing exceeded CLAUDE.md's ~5 file / ~200 line step limit. **Developer decisions 2026-10-21:** on a grounding-validation failure, **abstain and log the failure** with its problem codes (no corrective retry — measure the honest one-call pass rate before building rescue machinery); and spend **all 21 smoke questions** on live calls, which is trivial against the Flash-Lite free tier and is the only way to answer the step's real risk
    - [x] **016b-1 backoff and the answer cache. Done 2026-10-21** ([note](learning/016b1-backoff-and-cache.md)) — offline, **zero live calls**. `RetryingProvider` wraps any `LLMProvider` (4 attempts, `min(30, 2*2**n)` scaled by 0.5-1.0 jitter, so jitter-off gives exactly `[2, 4, 8]`s) and `rag/answer_cache.py` holds `AnswerCache` + `cache_key()` in gitignored `data/cache/`. 37 tests, suite **1802 passed / 1 skipped**, `ruff check` clean, 25 mutations, review **APPROVE** no must-fix. Planner reproduced independently: the delay sequence, the five non-retried kinds, mid-sequence recovery, 4 attempts producing only 3 sleeps, non-`LLMError` pass-through, and all seven cache-key cases
      - [x] **only `QUOTA_EXHAUSTED` is retried.** `INVALID_KEY`, `REGION_BLOCKED`, `MODEL_NOT_FOUND`, `MISSING_CONFIG` and `UNKNOWN` raise on the first call with no sleep, each pinned by its own test — retrying a rejected key cannot help and hammers the provider
      - [x] **A VACUOUS TEST WAS HIDING A REAL PRIVACY LEAK — the most valuable thing this step produced.** `test_retry_error_message_has_no_prompt_or_key` asserted the prompt was absent from the error message and passed, but **could not fail**: the message is a fixed string, so the prompt was never going to be in it. Rewritten to be able to fail — a canary prompt echoed in the provider's error, plus a walk of the whole `__cause__`/`__context__` chain — **the canary leaked.** `RetryingProvider` raised `from exc`, so `__cause__` carried the provider's original error, and a traceback in a log would have carried **the citizen's question and the retrieved government chunks**. Fixed by raising the exhausted-quota error with no `from`. Trade-off taken deliberately: a debugging trail is lost on that one error, which is fine because "still 429 after 4 attempts" needs no explanation, while leaking a question into a log is not
      - [x] **`raise X from exc` is a data-leak path.** Normally good practice, but the trail carries whatever the original exception's text held — and an API error commonly echoes the request
      - [x] **the cache key contains everything that would change the right answer, and nothing else.** sha256 over JSON of `[normalised question, language, prompt_version, [[source_url, chunk_index, sha256(NFC(text))], ...]]`. JSON rather than a delimiter join, so a `|` or `,` in a question or URL cannot collide
      - [x] **the planner's first key spec was wrong, and it mattered.** The brief said key on `(source_url, chunk_index)` — right about *identity*, silent about *content*. The planner then rewrote a chunk's text (`वडा` -> `जिल्ला`, plus `शुल्क रू. ५००`) and the cache still **HIT**. For a product that exists to tell citizens what a service costs, serving a stale fee under a citation that looks current is the worst failure this cache could have. Fixed with a per-chunk text hash; a one-character change now misses
      - [x] **deliberately OUT of the key:** `chunk_id` (reassigned by every TRUNCATE-and-reload, so keying on it would miss after every reload for nothing — the identity-vs-surrogate point from [017c-3](learning/017c3-loader-gap-check.md)); `crawl_date` (identical text is still grounded, and citations render from the **live** hits, not the cached row); and `score`, `title`, `office_name`, `citation_urls`, `document_type`, `is_ocr`, `language`, `token_count`. A test pins all of them **and** asserts the listed fields are exactly the `Hit` dataclass fields, so a field added to `Hit` later fails the test until someone decides which side it belongs on
      - [x] **abstentions are not cached** — an abstention is a failure a better prompt or corpus may fix, and caching it would deny it a fresh chance
      - [ ] **carried, PRIVACY, for 016b-2 and 018: the leak is closed only for the exhausted-quota error.** A non-quota `LLMError` is still re-raised as-is and keeps its `__cause__` from `classify_error`, which is the raw SDK exception. Planner verified both sides: canary absent from the quota error's chain and printed traceback, still present in a non-quota error's chain. **Do not log `LLMError` tracebacks without stripping the chain**
      - [ ] **carried: `Retry-After` is ignored** — a 429 saying "retry in 40 s" still gets 2, 4, 8. Deliberate: parsing a hint means reading SDK exception shapes, which `classify_error` avoids by design because they move between versions. And a *daily* quota will not clear in ~14 s, so the cache fallback and the friendly message are the real handling
      - [ ] **carried: `ErrorKind.UNKNOWN` is not retried**, though its own help text says it covers network blips. Open question; left at CLAUDE.md's literal wording (429 / `RESOURCE_EXHAUSTED` only)
      - [ ] **carried to 016b-2: a lone surrogate crashes `cache_key`** with `UnicodeEncodeError`, and the sqlite insert too. Handle at the input boundary — the CLI should normalise or reject, and 018's endpoint must
      - [ ] **carried to 016b-2/018: `sqlite3.connect` defaults to `check_same_thread=True`**, so one shared `AnswerCache` across FastAPI's threadpool will raise. Open per request, or `check_same_thread=False` plus a lock
      - [ ] **carried to 016b-2: `cache.get()` returns the answer UNVALIDATED.** Re-run `validate_grounding` against the live hits before serving a cached answer — the text hash makes it theoretically unnecessary, but serving an ungrounded answer is the one outcome this whole design exists to prevent
      - [ ] **carried: the cache stores the raw question text.** CLAUDE.md sanctions logging questions locally and the file is gitignored, but revisit before any hosted deployment (Individual Privacy Act, 2075). Concurrent multi-process writes are untested
    - [x] **016b-2 the CLI and the 21 live calls. Done 2026-10-21** ([note](learning/016b2-the-ask-cli.md)) — `python -m rag.ask "<question>"`: normalise → `classify_query_language` → vector k=5 → `build_prompt` → **one** call through `RetryingProvider` → `decide_answer` → claims with inline `[n]` markers over a Sources block carrying each cited page's URL and crawl date. `eval/run_answers.py` spends the 21-question smoke set into `eval/reports/016b-answers.jsonl`. 36 tests, suite **1838 passed / 1 skipped**, `ruff check` clean, review **APPROVE** no must-fix
      - [x] **Gate PASSED: q21 abstained.** The true-negative question 016 existed to prove "I am not sure" on
      - [x] **The step's real risk is retired: Gemini DOES copy verbatim Devanagari spans.** Of 21 questions exactly **one** (q06) failed grounding validation. The span rule is viable and 016a-2 needs no rework
      - [x] **Final live run (`--delay 5`): 4 answered / 17 abstained / 0 unavailable / 0 error.** One-call grounded pass rate **4/21**. Of the 17 abstentions, **16 are the model's own**: **4** partial-coverage refusals (q03, q05, q07, q17 — prompt rule 3, "no partial answers") and **12** "the sources do not cover this" (q02, q08–q12, q15, q16, q18–q21). So the bottleneck is **retrieval, not generation** — consistent with 017a/017c's hit@5 of 9/20
      - [x] **Language classifier confirmed live: 21/21** (10 ne / 5 rn / 6 en), 0 mismatches against the labels. First live evidence for 016a-1
      - [x] latency on `gemini-flash-lite-latest`: min 1183 ms, median 1493 ms, max 2134 ms (n=18). Query vectors were all pre-cached, so this is model time alone
      - [x] all four carried items from 016b-1 closed: the lone surrogate is refused in `normalise_question` before the cache or the provider is reached; `cache.get()`'s answer is re-judged with `decide(...)` against the **live** hits and a failed re-check counts as a MISS; `LLMError` is reported as `kind` + `fix` only, never a traceback or a `__cause__` chain; citations resolve from `hits[id - 1]`
      - [ ] **carried to 016c, THE FINDING OF THIS STEP: the model fabricated a verbatim span.** q06's answer carried a span it labelled a verbatim copy and cited to `ird.gov.np`. Searched whitespace-normalised against all 30,894 chunks the full span occurs **0** times and even its first 40 characters occur **0** times, while its fragments do (`दरखास्त फारम पूर्ण रुपमा फरी` in 1 chunk, `कार्यालयहरुमा दरखास्त गर्न सकिन्छ` in 6). It stitched a fluent sentence out of fragments of real text and presented the whole as quoted — and a plain substring test caught it. **Reproduced in all three live runs of the day.** Without rule 4 it would have reached a citizen as grounded fact with a real citation attached
      - [ ] **carried to 016c: the contract catches INVENTED numbers but not MISASSEMBLED ones.** q14 served "$30 for 15 days, $50 for 30 days, $125 for 90 days" on a span lifted from a visa fee table (`15 Days
$30
USD
30 Days
$50
90 Days
$125`). Planner ran `validate_grounding` against that real chunk and span: the truthful claim ACCEPTED, **"$125 for 15 days … $30 for 90 days" also ACCEPTED**, **"$30 for 90 days" also ACCEPTED**, only "$47 for 15 days" REJECTED. Cause: the span is a table fragment holding every number, so rule 5 is trivially satisfied and rule 4 only proves the span is present. A fee table is the worst case, and a wrong pairing is exactly the harm CLAUDE.md names. A limit of 016a-2's contract, not a defect introduced here
      - [ ] **carried to 016c: is prompt rule 3 too strict?** 4 of 21 refusals were the model finding relevant material and refusing because the sources did not cover the *whole* procedure. A 5-chunk window rarely holds a complete procedure, so rule 3 is in tension with chunked retrieval. Note CLAUDE.md does not forbid partial answers — it requires saying when retrieval is weak; "no partial answers" was the planner's own addition in `answer_v1.md`
      - [ ] **carried to 016c: ब/व orthography.** Nepali government text carries non-standard spellings — `ब्यक्तिगत` in 67 chunks against `व्यक्तिगत` in 971 — and a model told to copy verbatim will tend to normalise them, which the span rule would reject. Not what caused q06 (the fragments match under either spelling; the planner's first hypothesis was wrong), but it will bite once retrieval improves. Candidate: fold the equivalence into `_norm`, as it already folds whitespace
      - [ ] **carried, with evidence now: should `ErrorKind.UNKNOWN` / 503 be retried?** The unthrottled run sent 18 calls in ~40 s, past the free tier's ~15/min: q20 returned `unavailable` after exhausting its retries and **q21 returned `error`/`UNKNOWN` — a 503, costing the step's gate a measurement on that run**. A transient 503 "try again later" is as waitable as a 429. Hence `--delay` (default 0; `--delay 5` fits 21 questions). Developer's call, and it touches `rag/llm.py`
      - [ ] **carried to 016c: the report cannot show a failure's retrieved hits.** A validation failure's row carries `rejected_raw` + `problem_details`, but `sources` is empty (`Decision.answer` is None), so checking a rejected span against its own top-5 means re-running `retrieve`. The planner did exactly that to diagnose q06
      - [ ] **carried: `rag/answer.py`'s `_render_source` shows the model a full microsecond `crawl_date`.** Harmless (rendering takes the date from the live hits, and `rag/ask.py` now renders a plain day) but it is prompt noise. Note `Hit.crawl_date` is annotated `date` in `rag/search.py` and the database hands back a `datetime` — the annotation lies, and the fix was made at the rendering boundary rather than in the dataclass
      - [ ] **carried: `--mode alias` was never exercised live.** Offline-tested only; the flag path is unmeasured
      - [ ] **operational, not committed: `.env`'s `LLM_MODEL` moved from `gemini-flash-latest` to `gemini-flash-lite-latest`.** The former returned 503 "high demand" on 4 of 5 probe calls at a 46 s mean; the latter answered 5/5 at 722 ms. `gemini-2.5-flash` and `gemini-2.5-flash-lite` both MODEL_NOT_FOUND on this key. CLAUDE.md keeps the model name in `.env` alone, so nothing was committed
  - [x] **016c measure answer quality separately from retrieval. COMPLETE 2026-10-22** ([note](learning/016c-answer-quality.md)) — all six passes of 016b-2's agenda as ONE step at the developer's request, **offline end to end: zero LLM calls, and `answer_v1.md` untouched**, so 016b's report stays attributable to the same prompt version. Suite **1886 passed, 1 skipped**. Gate **passes: `u`=0** over the 11 served claims (`g`=7, `p`=2, **`x`=2**, `w`=0) — and the gate number alone was not enough, see below. New tooling: `eval/judge_answers.py` (`--worksheet` / `--template` / `--score`, database access injectable so tests need no Postgres) and the verdicts in `eval/verdicts/016c-claims.json`
    - [x] **the finding of the step: a claim can be faithful to its chunk and still be the wrong answer.** q13's two claims quote Steps 9 and 10 verbatim, but that chunk addresses an **employer** while the question was a citizen asking how *they* register — it sends a citizen to a portal they cannot log into. Not `u` (the text is there) and `p` understated it, so a fifth code **`x`** was added and `--score` reports **"SHOULD NOT HAVE BEEN SERVED (u + x)"**. Neither 016a-2's validator nor the original scale can see question-against-answer; only reading could
    - [x] **the misassembled-number hole is closed, in three rules.** **7a** span tightness (a span may not carry a number the claim does not assert) closes `$30 for 90 days` but **not** the swap; **7b** at most 2 distinct numbers per claim kills the swap; **7c** ambiguous number reuse, found by the reviewer *after* 7a/7b shipped, closes `"30 days costs $30"` — which passed both and is false. The reviewer's proposed multiset fix was **tested and does not work** (claim and span are both `{30: 2}`); two positional designs were rejected at planning for needing a constant fitted to one example. The fix rejects **by construction**: if a claim asserts the same number twice, label and value cannot be told apart, so abstain
    - [x] **the span floor was DELETED, not tuned.** All 13 real model spans measured: shortest **32 chars / 4 tokens** against a floor of 8, so nothing had ever come within 24 characters and the sample near the boundary was **zero**. `MIN_SPAN_CHARS` is gone (a test pins its absence), replaced by a structural rule (≥2 tokens, ≥1 carrying a letter or digit), which kills the cliff where `रू. ५००` was rejected and `रु. १०००` passed
    - [x] **ब/व folded in `rag/answer.py`'s `_norm` ONLY.** The carried note said to put it in `normalise_for_search`; that function runs at load time to build `chunks.text_search` with `text_search_tsv` a STORED generated column over it, so changing it would desynchronise **30,894 rows** and need a full reload. Corpus: `ब्यक्तिगत` 67 / `व्यक्तिगत` 971, `ब्यवसाय` 51 / `व्यवसाय` 1330, `बिदेश` 120 / `विदेश` 1869
    - [x] **rule 3 stays (developer's decision), and the evidence vindicated it.** The planner cross-referenced the refusals, found 7 with an `r`-marked chunk in the top 5, and argued for loosening rule 3. Reading the full chunks reversed it: **all 8 refusals judged are `c` (correct), 0 missed.** q15's `r` chunk is a real "Procedure of Obtaining Nepali Driving Licence" — for **foreign mission officials and their spouses**; answering from it would have produced exactly the q13 defect. A planner hypothesis the evidence killed
    - [x] **F: the report now records every retrieved hit**, not just cited ones, so a rejection is judgeable without re-running the model. `eval/reports/016b-answers.jsonl` was NOT backfilled and is unchanged — it is the record of a live run
    - [x] **`eval/reports/016c-worksheet.md` is deliberately NOT committed** (gitignored). It carries the full text of every retrieved chunk, which includes q10's roster of individuals — **37 distinct passport numbers** alongside names and parents' names. Regenerate it locally with `--worksheet`; the verdicts in `eval/verdicts/016c-claims.json` are the durable artifact and carry no personal data. **This check also found the same data ALREADY COMMITTED in four older report files — see 017f**
    - [ ] **carried: the measured cost is 1 of 11 served claims — q14's, which was CORRECT.** Accepted explicitly by the developer: the validator cannot verify a pairing, so abstaining is the safe direction. Not free, and not to be presented as free
    - [ ] **carried: rule 7a's real false-abstain rate is unknown.** The reviewer suspects it rejects spans carrying list markers or section numbers (`१. आवेदन फारम`) the claim does not assert. Cost on the 11 served claims is **zero**, but Nepali government text is heavily numbered — watch the abstain rate in the next live run
    - [ ] **carried: 8 of the 16 refusals are UNJUDGED and `--score` prints INCOMPLETE until they are not.** They were deliberately not inferred as `c` from the absence of an `r` mark, because this step is what proved those marks unreliable in both directions
    - [ ] **carried: q03's refusal was right for the wrong reason.** Passport fees *are* in its retrieved chunks, abundantly — but as OCR with the table structure destroyed, so prompt rule 7 independently justifies abstaining. The model cited "multiple fees" instead. Relevant to 017d/017e triage: the customs tariff (q17) is the same shape
    - [ ] **carried, process: this step touched ~8 code and test files against CLAUDE.md's ~5-file guideline**, a direct consequence of doing all six passes as one step rather than four. Recorded rather than hidden
    - [ ] **the reviewer's teaching point, worth carrying past this step:** every number rule we have — 4, 5, 7a, 7b — compares **sets**, and sets forget both repetition and position. A guard against recombination must be tested against a deliberately false claim that *reuses a value*. That is the test nobody wrote, which is why 7c's hole survived a green suite and a passing acceptance table
  - [ ] built on plain `vector` retrieval, with `alias_vector` behind a flag (developer decision 2026-10-21): a 1-question gain must not become the default silently
- [x] **017a Corpus cleanup. Done 2026-10-21** ([note](learning/017a-corpus-cleanup.md)) — out of sequence at the developer's request, and finally numbered: this file called for it four separate times without ever giving it a number, which is how a step quietly does not happen. 36,644 -> **31,397** chunks (-14.3%), 423.8 -> 368.2 MB, and **no measured retrieval gain** (hit@5 9/20, p@1 5/20, MRR 0.327, all identical; a floor, since 8 of 100 slots are unjudged). Concentration **worse**: 2 -> 4 single-document questions
  - [x] `annual_report` widened: English "progress report" phrasings, a filename rule requiring a YEAR (so `annual_fee_schedule.pdf` survives), more Nepali phrasings, and both vowel spellings of प्रगति after a **560-chunk** document escaped over one vowel while sitting in two of q01's five slots
  - [x] document-level Preeti damage at a 10% cut: `mark_initial_counts()` in `processing/unicode_damage.py`, 102 documents / 2,900 chunks dropped; the unit is the document because the measure undercounts, seeing only word-INITIAL corruption
  - [ ] **carried: the developer's verdict on 13 held documents / 90 chunks** — damaged text still in the index on purpose
  - [ ] **carried to 017b: `--mode hybrid` no longer runs** (keyword plan guard vs a seq scan on the smaller table); nothing was weakened to make it pass
  - [ ] **carried: two unmeasured holes** — a damaged appendix inside a long clean PDF, and documents shorter than ~one chunk escaping `MIN_DAMAGE_WORDS`
- [x] **017a-2 the damage verdicts become data. Done 2026-10-21** ([note](learning/017a2-damage-verdicts.md)) — `rag/damaged_reviewed.toml` with `drop` / `reocr` / `keep`; all 13 held documents reviewed (7 drop, 6 reocr); 31,397 -> **31,307** chunks; suite 1664 passed / 1 skipped
  - [x] **the eval carries +/-1 question of HNSW rebuild noise** — the same corpus read 9/20, 8/20, 9/20 across rebuilds, so no one-point claim on this set means anything. Verified it was not the cleanup: pre-017a and current rules keep identical chunk sets for both documents involved
  - [ ] **carried: `db/load_chunks.py`'s self-match check is probabilistic** — an approximate search with no `hnsw.ef_search`, on a different probe each run; it failed once here and never again
  - [ ] **carried to 017: can 014b's approximate-vs-exact recall check actually catch a miss?** It read 100% for a q07 top-5 that omitted a higher-scoring chunk
  - [ ] **carried: run step 009 over the 6 re-OCR documents**, and make the chunker prefer the OCR record
- [x] **017c Raw-Preeti audit and fix. COMPLETE 2026-10-21** (017c-1 the audit, 017c-2 the floor). Audited 2026-10-21 in 017c-1, and **the first audit's numbers did not survive it**: the genuine footprint is **~11 documents / ~313 chunks**, not the 17/306 or 16/354 this file had carried, and the "855 kept chunks" figure does not reproduce either. Of the 25 documents `detect_preeti` flags per chunk, **15 are OCR-layer false positives** that must not be touched. Worst genuine case, the one figure that did reproduce: **`ऐन र नियमावली`** (mowcsc) at **134 of its 149 chunks** — acts and regulations reading `cfjZos ;dGjo ug]{,` where it should read आवश्यक समन्वय गर्ने. CLAUDE.md: "Never send unconverted Preeti text to embeddings." 017a's damage rule cannot catch these: raw Preeti is Latin characters, not Devanagari carrying word-initial marks — a different signature entirely
  - [x] **017c-1 diagnose, no pipeline change. Done 2026-10-21** ([note](learning/017c1-raw-preeti-audit.md)) — zero code changes, suite 1664 passed / 1 skipped, every figure below reproduced independently by the planner. **The counts this file carried were not reproducible.** Neither 17/306 nor 16/354 nor the "855 kept chunks" could be recovered from 8 `min_share` values across 4 chunk universes; only `ऐन र नियमावली` at 134 of 149 survived. *An audit figure recorded without its method is a memory, not a measurement.* Measured instead: `detect_preeti` per chunk over 31,307 kept chunks (8,502 documents) flags **336 chunks / 25 documents**, which split **A. 7 docs / 272 chunks genuine raw Preeti**, **B. 3 docs / 4 chunks Latin junk that is not Preeti**, **C. 15 docs / 60 chunks OCR-layer FALSE POSITIVES** (English passport tables; the detector fires on `; [ ] |`). A **tier D** the chunk-level detector misses entirely: 4 documents carrying real Preeti *lines* in chunks that fail the chunk gate (~25 chunks). Genuine footprint **~11 documents / ~313 chunks**
    - [x] **the hypothesis was half right — there are TWO causes.** Cause 1, mixed-script document pulling Latin share under `_MIN_LATIN_SHARE = 0.9`: 8 of the 11, extreme case the mofa Standing-Lists at **0.019** (98% Unicode, 22 Preeti lines in ~1,000). Cause 2, the **stopword veto** `_MAX_STOPWORD_SHARE = 0.10`: 3 documents, two of them at Latin share **1.000** and **0.9991** where the Unicode-run story does not apply at all. opmcm `11` fails by **0.0014** on pure Preeti text, the `[a-z]+` tokeniser reading `to`/`in`/`of` out of Preeti — the blind spot `detect_preeti`'s own docstring admits. `_SHARE_PER_LINE = 0.01` never ran for any of them, since it runs only after the document is confirmed
    - [x] **all 11 were routed `usable` by 008c** with reason `no_evidence_of_a_problem`, so the raw text layer went straight to the chunker
    - [x] **the "7 have OCR chunks beside the broken record" premise is FALSE.** `is_ocr` is uniform per document and no genuine Preeti document has an OCR sidecar for its own body hash. The real duplicate is different: nepalpolice `jawan-final-2079-11-18.pdf` is indexed at **four URLs** — two OCR copies, one clean text copy, one raw-Preeti copy
    - [x] **conversion is not the quick fix it looks like.** Of **244 existing Preeti sidecars (008d), only 4 are `safe_to_chunk`**; 240 are quarantined. Two conversion trials on the 11 left visible residual damage (`उBम` for उद्यम, `एेन` for ऐन) from unmapped special keys (`B Ë Q ¶ ª`) and extraction-order damage. The repo can convert Preeti; it cannot pass its own quarantine bar
    - [ ] **carried to a later step: fix the two causes at routing time** — count only non-OCR text for the Latin share, and fix the `[a-z]+` stopword tokeniser. Not done in 017c: it changes `legacy_text.py` gates that 244 sidecars and the whole corpus depend on, so it needs a re-route to prove no regression
    - [ ] **carried: tier D is under-evidenced** — 4 documents / ~25 chunks resting on 4 sample lines each plus line counts, not a full read
    - *Kept for the record — what 017c-1 was asked, and how it came back.* The brief said: "Why did each of the 17 escape conversion? Hypothesis to confirm, not assume: `legacy_text`'s gates are document- and line-level (`_MIN_LATIN_SHARE = 0.9`, and per-line conversion only once the DOCUMENT is confidently Preeti), so a Preeti **run inside a mostly-Unicode document** passes every gate. Also split the 17: **7 already have OCR chunks** ... the other **10** have no OCR variant." Outcome: the gate hypothesis holds for 8 of 11 but misses a second cause entirely, the OCR split was false, and the count itself did not exist. Writing the hypothesis down as a hypothesis is what made it checkable
  - [x] **017c-2 the safety floor. Done 2026-10-21** ([note](learning/017c2-raw-preeti-floor.md)) — `document_raw_preeti` / `RULE_RAW_PREETI`, a fourth rule in `rag/selection.py`. Kept chunks **31,307 -> 30,894** (-413), documents 8,502 -> 8,495, 17 documents affected. **0 `is_ocr=True` chunks dropped** and **0 residual Preeti chunks inside any triggered document**, both verified independently by the planner. Suite **1679 passed / 1 skipped / 0 failed**, `ruff check` clean, review **APPROVED** with no must-fix items. All 7 tier-A documents dropped whole, `ऐन र नियमावली` (share 0.805, 149 chunks) among them; all 4 tier-D documents now handled. **Nothing was reloaded** — the index still holds the old selection
    - [x] **the first implementation was wrong, and the cost was measurable.** Dropping every triggered document whole removed **826 chunks of which 499 held no Preeti at all** — including **181 clean chunks of an OPMCM progress report** whose only defect was a Preeti title page reading प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय, and the clean halves of both mofa Standing-Lists. The planner's constraint ("do not leave a Preeti run's clean-looking neighbours behind") is true for a dense document and was **over-applied** to sparse ones; it was the planner's inference, not a finding of 017c-1. Fixed by splitting the **removal unit** from the **trigger**: dense documents drop whole, sparse ones lose only the chunks containing a Preeti line. **413 dropped, 75 clean lost**, all from genuinely dense documents
    - [x] **the trigger stays document-level on a line-level count** (`MIN_LINE_CHARS = 20`), deliberately not reusing the whole-document `detect_preeti` gate — that is the gate that failed in 017c-1, and it is also what catches the sparse tier-D documents a per-chunk detector misses
    - [x] **`RAW_PREETI_DENSE_SHARE = 0.20` sits in an empty measured gap.** Triggered-document shares run `.004 .014 .015 .046 .058 .096 .145 .146 .149 .156` then `.244 .261 .322 .408 .447 .520 .805`: nothing between **0.156 and 0.244**, so any cut inside it behaves identically today. The code says *the gap, not the value, is the evidence*
    - [x] **`MIN_PREETI_LINES` lowered 12 -> 10 because the density split made being wrong cheap** — a sparse false positive now costs a few chunks, not a document. That caught the `ssf second-quaterly-report-2077` the 12-line version missed. Note the gap depends on the count: the gap that holds at 12 lines is not the one that holds at 10
    - [x] **`is_ocr=False` only**, the constraint that protects real content: 15 OCR documents / 60 chunks are `detect_preeti` false positives (English passport and name tables, Tesseract noise, firing on `; [ ] |`). Pinned by a test using one `source_url` holding both OCR and non-OCR chunks
    - [x] **no review escape hatch** — it overrides a `keep` verdict and a hold, because those are rulings about *damage*, not about Preeti
    - [ ] **carried: the floor is NOT a guarantee.** **19 Preeti-flagged chunks across 14 documents remain in the kept set**, sitting below the 10-line trigger (`Service price rate new.pdf` 5, `Security_Council_Committee.pdf` 2, three sealed-quotation `.docx` files). 017c-1 named most as per-line false positives, which is why the minimum count exists — but they are **unverified**, so CLAUDE.md's rule is enforced approximately, not absolutely
    - [ ] **carried: the rule's name over-claims for 4 of the 17 documents.** `Sanction_List(2).pdf`, `Sanction_List760506`, `school-notice-2080-10-03` and `1712154002_82.PDF` are **not Preeti**. The first is an English UN sanctions list whose columns interleaved during extraction (`L P i R st o e J d E C on T : A 26 .k`), firing the detector on Latin plus dense punctuation. Unusable either way, so dropping is harmless; documented in the code rather than special-cased. "Unusable" rests on a few sample lines each
    - [ ] **carried: a judgement call the developer can overrule** — 1 chunk from each of the two moha `/directory` pages was dropped after being read in full (unrendered `{{ member.name }}` template debris, a designation list, the site footer). The other 13 chunks of each page stay
    - [ ] **carried: a Preeti line under 20 non-space characters is never judged**, so it can survive inside a kept chunk of a sparse triggered document — the designed trade-off of `MIN_LINE_CHARS`
    - [x] **the step left the audit trail broken, and the reload dry-run caught it.** `rag/embed_run.py`'s `_print_selection` never learned about rule 4, so its subtotals summed to 31,307 against a reported `kept` of 30,894 — 413 chunks leaving the corpus without appearing in the breakdown, in the very report a reload is recorded from. The file's own 017a-era comment states the invariant it broke: *"a rule that drops thousands of chunks silently is how a corpus quietly loses content, and the subtotals above must add up to `kept`."* Fixed with a `dropped, raw Preeti:` line, plus **a rule-agnostic test that iterates the `RULE_*` constants** so a future rule 5 cannot break it the same silent way. The planner mutation-tested it: reverting the print line makes it fail. `db/load_chunks.py` does not break drops down by rule, so it needed nothing
    - [x] **pattern worth carrying into 017d and 017e: both of this step's real defects were in the REPORTING, not the logic.** The 499 wrongly-dropped clean chunks and this missing subtotal both survived a green suite and a matching planned count, and both were caught only by checking whether the numbers added up
  - [x] **017c-3 the loader learns that a gap can be legitimate. Done 2026-10-21** ([note](learning/017c3-loader-gap-check.md)) — **the reload was blocked**, and the block was a consequence of 017c-2's density split that nobody anticipated. `db/load_chunks.py` asserted every kept document's `chunk_index` forms a contiguous `0..n-1`, which held only while selection was **all-or-nothing**. Dropping individual chunks leaves gaps, so Phase A failed on exactly the 8 sparse documents and refused to write
    - [x] **renumbering the survivors would have been silent corruption, and was rejected.** `(source_url, chunk_index)` is chunk **identity**, not position: `rag/search.py` and `rag/fuse.py` key on it, the stored human verdicts under `eval/verdicts/` are keyed on it, and this file records top-5 comparisons as `(source_url, chunk_index, round(score, 6))`. Renumbering would have repointed every verdict at a different chunk — and the purpose of this reload was to re-measure the eval baseline, so the damage would have landed where it was least visible. A gap is also just true: chunk 4 is gone because chunk 4 was Preeti
    - [x] **the check was made rule-aware rather than laxer**, so it keeps its real purpose (catching a chunker that lost a chunk). New `dropped_indices(decisions)` feeds Phase A the deliberately-dropped `(source_url, chunk_index)` pairs from the same `select()` that produced `kept`; it now asserts **kept ∪ deliberately-dropped == 0..n-1** per document. An explained gap is silent; an unexplained gap or a repeated index still fails. Relaxing it to "unique and increasing" would have thrown the protection away
    - [x] **verified by the planner:** `Phase A PASS: 30894 chunks, 8495 documents, all vectors cached`; all 8 sparse documents reconstruct `0..n-1` exactly with **zero** kept/dropped overlap; and the guard was mutation-tested — deleting a **middle** chunk of a contiguous document raises `UNEXPLAINED`, while the same gap explained by a drop stays silent. 5 new tests, suite **1685 passed / 1 skipped / 0 failed**. Nothing else in the loader assumed contiguity (`document_rows` uses `min(chunk_index)`, the probe selects by the pair, `spread()` works on list positions; the schema has only `UNIQUE (document_id, chunk_index)`)
    - [x] **a planner false alarm worth recording:** the first mutation test deleted an *arbitrary* chunk, which either removed a single-chunk document outright or removed the last index — and `0..n-2` is still contiguous, so nothing fired and the guard briefly looked vacuous. **A negative result from a test whose shape you have not checked is not evidence.** Fixed by deleting a middle chunk of a document with at least three
    - [ ] **carried: three of this step's four defects were in BOOKKEEPING, not logic** — 499 wrongly-dropped clean chunks (017c-2), a missing report subtotal, and this contiguity invariant. All three passed a green suite. 017d and 017e also change what is in the index rather than how it is searched, so expect the same shape and check that the numbers add up
  - [x] **the reload and the eval. Done 2026-10-21 (developer's call).** Embedding cost **nothing** — 30,511 targeted, 30,511 already cached, 0 embedded — because 017c-2 only removed chunks, so every surviving vector was already in the content-addressed cache. Local Postgres reloaded: **30,894 chunks / 8,495 documents, 363.5 MB** (was 31,307 / 8,502 / 368.2 MB), all integrity checks green (0 NULL embeddings, 0 wrong-dim, halfvec round trip 1.000000, HNSW present). Reports: `eval/reports/017c-vector.md`, `eval/reports/017c-scores.md`
    - [x] **017c-2 bought NO measured retrieval gain — exactly as 017a did.** `vector` reads **hit@5 9/20, p@1 5/20, MRR 0.327**, identical to baseline on all three. Per language: `ne` 5/9, `rn` 2/5, `en` 2/6
    - [x] **and a zero change is not evidence of no effect.** This set carries +/-1 question of rebuild noise (017a-2: the same corpus read 9/20, 8/20, 9/20), and we just rebuilt the index. **8 of 100 top-5 slots are unjudged** (q01 ranks 4-5, q08 ranks 3-5, q12 rank 5, q19 ranks 4-5), so every number is a **floor** and `score.py` marks them INCOMPLETE. **q01, q08 and q12 are undetermined**: no judged hit but unjudged slots remaining. Upper bound if all three resolved as hits: **12/20** — a bound, not an estimate
    - [x] **the informative result: 6 questions' top-5 changed (q01, q08, q12, q17, q18, q19) with ZERO hit/miss flips.** The same 9 questions hit as before (q02-q05, q07, q10, q14, q15, q19). The corpus moved under retrieval without changing what it found
    - [ ] **carried: the "before" list was pre-017a**, so those top-5 changes span 017a **and** 017c and cannot be attributed to 017c alone. **No results JSON of the exact pre-reload 31,307-chunk state exists** — a per-step JSON snapshot should be kept from now on, or no step can ever be attributed cleanly
    - [ ] **carried to 017b, now WIDER than recorded: the keyword plan guard blocks `--mode alias` as well as `--mode hybrid`.** `run_alias` aborts before any query with "keyword path did not use idx_chunks_text_search_tsv" — a Seq Scan on `chunks`, est. 7,287 rows for a broad Devanagari OR query. Verified **not** stale statistics: `chunks` was ANALYZEd 11:03 the same day with 0 modifications since, so it is the planner's cost choice on a broad query. The guard is by design and **nothing was weakened to make it pass**; `alias` numbers are simply unavailable until 017b decides on the guard or the query
    - [ ] **carried, tooling gap that will bite step 017: `--mode vector` writes only the `.md` and no results JSON**, but `eval.score` consumes JSON. Scoring this run needed a hand-written dump calling the project's own `run()` / `_hit_record()`. With 50+ questions coming, `run_retrieval` should emit JSON for every mode
    - [ ] **carried: the verdict sets are model-judged, NOT human-verified** (`score.py` says so on every report). Every number above is an estimate until a person checks the marks
    - [ ] **carried, unrelated but now recorded: `tests/test_crawler_resume.py::test_a_killed_crawl_leaves_a_job_that_a_resume_refuses` is flaky under CPU load.** It runs a real crawl in a subprocess with a 120s timeout. It failed **twice during 017c-2, both times while something else was using the CPU** — the second time the suite took **107s against its usual 48s**, with an `embed_run` dry-run running alongside — and passed in isolation both times (46/46). Nothing in this file had recorded it, so each failure read as a regression. **Worth a real fix before 023**, not just a note: a timing-dependent test that cries wolf during a repair pass is how a genuine failure gets waved through
- [x] **(COMPLETE 2026-10-30 with 017e: 017e-1 triage, 017d-1 OCR, 017d-2 indexed) 017d Repair pass: re-OCR the documents worth recovering. BEFORE 023 (developer's call 2026-10-21).** Dropping a document kept a wrong answer out of a citizen's hands; it did not give them the right one. Step 009 repairs a text layer by rendering the PDF to an image and OCR'ing it, so this is where dropped content comes back:
  - [ ] the **6 documents / 45 chunks** 017a-2 marked `reocr` (`निर्देशिका / कार्यविधि`, `NDRRMA` excepted as a `drop`, `सापटी माग फारम`, `अवकाश भुक्तानी फारम`, 2x `अनुदान सहयोग`, `मोबाइल एप ... तरिका`)
  - [ ] the **~11 genuine raw-Preeti documents** 017c-2 quarantines. 017c-1 killed the premise this bullet used to carry ("the 10 with no OCR variant"): **none** of them has an OCR sidecar for its own body hash, so re-OCR is the only route back for all of them, not a fallback for some. The mowcsc `ऐन र नियमावली` act has a 29-page sibling already routed `preeti_convert` whose sidecar is `safe_to_chunk: False`, so it is excluded today — re-OCR is the realistic path to getting these laws back
  - [ ] re-chunk, re-embed (the content-addressed cache makes only the changed documents cost anything), reload, and **verify the repaired text is readable before it is indexed** — an OCR pass that returns number soup must fail the step, not ship
  - [ ] the chunker must prefer the repaired record over the original, or a fixed document stays quarantined forever
- [x] **(COMPLETE 2026-10-30, see 017d) 017e Triage the 102 damaged documents 017a dropped, then OCR the high-value subset. BEFORE 023.** 2,900 chunks left the index at the 10% damage cut, and 4,116 of 014b's 4,426 damaged chunks came from PDF **text layers**, so OCR can recover them in principle. **Not all 102**: CLAUDE.md says to OCR only high-value documents (forms, fee schedules, citizen charters), and 011g already built triage-before-OCR. So triage first against the keep-list, OCR that subset, and record what was deliberately left behind rather than letting it look like an oversight
  - **017d and 017e are run as ONE pipeline (planner, 2026-10-30):** 017e-1 triage -> 017d-1 OCR -> 017d-2 back into the index
  - [x] **017e-1 triage. DONE 2026-10-30** ([note](learning/017e1-ocr-triage.md)) — `scripts/ocr_triage_017e.py` (read-only): every document rules 3 and 4 drop, **132 docs** (115 damage + 17 raw Preeti, 0 overlap; reconciled to the selection's 2,990 + 413 dropped chunks), **2,351 pages / ~129 OCR min**, no OCR sidecar for any. Planner read all 132; **developer approved: 20 OCR (526 pages, ~29 min)** — SSF registration procedure 2075 (q05/q13), SSF loan directive, Labour Rules, National ID Rules 2077, social security rules 2076, children's rules 2078 (raw Preeti), two customs procedures, and small forms/how-tos — **112 skipped with reasons** (cabinet decisions 56, policies 16, internal 9, reports 8, earlier drops 7, personal data 4, recruitment 4, events 4, posters 2, HTML 2). Recorded in `processing/ocr_triage_reviewed.toml`. Suite 2165 passed / 3 skipped
  - [x] **017d-1 OCR the 20 approved documents. DONE 2026-10-30** ([note](learning/017d1-ocr-with-a-readability-gate.md)) — `processing/ocr_run.py --reviewed` builds the work list from `processing/ocr_triage_reviewed.toml` (strict; same Tesseract settings as 009; resumable; verdict sha256 in provenance; `text_source: ocr`). Per-page gate `processing/ocr_gate.py` (008b damage share, the shared raw-Preeti line detector, letter share >= 0.50 from 009's 157 good pages, p1 = 0.5575). **526 pages in ~15 min: 512 pass / 0 fail / 14 empty.** Planner read samples of the SSF registration procedure, National ID Rules and children's rules: readable. 009's 12 records untouched. Nothing indexed yet. Suite 2194 passed (+ known flake). Review APPROVE
    - [ ] **the gate has no teeth for Latin-letter garbage** ("FI We adel BT" passes; documented by a test) — calibrate Tesseract's per-page confidence in 017d-2
    - [ ] recurring Tesseract glitches: sentence-ending "छ।" read as "FI"/"We"/"F"; occasional digit misreads ("oy") — decide in 017d-2
  - [x] **017d-2 bring them back. DONE 2026-10-30** ([note](learning/017d2-ocr-back-into-the-index.md)) — gate gains `mean_confidence` >= 70 (009's 157 pages: p1 71.26) and `--regate` re-judges stored records without OCR (512/0/14 -> **504/8/14**; the 8 are garbled form schedules). Chunking uses the reviewed OCR text (pass pages only) via 009's supersede path; chunks carry `is_ocr` + `ocr_gate`. A `reocr` verdict lifts only on that evidence (all 6 recovered, worklist empty; `drop` untouched; completeness warning). Review fix: skipped pages leave a visible marker that is a hard chunk boundary (no fee row spliced across a gap). **Local kept chunks 29,785 -> 30,174**, all others byte-identical, 353.9 MB. URL eval 31/47 unchanged, MRR 0.509 -> 0.504. Suite 2212 passed. Reviews APPROVE
    - [ ] **the recovered documents are indexed but rank just outside the top 5**: SSF registration procedure rank 7 for q05 (0.707 vs 0.712), 11 for q13; National ID Rules rank 9 for q01, not in top 50 for Romanized q09 — so q01/q05/q09/q13 answer as before. Changing k (5) is a separate, measured decision
    - [ ] 17 Tesseract misread tokens ("We" 9, "F" 5, "FI" 3) in 14 OCR chunks, counted not changed
    - [ ] the hosted reload must now include 017d-2 too
- [x] **017n retrieval depth, k=5 vs k=8: MEASURED, k stays 5. DONE 2026-10-30** — decision rule fixed before the runs (as 017k-2). Runs on today's index, answer_v2, temperature 0, repair retry on, no cache: k=5 once (`eval/reports/017n-k5.jsonl`), k=8 twice (`017n-k8-run1/2.jsonl`). Offline URL eval: hit@5 31/47 -> hit@8 32/47, but questions crowded by one document 19 -> 37 of 66. **Answers: k=5 answered 4 (18 claims); k=8 answered 4 and 5 (18 and 27 claims); latency 2.6 s -> 3.2–3.8 s. Rule 4 FAILS: k=8 statuses identical in only 18/21 runs** (q06, q13, q20 flip answered/abstained between identical runs). And the target is not fixed: **q05 gets the SSF registration procedure (chunk 8, rank 7) in its k=8 context and still abstains.** Verdicts not drafted — the rule failed on stability before judging was needed. No code change
  - [ ] q05's recovered procedure chunk 8 is not the registration steps; which chunk of the procedure holds them, and why does it not rank? A retrieval / chunk-content question for later, not more depth
  - [ ] more context makes the model's answer/abstain decision less stable even at temperature 0 — worth remembering before any future k change
- [x] **017o list ordinals in rule 7a, and two honest abstention messages. DONE 2026-10-30** ([note](learning/017o-list-ordinals-and-honest-abstentions.md)) — triggered by the developer's "how do i get passport?" on the local site: the Passport Dept process page WAS retrieved, but its inline numbered steps ("गर्न १. फाराम रुजू गर्ने २. राजस्व…") put list ordinals into spans and rule 7a rejected the answer; the site then claimed the sources do not answer. (A) 7a ignores a list ordinal only if it has the ordinal shape AND its next word is not a unit (stem match: दिन…, हप्ता…, रु…, Rs, NPR, din…) AND it opens the span or sits in an ascending run — two review rounds broke the shape-only and whole-word versions ("सात (७) दिनभित्र", "७. दिनसम्म" lost their numbers); rules 4/5/7b–7d unchanged; 0 of 369 committed claims change. (B) /ask serves a fixed "found pages but could not verify an answer" text (ne/en; rn -> ne) when an answer failed grounding, and the existing "not covered" text for a clean abstention; retrieved pages were already listed. Suite 2249 passed (+ known flake). Reviews CHANGES NEEDED ×2, then APPROVE
  - [x] **017p answer_v3: MEASURED, NOT PROMOTED. DONE 2026-10-30** ([note](learning/017p-answer-v3-not-promoted.md)) — `rag/prompts/answer_v3.md` (rule 3: answer the ordinary route of a multi-route "how do I" question and only name the others; rule 5: digits in either script, words translated, keep word-numbers) registered, default stays v2. Runs (21 smoke + 3 passport phrasings, temp 0, retry, k 5): v2 5 answered / 27 claims; v3 5 and 5 / 30 and 16. **Rule 4 fails: v3 status agreement 22/24** (q13, p02 flip); **q01 lost in both v3 runs** (span_not_in_cited). Passport phrasings answered 3/3 and 2/3, but "how do i get passport?" gets only 2 claims (apply at the DAO/"इलाका" office; fast-track exists) — no documents, no steps. Reports `eval/reports/017p-*.jsonl`. Suite 2255 passed
    - [ ] the passport how-to likely needs RETRIEVAL to surface the ordinary e-passport procedure (process/-12 chunk 2), not more prompt rules
  - [x] **017q an "ordinary passport" citizen-default alias variant: MEASURED, REVERTED. DONE 2026-10-31** ([note](learning/017q-ordinary-passport-variant-reverted.md)) — one extra alias-mode variant ("साधारण राहदानी" / "ordinary passport") when the question names no qualifier (diplomatic/official/कूटनीतिक…). Retrieval did NOT move: process/-12 chunk 2 stayed rank 6/6/5 for p01–p03, top-10 identical on/off; p04 (diplomatic) unaffected; URL eval unchanged 31/47, MRR 0.504; no answer changed. Why: best-cosine fusion (017b-3) — the original wording already gives competitors higher best scores than the variant gives chunk 2. Code reverted; reports `eval/reports/017q-*.jsonl` and p04 kept
    - [ ] **planner's recommendation: a plain "how do I get a passport?" is what the hand-curated, human-verified passport SERVICE PAGE is for** (CLAUDE.md website rules; the 020 template, which has one placeholder service) — the ask box can link to it
    - [ ] the stored `eval/reports/017-alias.json` (MRR 0.509) predates today's index changes; 15 questions' top-5 now differ from it (drift) — refresh it on the next retrieval change
- [x] **017r texting-style Romanized Nepali. DONE 2026-10-31** ([note](learning/017r-texting-romanized-nepali.md)) — the developer's "passport banauna kk chainxa?" was classified EN (English refusal to a Nepali speaker). `_RN_FUNCTION_WORDS` grows only on evidence (the developer's questions, eval rn questions, or direct spelling variants) AND a measured collision guard (≤0.3 per 100k Latin tokens in 8,074 English chunks, 0 in English eval questions); rejected k, line, ko, ma, ho, cha, names; first-pass words without evidence (ke, kina, kaile, kahile, linu, lai, lagne) removed. All 91 labelled questions keep their labels. Both developer questions now RN — still abstain, now in Nepali (retrieval / coverage gaps). Suite 2263 passed. Review APPROVE
  - [ ] q47 ("NID card को लागि online appointment कसरी लिने?") labelled ne, classified EN: Devanagari share under 0.5, no marker — a threshold issue
  - [ ] nice to have (review): "xa" is the riskiest kept word (short; could be a label); one function word flips a query to RN by design
  - [ ] a claim dropped a number written as a WORD in the source ("दुई कार्य दिनभित्र" -> "within कार्य दिनभित्र"); rule 7d only catches words the model ADDS
  - [ ] retrieval: without "a", the Official/Service/Diplomatic passport page ranks first and the ordinary e-passport procedure (process/-12 chunk 2) drops to rank 6 — measure later
  - [ ] nice to have: the frontend heading still says "We don't have an answer to this" for both abstention kinds (needs an additive wire flag)

- [x] **017f Get third-party PERSONAL DATA out of the index. DONE 2026-10-22 (found by 016c, scheduled and decided by the developer 2026-10-22).** Rule 5 shipped, 69 documents / 443 chunks quarantined, index 30,894 -> 30,451, 0 rosters left, zero retrieval cost ([note](learning/017f-personal-data.md)). **The git history was rewritten and force-pushed the same day (`0aec66f` -> `a133da5`), verified clean against a fresh clone of the remote.** 016c's judging of q10 turned up that its **rank-1** retrieved chunk is a roster of individuals — name, gender, passport number, father's name. Measured across the index: **277 chunks in 72 documents** carry a `PA#######` token and **240 of those carry three or more**, i.e. they are rosters, not prose that happens to mention a passport number. Why this is urgent rather than tidy-up: CLAUDE.md says **"never send personal data to the LLM, only the question and retrieved public chunks"** and cites Nepal's Individual Privacy Act, 2075 — and **the 016b live run already sent one of these chunks to Gemini's free tier**, a provider CLAUDE.md itself notes may use inputs to improve its models. Every `ask` can retrieve another
  - [x] **DONE 2026-10-22. The same data WAS in committed git history, and `main` had been pushed.** Found 2026-10-22 while checking what 016c could safely commit: `eval/reports/015b-hybrid.json` (35 distinct passport numbers), `eval/reports/015c-alias.json` (35), `eval/reports/015c-alias.md` (9), `eval/reports/015b-hybrid.md` (7) — all present in `HEAD`. These are retrieval reports that store chunk excerpts, so they captured roster chunks as search results. Scrubbing them means **rewriting pushed history** (`git filter-repo` or BFG) and a **force-push**, which CLAUDE.md forbids without asking first — so this is the developer's decision, not the planner's. Until it is taken, treat the exposure as live
  - [x] **the working-tree reports are redacted (2026-10-22), history is NOT.** `scripts/redact_reports.py` finds roster documents from the database (≥3 `PA#######` tokens in one chunk → 64 documents) and redacts report excerpts **by source_url membership**, not by pattern match, because a different slice of the same roster document is the same hazard with names but no visible passport number. 39 + 36 excerpts in the two JSON reports, 3 + 4 lines in the two Markdown ones, **0 `PA#######` tokens left in any tracked file**, and `eval.score` output byte-identical before and after — which is the proof it touched only fields nothing reads. **CORRECTED 2026-10-22: that redaction was NOT sufficient.** It matched roster documents only, so the 5 UN sanctions documents were never in its set and their excerpts survived with names, aliases and nine-digit `Passport no:` values the `PA#######` pattern cannot see. The four reports were deleted outright rather than restored after the history rewrite — see the 017f section above
  - [x] **the detector was too narrow, proven twice while building it — the two sized cases are now settled, the unsized ones are carried:**
    - [x] **DONE 2026-10-22. UN sanctions lists: 36 chunks across 5 MoHA documents** carry `DOB:` + `POB:` + `a.k.a.` — named individuals with dates and places of birth and aliases, and **no `PA#######` token at all**, so the roster detector cannot see them. Found only because a wider grep caught one in `015b-hybrid.json`. These are deliberately-published lists, so the privacy calculus differs from a citizen roster — but they are still named individuals, and they cannot answer a service question, so the "cannot answer anything" rule retires them regardless
    - [x] **DECIDED 2026-10-22: KEPT, developer's call against the planner's recommendation. 8 documents carry 1–2 `PA#######` tokens** and so have no "roster" chunk; they were left out of the by-URL redaction. One or two passport numbers can still be one real person's record. Decide them individually
    - [ ] still unsized: citizenship numbers, phone numbers, and name+date-of-birth tables without the `DOB:` marker. Size each pattern before deciding, the way 017c-1 sized raw Preeti
  - [x] **CONFIRMED 2026-10-22: the smoke set's top-5 is byte-identical before and after.** A roster cannot answer a service question, so quarantining these costs **nothing** in retrieval quality — unlike 017a, there is no accuracy/coverage trade to weigh. 017a's 14% cut did not catch them, which is worth understanding: its test was damage, not content type
  - [x] **IT DID — rule 5 was missing from `_print_selection` and the subtotals stopped reconciling, exactly as in 017c-2.** Expect the 017c lesson to apply — this step changes **what is in the index** rather than how it is searched, and three of 017c's four defects were in BOOKKEEPING, not logic, all passing a green suite. Check that the numbers add up
- [ ] 017 Eval set (50+ real questions, including Romanized Nepali) + eval script, scoring retrieval separately from answer quality. **IN PROGRESS, SPLIT 2026-10-27** after the developer found answer quality poor: their test "Passport Kasari Banaune?" was answered from an OCR'd, apparently older MRP-era FAQ PDF that took 3 of 5 slots (all 5 in alias mode), while the current e-passport page `nepalpassport.gov.np/process/-12` was missing from the top 5 (rank 2 for the Nepali phrasing). Grounded, but in the wrong source
  - [x] **017-1 the 66-question set and a URL-scored retrieval scorer. DONE 2026-10-27** ([note](learning/017-1-url-scored-eval.md)) — `eval/questions/eval.jsonl` (22 ne / 22 rn / 22 en; 34 tune / 32 holdout; 44 answerable / 12 thin / 10 not-in-corpus) and `python -m eval.score_urls --mode vector|alias`: a hit is relevant iff an `expected_url_substrings` entry is in its URL, so labels survive retrieval changes, unlike the per-chunk marks. Unlabelled and not-in-corpus questions are listed, never counted as misses; reports hold no chunk text (017f). 8 offline tests, suite **1995 passed / 1 skipped**, review APPROVE. Real run: **0 scored / 56 unlabelled / 10 not-in-corpus** (correct: no labels yet); **one document takes >= 3 of 5 slots in 21/66 questions (vector), 23/66 (alias)**
    - [ ] **finding: not-in-corpus top-1 scores run 0.44–0.63**, overlapping the answerable passport question's 0.62, so no cosine threshold alone can separate "found it" from "nothing here"
    - [ ] carried: `rag.ask.retrieve` gets a new `CpuBackend` per uncached question, reloading bge-m3 each time; slow cold runs, and the "huggingface_hub was imported before HF_HOME" warning (rag/embeddings.py:86) is a false positive from it. Separate step
    - [ ] carried: `--target hosted` not run
  - [x] **017-2 label the expected sources. DONE 2026-10-27** ([note](learning/017-2-labelling-expected-sources.md)) — labels proposed by the planner from pooled top-10 retrieval plus title/text search, **approved by the developer 2026-10-27**: 47 questions carry full stored URLs (each resolving to exactly one document), and 9 were reclassified `not-in-corpus` after the search found no answering source (q02 lost citizenship, q15/q43/q57 driving licence, q47/q59 NID online appointment and form, q50 degree equivalence, q52 bluebook, q61 company fees). The set is now 40 answerable / 7 thin / 19 not-in-corpus. The OCR'd MRP-era passport FAQ `…bf018aaf5a.pdf` is deliberately unlabelled. **Baseline, committed in `eval/reports/017-*`: vector hit@5 22/47, p@1 11/47, MRR 0.334; alias 27/47, 16/47, 0.436. Romanized Nepali: vector 2/16 hit@5, 0/16 p@1; alias 5/16** — the developer's experience, measured. Nepali 12/15, English 8/16 (vector). Review APPROVE
    - [ ] **freeze these labels before 017b**: they came partly from retrieval's own output, so an unlabelled document is unknown, not irrelevant; editing labels during tuning would make the numbers meaningless
    - [ ] nice to have: pin the 9 reclassified ids in the smoke-snapshot test
- [x] **(COMPLETE 2026-10-29: 017g-1 and 017g-2 both done; ticked 2026-10-30) 017g PRIVACY, BEFORE 017b: quarantine the roster documents 017f's detector missed.** "nagarikta" (q65) retrieves `moha.gov.np`'s UN sanctions "Designated Persons" list (ID numbers, dates of birth, addresses; the format 017f did not catch), and q09 retrieves a donidcr candidate shortlist PDF (`shortlistfinal_compressed_vzyckkw.pdf`, 61 chunks, likely applicants' names). Committed reports hold only these URLs, not text. **SPLIT 2026-10-29:**
  - [x] **017g-1 candidate audit (read-only). DONE 2026-10-29** ([note](learning/017g1-personal-data-audit.md)) — why rule 5 missed both: the moha list is Nepal's domestic layout (354 `DOB:`, **zero `POB:`**), and the shortlist is an OCR'd scan of serial | roll | name | parent | address rows with no passport number. New detectors in `rag/selection.py` (`document_sanctions_labelled`, `personal_data_signals`, `title_keyword_hit`), **not wired into `select()`** (30,451 kept / 443 personal_data, unchanged); `scripts/personal_data_candidates.py` prints counts and metadata, never chunk text. **145 candidates / 1,801 chunks**; planner's proposal: **drop 50 documents / 624 chunks** (sanctions 7, candidate lists 22, SSF recommendation notices 9, staff transfer lists 9, other 4 incl. a scholarship list with phone numbers), keep 95 false positives (regulations whose `जन्म मिति`/`बाबुको नाम` are form fields, firm shortlists, staff directory, moha nav pages). Suite 2004 passed / 1 skipped; review APPROVE
    - [x] ~~the verdict list awaits the developer's approval~~ — approved 2026-10-29, shipped in 017g-2
    - [ ] the audit sees only what its detectors flag: a list of people with no table shape, labels or telling title would not appear
    - [ ] carried, not privacy: the DoNIDCR annual report `all paged_mrruuhg.pdf` (329 chunks) slipped past the annual-report rule, and ~43 moha "Sanction List" post pages are nav boilerplate only
    - [ ] carried: `tests/test_api.py::test_ask_cache_works_from_two_threads` is flaky (1 fail in 3 runs, no code change)
  - [x] **017g-2 apply the verdicts. DONE 2026-10-29** ([note](learning/017g2-personal-data-verdicts.md)) — `rag/personal_data_reviewed.toml`: **50 `drop` (624 chunks) approved by the developer**, 8 `keep` recording reviewed structural false positives. Rule 5 = roster ∪ sanctions ∪ `document_sanctions_labelled` ∪ reviewed drops; **a `keep` overrides nothing** (tested). Kept **30,451 -> 29,827**, personal_data 443 -> 1,067 chunks / 119 documents. Local DB reloaded from the vector cache: 29,827 chunks / 8,376 documents / 350.0 MB, `check_db` PASS; 0 chunks on drop URLs; no eval expected source was dropped; q65/q09's two documents appear 0 times in the new reports. Eval on the frozen labels: vector hit@5 **22 -> 23/47**, p@1 11 -> 12, MRR 0.334 -> 0.355; alias 27/47 unchanged, p@1 16 -> 15, MRR 0.436 -> 0.425. **Every per-question change (alias q49; vector q10, q49, q56) is HNSW rebuild noise, not this step**: none involves a dropped document, and exact search finds q10/q56 in all 5 slots and q49 at rank 1. Review APPROVE
    - [ ] **carried to 017b: approximate-search noise is now up to ±2 questions per rebuild** (017a-2 measured ±1). Decide `hnsw.ef_search` or an exact re-rank of the top candidates BEFORE any constant sweep, or the sweep fits the graph, not the ranking
    - [ ] **hosted Neon DB still holds all 50 documents (and 017f's state)** — reload `--target hosted` before 023, and say "removed locally" until then
    - [ ] carried: `scripts/redact_reports.py` still needs widening to the full rule-5 set before it is trusted again
    - [ ] carried: the flaky `test_ask_cache_works_from_two_threads` logs `answer cache unavailable: OperationalError` (SQLite contention)
- [x] **(COMPLETE 2026-10-30: 017b-1 … 017b-7b all done; ticked 2026-10-30) 017b Retrieval tuning pass — SCHEDULED AFTER the site is visible (019–022) and BEFORE 023 deploy.** Deliberately not now: at 20 questions judged by one model, a 2-point change cannot be resolved, so tuning today would fit noise. Needs 017's 50+ questions first, and the corpus cleanup before that. Then, in one pass and on evidence: the `RRF_K` / `FUSE_FETCH` sweep (**chosen on one question split and confirmed on a held-out split**), the per-document cap 014b argued for, Devanagari→English alias expansion, dropping `keyword:0` for non-Devanagari queries, and whether alias expansion becomes the default (measure the hosted embedding cost first — **batching the variant embeddings into one call is the first thing to try**, since three serial calls on a free tier is the real objection)
  - [x] **017b-1 stop the HNSW index losing results. DONE 2026-10-29** ([note](learning/017b1-hnsw-ef-search.md)) — at `ef_search = 40` the index returned only **88.8%** of the true top-5 (49/66 questions exact). `HNSW_EF_SEARCH = 400` (clamped to pgvector's 1000 cap) recovers **98.5%** (62/66) at ~3.5 ms/query, exact ~158 ms. Eval on the frozen labels: vector **23 -> 24/47**, p@1 12 -> 13, MRR 0.355 -> 0.377, **identical to exact search**; alias 27/47, p@1 16/47, MRR 0.436 (017g-2's 15/47 was index noise). New `eval.score_urls --exact` writes `017-<mode>-exact.*`; reports reproduce byte-for-byte. Review APPROVE. **New baseline for every later 017b sub-step: vector 24/47, alias 27/47; Romanized 3/16 and 5/16**
    - [ ] hosted (Neon, pgvector 0.8.0) not measured at ef 400 — spot-check one query at the hosted reload
  - [x] **017b-2 diagnose the Romanized misses (read-only). DONE 2026-10-29** ([note](learning/017b2-romanized-misses.md)) — no code change. Of the 11 Romanized questions alias mode misses, three unrelated causes: **A. half-translated query** (only the service term is aliased; "kasari banaune" stays Romanized): a full hand translation, used for diagnosis only and never added to the eval, ranks the source 1–4 for q07, q24, q27, q30, q39 (+q33 in English). **B. RRF buries a good leg**: q11, q36, q58 each have a variant ranking the source FIRST, lost in fusion. **C. hard**: q09 (rank 50+ in every form), q63 (not found). Exploratory fix for B: fusing variants by best cosine instead of RRF gives hit@5 **27 -> 30/47**, p@1 16 -> 18, MRR 0.436 -> 0.494, **rn 5 -> 8/16**; holdout 10 -> 11/22, tune 17 -> 19/25; same embeddings, no extra cost. Chosen after seeing the data, so not yet a claim
  - [x] **017b-3 best-cosine fusion for alias mode. DONE 2026-10-29** ([note](learning/017b3-max-score-fusion.md)) — alias variants (same model, same chunks, so cosines share a scale) are fused by each chunk's best cosine (`fuse_max_score`); any path with a keyword leg keeps RRF. Alias hit@5 **27 -> 30/47**, p@1 16 -> 18, MRR 0.436 -> 0.494, **Romanized 5 -> 8/16**, en/ne unchanged, holdout 10 -> 11/22, tune 17 -> 19/25; `--exact` identical; vector report byte-identical. One regression: q64 rank 1 -> 3 (still top 5). Adopted for the principled reason, with small post-hoc support: the method was picked after reading q11/q36/q58. The planned not-in-corpus gate was moot (`rag/answer.py` never abstains on a score, 014b); 7 of 19 top-1 scores rose, max unchanged at 0.7245. **API default is still `vector`**; alias as the default waits on the hosted embedding cost. Review APPROVE
    - [ ] **unidentified intermittent test failure, 2026-10-29**: one test failed in two back-to-back pytest runs (full suite and `-k fuse`) started straight after an `eval.score_urls` run in the same shell; 2 full-suite and 4 `-k fuse` reruns since were clean, and the name was not captured. Not the known `two_threads` test (`-k fuse` does not select it). Suspect SQLite contention on the shared query-vector cache; rerun with `-rf` to catch the name next time
  - [x] **017b-4 whole-question transliteration: BUILT, MEASURED ONCE, NOT SHIPPED (developer, 2026-10-29)** ([note](learning/017b4-romanized-transliteration-not-shipped.md)) — a word map generated from the corpus (8,000 most frequent words → 6,621 phonetic keys; never from eval questions) added one fully transliterated variant per Romanized question, under rules fixed before measuring. Alias hit@5 30 → 31/47, rn 8 → 9/16, holdout 11 → 12/22, but **5 questions up and 4 down** (q11 1→miss, q62 2→miss, q64 3→miss, q36 1→5): noise, at one extra embedding per question. **Finding: max fusion does not make extra variants free** — each variant is another chance for an irrelevant chunk to score highest. Reverted; the code is archived outside the repo at `E:\Projects\_saral_017b4_attempt`
    - [ ] next attempt: use the transliteration for the KEYWORD leg (015b-3: `nagarikta` matches 0 chunks, `नागरिकता` 712), not as another vector variant
    - [ ] **the 47-question set has now informed 017b-2/3/4**: the holdout is no longer clean. Any further retrieval change needs fresh held-out questions, labelled before the change is built
    - [ ] q09 / q63 (rank 50+ / not found in every form) looked at separately
  - [x] **017b-5 alias is the API default, with batched variant embeddings. DONE 2026-10-29** ([note](learning/017b5-alias-default-batched.md)) — `/search` and `/ask` default to `alias` (explicit `mode=vector` still works); the frontend sends only `{question}`, so the ask page now gets alias retrieval (hit@5 30/47 vs 24/47, Romanized 8/16 vs 3/16). `retrieve()` embeds every uncached variant in ONE call (`embed_queries`): 66 eval questions on an empty cache → exactly 1 call each, 123 texts. Local CPU proxy: 1 query 87 ms, 3 variants batched 94 ms, one at a time 172 ms. Eval reports byte-identical in both modes; batched == single (cosine ≥ 0.9999, model-gated test). The answer cache keys on the retrieved chunks, not the mode, so it cannot serve a mismatched answer. Library/CLI defaults stay `vector` so eval baselines keep their meaning (commented). Review APPROVE
    - [ ] answer-quality spot check under alias retrieval (016c judged answers built on vector retrieval)
    - [ ] newly seen timing flake: `tests/test_crawler_resume.py::test_a_killed_crawl_leaves_a_job_that_a_resume_refuses` ("no snapshot appeared in time"), passes in isolation
  - [x] **017b-6a one round trip per retrieval. DONE 2026-10-29** ([note](learning/017b6a-one-round-trip.md)) — `vector_search_many` sends `set_config('hnsw.ef_search', …, true)` and every query in one `transaction()` + `pipeline()`; alias legs run together; `register_vector` once per connection (it had cost extra round trips on every search). `HNSW_EF_SEARCH` 400 -> **1000** on hosted evidence: Neon recall 0.961 -> 1.000, vector 23 -> 24/47 (= exact). Hosted, one reused connection: alias 3 searches **1,299 -> 543 ms**, single 436 -> 346 ms. Local metrics unchanged (reports regenerated: only lower-ranked chunks moved); hosted reports byte-identical to local. Connection IDLE and setting back to default after 50 searches and after a forced error. Review APPROVE
    - [ ] hosted runs intermittently drop with "server closed the connection unexpectedly" (seen during measurement, incl. on a fresh connection; 0 retries needed in the tester's runs) — 017b-6b's pool must check and retry
  - [x] **017b-6b reuse database connections in the API. DONE 2026-10-29** ([note](learning/017b6b-connection-pool.md)) — `psycopg-pool==3.3.3`; `rag/db_pool.py` pool on the DIRECT Neon string, read-only via `configure`, min 1 / max 4, opened in the API lifespan (falls back to per-request `_connect`, host guard intact). Read-only retry-once on `OperationalError` (`retrieve` and `/health`; never `/report`, never `PoolTimeout`). Emptiness check only on zero hits. Hosted alias `retrieve()` median **2,340 -> 447 ms**; HTTP `/search` against Neon 434–494 ms, all 200; first request after idle 21.7 s (Neon wake). Simulated dead socket recovered via retry; eval byte-identical; no secrets in logs. Review APPROVE. **With 6a, hosted alias retrieval ~2.4 s -> ~0.45 s**
    - [ ] psycopg_pool's `max_idle` never retires the `min_size` connection, so it is dead after every Neon suspend and the first request after idle relies on the retry. Not yet observed across a real 5-minute suspend
    - [ ] clean pool shutdown not yet confirmed in a server log (the test servers could not be stopped by the agent)
  - [x] **017b-7a answers under alias retrieval: tooling + the run. DONE 2026-10-30** ([note](learning/017b7a-answer-run-under-alias.md)) — `eval/run_answers.py` records `mode`/`k` per row; `eval/judge_answers.py` re-retrieves with the row's mode (no `mode` -> vector, REFUSAL_K, the old behaviour) and takes `--run-counts`; `.gitignore` covers `eval/reports/*-worksheet.md`. 016c `--score` byte-identical. Suite 2062 passed / 2 skipped. Review APPROVE. Run `eval/reports/017b7-answers.jsonl` (21 smoke questions, `answer_v1` unchanged, index 8376 / 29827): **answered 4 -> 6, served claims 11 -> 28**; gains are all Romanized (q07, q09, q10); q14 lost its answer to the validator (`too_many_numbers`); 15 abstained (016b: 16). Reviewer privacy check of the JSONL: clean. **Not a quality result yet: 44 entries unjudged**
  - [x] **017b-7b judge the alias answers. DONE 2026-10-30** ([note](learning/017b7b-judging-alias-answers.md)) — all 44 entries judged from FULL chunks into `eval/verdicts/017b7-claims.json` (planner drafted claims; a read-only subagent drafted refusals, q03 re-checked by the planner; reviewer independently checked q09's pairings and q03's fee table). **Developer approved 2026-10-30**, changing q07 claim 1 x -> p (in-person DAO application is current; valley residents may use any valley DAO). q01/q04 carry 016c's verdicts (cache hits: byte-identical chunks). **Served 28: g17 p5 x6, u0 w0 — gate passes** (016c: 11, g7 p2 x2). Refusals 13: c12, **m1 (q03)**. q14's loss is 016c's rule 7b, not alias. Polish: positive-only `--run-counts`, neutral worksheet title, per-row k in headings, a vacuous `or` assertion fixed. Suite 2064 passed / 3 skipped. Review APPROVE ×2
    - [x] ~~**q07: the MRP-era passport FAQ `...bf018aaf5a.pdf` is what Romanized passport questions now retrieve**~~ — dropped in 017h (developer, 2026-10-30)
    - [ ] **answers show the crawl date, not the document's own date** — q09 served a 2078 valley-station notice as current routing (`p`)
    - [ ] **q03 missed refusal:** a clean 2083 Passport Dept fee table was retrieved; `answer_v1` refuses when fees vary by case. A prompt change needs its own measured step (and re-judging)
    - [x] **(RESOLVED LOCALLY in 017m-2; hosted reload pending) HARD GATE BEFORE 023 (017k-2): legacy-font text still in the index:** `ird.gov.np/faq/` chunk 246 (Preeti-style English rendered as Devanagari junk) — 017c's audit missed HTML fragments like this; size the pattern before fixing. Under answer_v2 a citizen-facing claim now serves a garbled word ("इग्नट") copied from it, and the validator cannot catch that: it checks consistency with the source, not the source
      - [x] **017m-1 audit (read-only). DONE 2026-10-30** ([note](learning/017m1-english-in-a-preeti-font.md)) — `processing/legacy_english.py` inverts 008a's Preeti table (all parses, bounded and sorted) and checks recoveries against a vocabulary built from the corpus's own English; `scripts/legacy_english_audit.py` over the 29,786 kept chunks. **At min length 3: ~2,544 flagged, ~2.5% precision** (बचत -> "art"). **At min length 5: 17 flagged, 17/17 true — 16 on `ird.gov.np/faq/`, 1 mofa.** Recall ~half on the IRD FAQ page (the 3-letter PAN junk एब्ल् is in 31 of its 272 kept chunks). Exposure: chunks 246 (q06) and 209 (q52). Index unchanged. Suite 2126 passed / 3 skipped. Review APPROVE
      - [x] **017m-2 the fix: a reviewed repair table (developer chose A). DONE 2026-10-30** ([note](learning/017m2-a-reviewed-repair-table.md)) — 2a: the detector at length 3 on only the two damaged pages gave 46 candidates; read in context, 36 real + 10 Nepali collisions excluded; extras decoded by the inverse table or inferred from the page's own clean text; **developer approved** `processing/legacy_english_reviewed.toml` (+ a variant यलष्लिभ and the ९/० bracket rule with digit guards). 2b: `processing/legacy_english_repair.py` applied in `processing/chunk_run.py` (raw untouched; URL allow-list; exact whole tokens; drift undone only on matches; bounded fixed-point loop; provenance with the table's sha256). 231 replacements + 13 brackets on IRD, 3 on mofa; only changed chunks re-embedded. **Local DB 29,786 -> 29,785** (FAQ page re-chunked 272 -> 271); **all 29,513 other kept chunks byte-identical**; detector at length 5: **17 -> 0**. URL eval hit@5 31/47 unchanged, MRR 0.509 -> 0.507. Review APPROVE
        - [ ] **q06 now abstains honestly** (re-asked, v2): the repaired procedure chunk fell from rank 4 to 10 — junk Devanagari had looked "Nepali" to the embedder; the repaired passage is half English. A retrieval finding; not tuned here
        - [ ] one leftover outside the table: "९एभचकयलबरि Business०" = "(Personal/ Business)" (Preeti "/" renders as र); one occurrence
        - [ ] the hosted reload must include this repair (with 017g and the two superseded drops)
    - [ ] q13 still serves employer-facing SSF steps to a citizen (`x`×4, as in 016c); q16's IRD Bhairahawa charter page extracted as navigation only
    - [ ] `human_verified` stays false: the developer reviewed the summary, not every chunk
- [x] **017h superseded documents: rule 6 and the MRP-era passport brochure. DONE 2026-10-30** ([note](learning/017h-superseded-documents.md)) — `rag/superseded_reviewed.toml` (dated `drop` / `keep` verdicts with reasons; only `drop` changes the index) and selection rule 6 `superseded` after rule 5 (earlier drop reasons kept, so counts stay additive). One entry, **approved by the developer after the planner listed all 15 chunks** and found every topic but one (renewal: new number / old visa) covered by current documents (Rules 2077/2081, Act 2076, Procedure 2078, charter 2083). Local DB **29,827 -> 29,812 chunks**, 8,375 documents, 349.7 MB, all load checks PASS. Suite 2075 passed / 2 skipped. Review APPROVE. URL eval alias: **hit@5 30 -> 31 /47**, MRR 0.494 -> 0.505, Romanized 8 -> 9; only 5 passport questions moved, each explained (`eval/reports/017-alias.*` updated). **q07 now abstains honestly instead of serving 3 outdated MRP claims.** q03 still abstains — **the hypothesis was false:** the "Proactive Disclosure" document `_64d2d4ca93.pdf` carries a COPY of the same old fee schedule at rank 2
  - [ ] **hosted Neon still holds the brochure** — reload `--target hosted` before 023 (with 017g's state already there)
  - [x] ~~**Proactive Disclosure `_64d2d4ca93.pdf` repeats the old fee schedule**~~ — dropped whole in 017i (developer, 2026-10-30)
  - [ ] nice to have (review): `chunks = 15` in the toml is documentation only; nothing checks it against the real count after a re-crawl
- [x] **017i drop the last copy of the old passport fee table. DONE 2026-10-30** ([note](learning/017i-last-copy-of-a-stale-table.md)) — data only: a second `drop` in `rag/superseded_reviewed.toml` for the Passport Dept "Proactive Disclosure" `_64d2d4ca93.pdf` (26 chunks; an RTI disclosure "Last updated July 29, 2020": staff lists, FY 2076/77 statistics, procurement, achievements, the pre-2077 fee schedule). Searched by CONTENT first: after 017h the old table's wording matched only this document; the current 12,000 / 20,000 table is in 3 current documents. Its only unique item, a 2020 "10–20 days in the Terai" statistic, is stale by nature. **Developer approved the whole-document drop.** Local DB **29,812 -> 29,786 chunks**, 8,374 documents, 349.4 MB, all checks PASS; subtotals reconcile (19,606 + 29,786 = 49,392). Suite 2075 passed / 2 skipped. Review APPROVE. URL eval alias: hit@5 31/47 unchanged, MRR 0.505 -> 0.509 (`eval/reports/017-alias.*` updated). **q03 no longer refuses — the conflicting table WAS the cause:** the model answered with 5 claims from the 2083 charter, every fee pairing correct. **But the grounding validator rejected it** (`span_has_unasserted_numbers` ×9): the claims say चौतिस / छैसट्टी / एक वर्ष (34, 66, 1 year) in WORDS where the span has digits ३४ / ६६ / १, and the validator only recognises digits
  - [x] ~~**the validator's number check does not recognise Nepali number words**~~ — 017j found it was a SAFETY gap, not only a false rejection, and closed it
  - [ ] hosted Neon reload now covers both superseded drops (and 017g's state) — before 023
- [x] **017j rule 7d `number_in_words`: the validator stops trusting numbers written in words. DONE 2026-10-30** ([note](learning/017j-numbers-written-in-words.md)) — rules 5 and 7a–7c parse only DIGITS, so a number stated in words was invisible: claim "चौतिस पृष्ठको रू. २०,०००" (a WRONG pairing) with span "रु. २०,०००/-" passed every rule (now a test proving 7d is the only guard). 7d rejects a number word in a claim that the span does not contain — fail closed, no word->number conversion. Excluded "छ" (also "is") and "सत्र" (also "session"); accepted and documented "एक" (also "a"), English one/ten. A detection-only vowel/nasal fold covers spelling variants (चौँतीस / चौतिस) and never touches `_norm` or rules 4/5/7a–c. 138 words. **Offline over all 49 real claims (016b, 017b7, 017h, 017i incl. rejected): nothing ever served is newly flagged**; only 017i's q03 claims (चौतिस, छैसट्टी, दश, एक). 7 new tests fail with the rule removed. Suite 2084 passed / 3 skipped (+ known cache flake, passes alone); 016c/017b7 scores unchanged; `answer_v1` untouched. Review APPROVE
  - [ ] **NEXT: q03 is still not served, and digits alone would not fix it** — claim 0 pairs TWO fees (34 pages Rs 12,000 and 66 pages Rs 20,000) = 4 numbers, which rule 7b rejects by design. Serving it needs the PROMPT to ask for digits copied from the source and one pairing per claim: a new prompt version, measured with an answer run and re-judging
  - [ ] known limit: inflected number words ("सातौं", "दुईवटा") are not matched (whole tokens only)
- [x] **017k answer_v2: digits copied verbatim, one pairing per claim. COMPLETE 2026-10-30 — answer_v2 is the default** (017k-1, 017k-0, 017l, 017k-2)
  - [x] **017k-1 the v2 prompt, version selection, and a v1/v2 run. DONE 2026-10-30** ([note](learning/017k1-prompt-v2-and-a-noisy-ab.md)) — cause found: v1's rule 5 ("any digit not in a source rejects the whole answer") pushed the model to write numbers as WORDS, into 017j's blind spot. `rag/prompts/answer_v2.md` = v1 with rule 5 rewritten (digits verbatim, never words) + rule 5a (one label-value pairing per claim, a table = one claim per pair) + an invented, labelled format example. `PROMPT_VERSIONS` allow-list; `build_prompt` / `answer_question` / `run_answers --prompt-version`; the answer cache is keyed by version and refuses a mismatch; records store the version used. **Default stays answer_v1 (API unchanged).** Suite 2094 passed / 2 skipped. Review APPROVE. Runs on 8,374 / 29,786, alias, **default temperature, single sample** (`eval/reports/017k-v1-answers.jsonl`, `017k-v2-answers.jsonl`): v1 6 answered (5 cache replays) vs v2 4 (all live); too_many_numbers 6 -> 2. **q03 under v2 splits the fee table perfectly (8 claims); only the 2 minors' claims fail rule 7b** ("१० वर्ष भन्दा कम" + 34 + 9,500 = 3 numbers). q14 answered for the first time since 016c (three one-pairing claims). q09's v2 spans stitched columns with " | " (correctly rejected)
    - [ ] **THE FINDING: no sampling temperature is set (rag/llm.py), so single runs are noise-dominated** — q07 under v1 on the same index abstained in 017h's run and answered here. Not judged on purpose
    - [ ] **open decision (developer): "under 10 years" is a qualifier, not a pairing, but rule 7b counts it** — and one rejected claim rejects the whole answer
    - [ ] nice to have (review): v2's Nepali format example also appears in the English/Romanized prompts
  - [x] **017k-0 temperature as config, and the run-to-run noise measured. DONE 2026-10-30** ([note](learning/017k0-temperature-and-run-noise.md)) — `LLM_TEMPERATURE` in `rag/llm.py` (unset/empty -> 0; non-numeric, NaN, inf or outside [0, 2] -> config error naming only the variable), passed via `GenerateContentConfig`, kept out of `generate(prompt)`. `.env.example` gets an empty placeholder. **The live API now answers at temperature 0** (developer approved); a bad value makes /ask 503, never a silent wrong temperature. The answer-cache key includes the temperature; `run_answers --no-cache`; records store temperature. Suite 2104 passed / 3 skipped (+ the two known timing flakes, pass alone). Review APPROVE. **Noise, v1 ×2 live at temperature 0** (`eval/reports/017k0-v1-run1.jsonl`, `-run2.jsonl`): status identical **21/21**, claims 19/21 (only q10, q13 answered: wording differs; q13 2 vs 4 claims), reason wording 9/21. So whether a question is answered is now repeatable; exact wording is not. **Answered fell to 2/21**, not by noise: q01 writes the same good 5-claim answer in both runs but ONE span slips and one bad claim rejects all five; q09 run 1 dropped the `abstain_reason` key
    - [x] ~~**open decision: the all-or-nothing rejection policy**~~ — **developer chose "retry once" (C) on 2026-10-30** over "keep it" (A) and "serve only passing claims" (B); built in 017l
    - [ ] model glitch in an eval artifact: q02's abstain reason contains a Cyrillic fragment. Not shown to citizens (fixed per-language message since 018b)
    - [ ] nice to have (review): the API's `_open_cache` log line should say a bad `LLM_TEMPERATURE` is the cause
  - [x] **017l one validator-guided repair retry. DONE 2026-10-30** ([note](learning/017l-one-repair-retry.md)) — developer's decision C. On a REJECTION with problems (validator failures or unparseable output), one repair call with versioned `rag/prompts/repair_v1.md` (original prompt + previous answer + problem list, as data; "fix exactly these, change nothing else; remove what can't be fixed faithfully; abstain if nothing is left"), then the SAME validator decides. Never on a clean abstention or a served answer; at most 2 calls; the repair is a single attempt with no backoff (worst case stays near the old ~14 s, not ~28 s, against the 60 s frontend timeout); an LLMError on the repair -> the first rejection becomes the abstention. Cache key includes `repair_v1`; API response unchanged. Suite 2119 passed / 2 skipped. Review APPROVE. Measured (v1, temperature 0, no cache, `eval/reports/017l-v1-retry.jsonl`): **5 retries, 1 passed (q14), 5 extra calls; answered 2 -> 3.** q14's three visa-fee claims judged by the planner from the full chunk: pairings correct, all `p` ("visitor visa" drops "On-Arrival"), as 016c. **0 `u`, 0 `w`.** q03 and q06 repaired into honest abstentions; q01 repeats its span slip; q09 unparseable then `missing_key`
    - [ ] q01 cannot reproduce one exact span even when told what's wrong — worth looking at the span itself (punctuation `/ ` or OCR spacing) before blaming the model
  - [x] **017k-2 v1+retry vs v2+retry at temperature 0, judged; answer_v2 PROMOTED. DONE 2026-10-30** ([note](learning/017k2-promoting-answer-v2.md)) — decision rule fixed before the runs. v2+retry run twice (`eval/reports/017k2-v2-retry-run1.jsonl`, `-run2.jsonl`) vs 017l's v1+retry; 41 distinct claims judged by the planner from full chunks, **approved by the developer** (`eval/verdicts/017k2-v1-retry-claims.json`, `017k2-v2-run1-claims.json`, `017k2-v2-run2-claims.json`). **v1: answered 3, g8 p3 x3. v2: answered 5 and 5, g16 p6 x3 and g13 p4 x3. u0 w0 everywhere; v2 statuses identical 21/21** (claim wording still differs: 25 vs 20 claims). Rule (1) pass, (2) pass, **(3) passed only through its "unless each explained" clause** (x+p 6 -> 9 and 7, each noted), (4) pass. v2 newly answers **q01** (g4 p1, the verdicts 016c gave v1) and **q06**; q03 still rejected for the minors' rows (the repair did not drop "under 10" — safe). `PROMPT_VERSION = "answer_v2"`, v1 kept for one-line rollback; new API test proves /ask uses v2. Suite 2120 passed / 2 skipped. Review APPROVE
    - [ ] **q06 serves a garbled word from IRD FAQ chunk 246 under v2** — see the hard gate above; v1 avoided it only by refusing q06
    - [ ] **q10 answer-completeness gap (every arm):** the steps stop at "Submit"; the final step (print, take the documents to the tax office) is in the chunk but never served
    - [ ] q06 claim 2 splits "IRO **or** taxpayer service office" into two claims — judged g, but it can read as one required office
    - [ ] open decision (developer): "under 10 years" as a qualifier under rule 7b (q03's minors' rows)
    - [ ] full-repo `ruff check .` has 2 pre-existing errors outside this step (`frontend/scripts/export_api_schema.py` RUF100, `processing/extract_docs_run.py:178` BLE001)
  - [ ] **016c found a second, stronger reason to wait: the marks this sweep would be scored against are unreliable in BOTH directions.** q01's rank-1 chunk is marked `p` yet produced five grounded claims that fully answer the question; q02, q10 and q15 are marked `r` yet answer nothing. Their own provenance says they were judged from **"title + office_name + up to 300 characters"**, and the relevant content often sits deeper. So **hit@5 = 9/20 is an undercount of unknown size**, and sweeping `RRF_K`/`FUSE_FETCH` against these marks would fit noise in both directions. 017's 50+ questions must be judged from **full chunks**, not excerpts, or 017b inherits the same problem at a larger sample size

### Website — 5 / 7 done
- [x] **018 FastAPI endpoints — JSON only. DONE 2026-10-22. SPLIT AND TRIMMED (developer's call): 018a `/search`, 018b `/ask`; `/service` and `/office` deferred for want of data.** Two of the four endpoints this line originally named have no data to serve, so they are deferred with a reason rather than stubbed:
  - [x] **018a app skeleton + `/health` + `/search`. DONE 2026-10-22** ([note](learning/018a-search-endpoint.md)) — `api/main.py`, `api/models.py`, 25 offline tests, suite **1929 passed / 1 skipped**, ruff clean, review APPROVE after two must-fixes. Verified live against a real uvicorn and the real database, not only under TestClient: `/health` 200 with 8,426 documents / 30,451 chunks, and `/search` returned hits **identical to `rag.ask`** for the same Nepali question (0.7649 / 0.7596 / 0.7497).
    - [x] **the review's two must-fixes were the same mistake in two costumes: `except Exception` is not a boundary.** (a) A branch returned `str(exc)` to the client as a 400 for a `ValueError` out of `retrieve` — but `q`, `k` and `mode` are already validated by then, so that error comes from the embedder, numpy, the cache or a pgvector adapter, and **its text is not written by our code**. (b) `SystemExit` is a `BaseException`, so `except Exception` never caught it, and **`db/migrate.py` calls `sys.exit()` in six places on the connection path** — env var unset, the `.neon.tech` check, the `-pooler` refusal, the local-vs-hosted mismatch, unknown target — several of whose messages carry the HOST. On a misconfigured Render deploy `/health` is the first thing hit. Both fixed; the planner then exercised the **real** guard (a `-pooler` URL with `target=local`) rather than a patched one: `/health` 503, `/search` 500, and **nothing leaked** — not the password, host, `pooler`, `neon.tech` or the scheme
    - [x] **a DB outage on `/search` now returns 503, not 500**, matching `/health`. Not cosmetic: CLAUDE.md requires the frontend to show a friendly loading state while free hosting wakes, so 021's ask box must tell "retry shortly" from "this is broken". The empty-corpus 503 keeps a **different message**, and the catch is `psycopg.OperationalError` only — a test pins that a `ProgrammingError` still returns 500, so a real SQL bug cannot hide as "temporarily unavailable"
    - [x] **resolved, from 016b-1: a lone surrogate cannot reach the endpoint over HTTP.** The server decodes bad bytes to U+FFFD first, so that carried item is a non-issue **at the HTTP boundary**; `normalise_question`'s guard is still correct and still needed for the CLI. A test sends `%ED%A0%80` and pins that it is searched as U+FFFD rather than crashing
    - [ ] **carried to 021, PRODUCT: `/search` has NO SCORE FLOOR.** A corrupted or nonsense query returns five confident-looking hits with no signal anything is wrong — observed live when a Git Bash `curl` mangled a Devanagari query and the API returned OCR garbage at 0.52. Not an 018a defect: 016c already proved a similarity threshold cannot detect "no source" (the true negative scored **0.5476** against an answerable question's **0.5401**). But the endpoint now exposes it over HTTP and 021 puts it in front of citizens
    - [ ] **carried to 023: `/health` runs two `COUNT` queries**, which will wake a Neon scale-to-zero database on every uptime ping. A cheaper `SELECT 1` may be the right call before deploy
    - [ ] **carried to 019: the API has TWO error body shapes.** `ErrorResponse` is `{"detail": str}`; FastAPI's own 422 for a missing `q` or a non-integer `k` uses a list-of-objects `detail`. Recorded in the endpoint's `responses=` metadata so the generated TypeScript accounts for both. CLAUDE.md requires frontend types to change in the same commit as the endpoint, and `api/README.md` now says so Reuses `rag.ask.normalise_question` (NFC, empty and lone-surrogate rejection) and `rag.ask.retrieve`; `api/` holds routes and wire models only, never retrieval logic. The step's real content is the error boundary: ValueError -> 400 not 500, `check_k` -> 400, unknown mode -> 400, and a generic 500 that carries no traceback or `__cause__` chain
  - [x] **018b `/ask`. DONE 2026-10-22** ([note](learning/018b-ask-endpoint.md)) — `POST /ask`, 53 tests in `tests/test_api.py`, suite **1957 passed / 1 skipped**, ruff clean, review APPROVE after one must-fix. **Verified with ONE LIVE GEMINI CALL on the real index**: HTTP 200, `status` "abstained", `lang` "ne", `from_cache` false, 3 `help_links`, and a leak check over the body (`raw_text`, `problems`, `model`, `latency_ms`, `Traceback`, `__cause__`, `.env`, "API key") came back CLEAN. The server log held no question text, no secret and no traceback.
    - [x] **THE MUST-FIX, and the step's real lesson: "passed validation" only means something for the properties the validator actually checks.** The first implementation served the model's `abstain_reason` to the citizen, justified by "it already passed grounding validation". **False.** In `rag/answer.py` that field is touched in exactly two places — it must be a string or null (~197) and non-empty when abstained (~219). `validate_grounding` never inspects its content, and `decide()` returns it **verbatim** (~320). So it is free model-authored text derived from **untrusted** input, since the retrieved chunks are crawled government PDFs; an invented fee or an injected sentence would reach a citizen in our voice. **This is the same error 017f made the same day**, when "0 `PA#######` tokens" was read as "no personal data" and the UN sanctions excerpts walked through. Both times the sentence was true and the inference was not
    - [x] **Developer's decision 2026-10-22: do not serve it.** Every abstention returns a **fixed per-language message** (Nepali for `ne` and `rn`, English for `en`), written by us, stating no government fact. The model's reason is logged for evaluation, never returned. **The cost, recorded honestly:** the live CLI run earlier that day produced a genuinely useful abstention — "the sources do not pin down a single total, and fees differ by passport type and circumstance" — and the fixed message cannot say that. Safety over specificity, knowingly
    - [x] **the sqlite threadpool item is closed.** `AnswerCache.__init__` uses `sqlite3.connect`'s default `check_same_thread=True`, which fails on the **second concurrent** request, not the first. Fixed with a per-request cache closed in a `finally`; the alternative needed `check_same_thread=False` plus a lock and an edit to `rag/`. The test drives the endpoint from two threads held on a `threading.Barrier`, and **was verified to FAIL** when the cache was temporarily made a singleton — a concurrency test that cannot fail is worthless
    - [x] **the `LLMError` item is closed, with a distinction 016b did not need.** `rag/llm.py`'s `FIXES` strings ("Copy `.env.example` to `.env` and fill in `LLM_API_KEY`") are right for a developer at a terminal and wrong over HTTP, where they describe our configuration to a stranger. The API logs `kind` and returns fixed public text. Our own misconfiguration (`MISSING_CONFIG`, `INVALID_KEY`, `MODEL_NOT_FOUND`) becomes a generic **503** — a broken key is not the citizen's problem; `QUOTA_EXHAUSTED` becomes **429** with `help_links` and a `Retry-After`, which is CLAUDE.md's "serve a cached answer if one exists, otherwise a friendly message with links"
    - [x] **the cached-answer item was already satisfied inside `answer_question`**, which re-judges a cached answer against the **live** hits before serving. The endpoint must not add a second lookup, and a comment says so
    - [x] **an abstention is HTTP 200, not an error** — "I am not sure" is a correct answer, and a frontend treating it as a failure would break the project's most important behaviour. The response is built field by field from an explicit Pydantic model, never by dumping `to_dict()`, so a field added to `AskResult` later cannot reach the wire; `raw_text`, `problems`, `model` and `latency_ms` are all excluded
    - [ ] **carried: `retry_after_seconds` is hardcoded to 60 and is only a hint.** It reflects the usual per-minute free-tier limit; a daily quota would need far longer, and the SDK gives no honest signal to base it on
    - [ ] **carried: a non-quota `LLMError` loses the retrieved hits**, because `answer_question` re-raises, so those 503s carry no `help_links`. Threading hits through that exception would mean changing `rag/`
    - [ ] **carried to 023: no real multi-process deployment has been tested.** The two-thread test uses `TestClient` threading, not uvicorn workers
    - [ ] **carried, privacy, deliberate not accidental: the model's real `abstain_reason` is logged at INFO** for evaluation and could echo the question if the model quotes it. CLAUDE.md permits logging questions for improvement, so this is within policy and recorded as a choice
    - [x] **all four items 016b-1 and 016b-2 addressed to step 018 are now closed:** `sqlite3.connect`'s `check_same_thread=True` versus FastAPI's threadpool (fixed); lone surrogates at the endpoint boundary (resolved in 018a — they cannot arrive over HTTP, the server decodes bad bytes to U+FFFD first); `LLMError` with no exception chain (done, and narrowed further: the `fix` text is logged, never served); and a cached answer re-validated against the LIVE hits (already inside `answer_question`)
  - [ ] **DEFERRED, `/service`: nothing to serve.** Service pages are hand-curated files in `content/`, and `content/` holds only a README — that is step **020**. Defining the response shape first would be guesswork
  - [ ] **DEFERRED, `/office`: no office data worth serving.** There is no offices table; `documents.office_name` / `office_name_en` yields **16** offices with document counts, but CLAUDE.md's office page wants **contact info**, and no structured contact data exists anywhere in the corpus. Inventing one would break the "never invent government facts" rule
- [x] **018c `POST /report`, the endpoint behind 022's "report wrong information". DONE 2026-10-23** ([note](learning/018c-report-endpoint.md)) — developer's calls: reports go to a **Postgres `reports` table** (migration 005; a file would be wiped on Render's free disk), and the optional **email is kept, used only to reply**, never logged, never sent to the LLM; **no IP or user agent is stored**. A separate write connection through the host-guarded `get_target_url`; `rag.search._connect` stays read-only. 201 on success, `OperationalError` → 503, else generic 500; in-memory limit 5 per 10 min per client (429 + `retry_after_seconds`), memory bounded by pruning; NUL bytes rejected with 422 (Postgres text cannot hold them); CHECK constraints repeat the API rules. Frontend types regenerated and `report.ts` switched to them with a type-only drift check. **76 API tests, suite 1976 passed / 1 skipped, ruff clean on `api`/`tests`; frontend 135 tests, `tsc`, `eslint`, `next build` clean; review APPROVE, no must-fix.** **Verified end to end**: a POST from origin `http://localhost:3000` to a real uvicorn on the local DB returned 201 with the CORS header and the row landed; test rows deleted
  - [ ] **carried to 023:** apply migration 005 on Neon (with 003 and 004); run uvicorn with `--proxy-headers` behind Render, or the limiter keys every client on the proxy's address
  - [ ] carried: nothing reads reports yet — no admin view or export; a Nepali speaker should check the new email note wording
  - [ ] carried: FastAPI's own 422 body echoes the submitted input back to the same client (not logged)
  - [ ] **carried, flaky: `tests/test_api.py::test_ask_cache_works_from_two_threads` failed 2 of 5 runs in 018c review** (`assert 1 == 2`), untouched by 018c; looks like a race in the test's counting. Fix before 023, same reasoning as the crawler-resume flake
  - [ ] carried, pre-existing: `ruff check .` reports 2 errors outside this step (`frontend/scripts/export_api_schema.py` unused `noqa`, `processing/extract_docs_run.py` blind `except`)
- [ ] **019 Next.js setup, layout, Nepali/English toggle. IN PROGRESS, SPLIT (2026-10-22):** the approved mockups (phone and desktop, both themes) are the design; they live only in a private claude.ai artifact, not in this repo
  - [x] **019a scaffold, design tokens, light/dark themes, self-hosted fonts, site shell. DONE 2026-10-22** ([note](learning/019a-frontend-scaffold.md)) — `frontend/` on Next.js 16.4.2 (Cache Components on), TypeScript, Tailwind v4. **8 tests, `tsc`, `eslint` and `next build` all clean**, and the built site was loaded in real Chromium in both themes: the fonts load (Tiro Devanagari Hindi, Mukta), the toggle flips the theme and survives a reload, the first Tab stop is the skip link, no console errors. Three deliberate breakages were run against the tests (a missing English key, a toggle that always goes dark, a hard-coded colour); **the third was not caught at first** because jsdom rewrites hex colours to `rgb(...)`, so the test was widened. This step is larger than CLAUDE.md's ~5 file / ~200 line guide because a scaffold is. Light theme is "Himalayan blue and snow", dark is crimson and saffron
    - [ ] **carried: shadcn/ui is not initialised.** Nothing in the shell needs it; add it when the first component does
    - [ ] **carried: the danphe in `Mark.tsx` is placeholder artwork.** The real mascot needs an image model (the `ip-as-logo` workflow) or supplied files
    - [ ] **carried: the shell has no Menu and no report link yet.** Both would be dead controls today; they arrive with the pages they point to (022 for the report link)
    - [ ] **carried: `npm audit` reports high-severity findings in development dependencies** after the scaffold; production dependencies report none. Review before 023
  - [x] **019b language in the URL, remembered choice, generated API types. DONE 2026-10-22** ([note](learning/019b-language-and-api-types.md)) — pages live under `/ne` and `/en`; `/` redirects by saved choice, then browser language, then Nepali; a two-link toggle switches language on the same page. `src/api/types.ts` is generated from `frontend/api-schema.json`, which `frontend/scripts/export_api_schema.py` writes from `api/models.py` (pydantic only). **38 tests, `tsc`, `eslint`, `next build` clean; verified in real Chromium.** **A real bug passed every unit test and was found only in the browser:** the proxy saved the language cookie on any request, and the English page's background prefetch of the `/ne` link overwrote it, so just reading `/en` changed the saved choice to Nepali. The proxy now only reads the cookie; a click on a language link saves it; a regression test pins it, and was confirmed to fail when the bug is put back
    - [ ] **carried: the types file is only as fresh as `api-schema.json`.** `types.test.ts` catches a stale `types.ts` but cannot know the schema file was not re-exported after `api/models.py` changed. Re-run the export and `npm run gen:api` in the same commit as any model change
    - [ ] **carried: no per-page `hreflang` yet.** Only Home declares its language alternates; each new page must declare its own
  - [x] **019c Home page. DONE 2026-10-22** ([note](learning/019c-home-page.md)) — ridge and greeting, a photo box with the search pill inside it and a cycling placeholder that changes with the photo, a bottom pill that appears when the real search box scrolls out of view, "How Saral works", "What Saral won't do", the large wordmark. **69 tests, `eslint`, `next build` clean; axe-core found 0 violations** in `/ne` and `/en`, light and dark at 1280px, plus Nepali at 390px; no horizontal overflow at 1280 or 390. Mutation checks confirmed the new tests fail when the behaviour is broken (pill position, photo-change reset, reduced motion, trimming, Nepali numerals, logo link name, notice landmark). axe found two real problems that were fixed: the notice strip sat outside any landmark, and the logo link's accessible name did not contain its visible text
    - [ ] carried: `/[lang]/ask` does not exist yet, so submitting the search 404s until 021
    - [ ] carried: ~~the three Home photos are CSS-colour stand-ins~~ (closed by 019d), the danphe mark is placeholder artwork, and there is no Menu or report link in the shell yet
    - [ ] carried: the big wordmark sits above the shell footer (the mockup had it below the disclaimer); shadcn/ui is not initialised; `npm audit` reports dev-dependency findings to review before 023
  - [x] **019d Real Home photos. DONE 2026-10-23** ([note](learning/019d-home-photos.md)) — the three CSS-colour stand-ins are now the developer's own Unsplash photos: Boudhanath Stupa (shown first), Patan Durbar Square, Phewa Lake, with captions naming the place and crediting the photographer. Originals stay local in gitignored `/images/`; `frontend/scripts/optimize-photos.mjs` writes 2000px WebP q65 (~180–310 KB) to `frontend/public/photos/`; `next/image` with `fill` + `sizes` serves **~51–66 KB per photo at phone width** (measured). `priority` on the first-shown photo only. A top scrim keeps the search pill readable, **measured per pixel**: typed text 2.7:1 → ≥6.8:1 worst case, placeholder ≥3.6:1 (passes 3:1 large text). **137 tests, `tsc`, `eslint`, `next build` clean; review APPROVE, no must-fix.** Not eyeballed in a real browser (Chrome extension disconnected)
    - [ ] carried: no mobile-specific crop (object-cover trims the sides on phones); check on a real device, add `object-position` only if a subject is cut off
    - [ ] carried: the Next image optimiser draws on Vercel's image-optimisation quota at 023; `unoptimized` is the fallback
- [x] **020 Service page template. DONE 2026-10-22 (template and ONE placeholder service)** ([note](learning/020-service-page.md)) — `/[lang]/services/[slug]` with needs, numbered steps, fees, where, sources as receipts, sticky sidebar on desktop, a draft notice instead of the verified badge, `noindex` for drafts; content is hand-written JSON in `frontend/content/services/`. **107 tests, `tsc`, `eslint`, `next build` clean; axe 0 violations** (en light and ne dark at 1280px, ne light at 390px), no overflow. **No real facts are in it: every field of `passport` is `TODO_VERIFY`**, and a test refuses to let a page be marked verified with a gap or without sources
  - [ ] carried: the real first services (passport, national ID, driving licence) must be filled from official sources and verified by a person; set `verifiedOn` and add sources
  - [ ] carried: no services index page and no Home link to services yet; an unknown service slug returns HTTP 200 with the not-found page (Next.js 16 Cache Components behaviour); update root `content/README.md` when the first service is verified
- [x] **021 Ask page UI. DONE 2026-10-22** ([note](learning/021-ask-page.md)) — `/[lang]/ask` reads `?q=`, calls `POST /ask`, and shows answered (numbered sources as receipts with collection date, sticky column on desktop), abstained (fixed message and help links), loading and "waking up" after 6s, 429 (retry delay), 503, timeout (60s), offline and 500, each with a Try again button, in both languages and both themes. **96 tests, `tsc`, `eslint`, `next build` clean; axe found 0 violations** across answered/abstained/429/503/500 in en light, ne dark (1280px) and ne light (390px); no horizontal overflow. Checked in real Chromium against a **stub API**, not the real one. Mutation checks confirmed tests catch: an old answer under a new question, untrimmed input, English numerals on the Nepali page, the retry delay
  - [ ] carried: not yet run against the real API (CORS default allows `http://localhost:3000`; set `NEXT_PUBLIC_API_URL` otherwise)
  - [x] the report link on answer and error pages arrived with 022
  - [ ] carried: receipt dates are shown as ISO, not Bikram Sambat
  - [ ] carried: the main-page cycling examples link to this page, but the answer text language is whatever the API returns for the question
- [x] **022 Report-wrong-information form UI. DONE 2026-10-23 (frontend only)** ([note](learning/022-report-form.md)) — `/[lang]/report`: five reason chips (radio inputs), details, optional email, sending/sent/rate-limit/503/timeout/offline/error states, typed text kept on failure; report links in the footer, under answers and "we don't know" messages, on the ask error state and on service pages, carrying what is reported and where from (`from` accepted only if it is a site path). **135 tests, `tsc`, `eslint`, `next build` clean; axe 0 violations** (validation and thank-you states, en light and ne dark at 1280px, ne light at 390px). Mutation checks caught: missing reason check, no double-submit guard, loosened redirect guard, untrimmed details. axe found crimson error text failing contrast in dark, now accent colour. Exercised against a **stub**, because `POST /report` does not exist
  - [x] ~~carried: request shape hand-written in `frontend/src/api/report.ts`~~ — closed by 018c, now generated types
  - [x] ~~carried: the promise about storing reports and emails is for 018c to decide~~ — closed by 018c: email used only to reply
> **Before this step: 017b (retrieval tuning), and the repair work — 017c, 017d and 017e.**
> Deploying first would publish a citizen-facing site that can still serve garbled text as an
> answer, which CLAUDE.md's first rule forbids: a wrong answer costs a real person time and
> money. **A dropped document is not a repaired one.** 017a removed 5,247 chunks from the index
> and 017a-2 removed 90 more; some of that is real service content whose only defect is a broken
> text layer, and it comes back through 009's render-and-OCR path, not by lowering a threshold.
> Developer's call, 2026-10-21: the repairs ship before deployment.

- [ ] 023 Deploy — Vercel (frontend), Render (API), **Neon** (DB — chosen over Supabase 2026-10-20), plus the separate query-embedding service. **The hosted DB is still on migration 003 and has never served a retrieval query:** it needs 003 + 004 and a reload, and `--target hosted` has never been run for 014a, 014b, 015a, 015b or 015c. **Hosted RELOADED 2026-10-29 (developer's permission):** migrations 003, 004, 005 applied; `load_chunks --target hosted --yes` loaded 29,827 chunks / 8,376 documents (load 63 s, HNSW 17 s), 349.4 MB, `check_db --target hosted` no failures; **0 chunks and 0 documents from the 119 rule-5 personal-data documents** (017f + 017g) — the privacy work now holds on Neon too. Hosted eval: alias **30/47 = local**; vector exact 24/47 = local, but vector at ef_search 400 is **23/47**: Neon's graph is worse than local's. Hosted recall@5 vs exact: ef 40 → 0.852 (326 ms/search), **400 → 0.961 (309 ms)**, 1000 → 1.000 (416 ms), exact 545 ms. Two open decisions before 023: **(1) ef_search 400 vs 1000 on hosted** (+~100 ms per search for the last 4% of recall); **(2) the ~300 ms floor is round trips, not search** — BEGIN / SET LOCAL / query / COMMIT at ~78 ms each, and alias runs up to 3 searches one after another, so hosted retrieval alone can reach ~1 s. Folding the SET into the query's round trip and running the variant searches in one statement or concurrently are the levers. **Requirement from 017b-5: the query-embedding service must accept a batch of up to 3 texts in ONE request and return vectors in input order** (`embed_queries` relies on both; without a batch endpoint the 94 ms batched cost becomes ~3 network round trips)
- [ ] 024 First real users + feedback fixes

**Phase 1 is done when** 50+ federal questions are answered correctly with correct citations.

## Phase 2 – Provincial + remaining federal (Days 19–30) — 0 / 8 done
- [ ] 025 Spiders for 7 provincial governments
- [ ] 026 Spiders for remaining federal ministries/departments
- [ ] 027 Province metadata + location picker
- [ ] 028 Province-filtered retrieval + eval questions per province
- [ ] 029 Auto-generated provincial office pages (labelled as auto-generated)
- [ ] 030 Scheduled re-crawls + change detection
- [ ] 031 Answer caching + usage logging
- [ ] 032 DB size monitoring + fixes from user feedback

**Phase 2 is done when** province-specific questions return correctly different answers per province.

## Learning notes index
<!-- learning-writer adds a line per note: - [001 – Title](learning/001-....md) -->
- [001 – Project setup](learning/001-project-setup.md)
- [002 – Gemini API test from Nepal](learning/002-gemini-api-test.md)
- [003 – Embedding backend (CPU baseline)](learning/003-embedding-backend.md)
- [004 – Database schema with pgvector](learning/004-db-schema.md)
- [005 – First spider: polite, verified raw storage](learning/005-first-spider.md)
- [005b – Finding what link-following cannot see](learning/005b-crawler-discovery.md)
- [005c – Fetching the documents, not just the pages](learning/005c-asset-documents.md)
- [006 – Deciding what is worth keeping](learning/006-page-filtering.md)
- [007a – Extracting text, and the filter that ate the fees](learning/007a-html-extraction.md)
- [007b – Three ways a government PDF lies to you](learning/007b-document-extraction.md)
- [008a – A font is not an encoding](learning/008a-preeti-conversion.md)
- [008b – Damage you cannot undo](learning/008b-unicode-damage.md)
- [008c – Routing documents: four situations that looked like one](learning/008c-document-routing.md)
- [008d – Applying the Preeti converter, and quarantining its output](learning/008d-preeti-applied.md)
- [008e – Repairing transposed glyphs in the source](learning/008e-transposed-glyphs.md)
- [009b – Two imperfect readers](learning/009b-fee-tables.md)
- [009 – OCR: going back to the pixels](learning/009-ocr.md)
- [010a – Dedup: one copy of each text, and a human for the rest](learning/010a-dedup.md)
- [010b – Metadata tagging: measure the language, don't copy the label](learning/010b-metadata.md)
- [011 – One config-driven crawler, and an honest account of what it did not crawl](learning/011-config-driven-crawler.md)
- [011d – Running every crawl at once (without being rude)](learning/011d-parallel-crawl-runner.md)
- [012 – Chunking: every chunk is a slice of the page](learning/012-chunking.md)
- 013a – *note still owed* (the step is done; see the 013a/013b section at the top)
- [013b – Loading Postgres from the cache: verify first, one transaction, and name the half-finished state](learning/013b-loading-postgres.md)
- [013c – Uploading to Neon: guard the target before you can wipe it](learning/013c-uploading-to-neon.md)
- [014a – Vector search: match the operator to the index, and label your measurements](learning/014a-vector-search.md)
- [014b – The retrieval baseline: prove your 100% is not a tautology](learning/014b-retrieval-baseline.md)
- [015a – Keyword search: normalise both sides, and time the ranking separately](learning/015a-keyword-search.md)
- [015b-1 – The ranking cost: a stored tsvector, and proving the results did not change](learning/015b1-ranking-cost.md)
- [015b-2 – RRF: fuse by position, and write a test that can fail](learning/015b2-rrf-fusion.md)
- [015b-3 – Measuring fusion: the step that proved the feature should not ship](learning/015b3-measuring-fusion.md)
- [015c-1 – An alias table checked against the corpus, so it cannot drift into invention](learning/015c1-alias-table.md)
- [019a – The frontend scaffold: tokens, themes, fonts, and the site shell](learning/019a-frontend-scaffold.md)
- [019b – The language is part of the URL, and the API types are generated](learning/019b-language-and-api-types.md)
- [019c – The Home page: photo search, bottom pill, and the trust sections](learning/019c-home-page.md)
- [019d – Real photos on the Home page, light enough for mobile data](learning/019d-home-photos.md)
- [021 – The ask page: asking the API and showing every way it can end](learning/021-ask-page.md)
- [020 – The service page template and the first (draft) service](learning/020-service-page.md)
- [022 – The "report wrong information" form](learning/022-report-form.md)
- [018c – The report endpoint: storing what citizens tell us is wrong](learning/018c-report-endpoint.md)
- [017b-7a – Answers under alias retrieval: making the run auditable](learning/017b7a-answer-run-under-alias.md)
- [017b-7b – Judging the alias answers: faithful is not the same as correct](learning/017b7b-judging-alias-answers.md)
- [017h – Superseded documents: a dated human ruling, not a detector](learning/017h-superseded-documents.md)
- [017i – The last copy of a stale table: one fix exposes the next bottleneck](learning/017i-last-copy-of-a-stale-table.md)
- [017j – Numbers written in words: a validator only sees what it parses](learning/017j-numbers-written-in-words.md)
- [017k-1 – Prompt v2 and a noisy A/B: prompt and validator are one system](learning/017k1-prompt-v2-and-a-noisy-ab.md)
- [017k-0 – Temperature and run noise: measure the noise before the effect](learning/017k0-temperature-and-run-noise.md)
- [017l – One repair retry: the same checker decides both times](learning/017l-one-repair-retry.md)
- [017k-2 – Promoting answer_v2: read your own decision rule honestly](learning/017k2-promoting-answer-v2.md)
- [017m-1 – English in a Preeti font: invert the table, then measure precision](learning/017m1-english-in-a-preeti-font.md)
- [017m-2 – A reviewed repair table: scoped, exact, idempotent](learning/017m2-a-reviewed-repair-table.md)
- [017e-1 – OCR triage: decide what is worth the expensive step](learning/017e1-ocr-triage.md)
- [017d-1 – OCR with a readability gate: a gate is evidence only if it can fail](learning/017d1-ocr-with-a-readability-gate.md)
- [017d-2 – OCR back into the index: present is not the same as retrieved](learning/017d2-ocr-back-into-the-index.md)
- [017n – Retrieval depth: more context, less stable](learning/017n-retrieval-depth.md)
- [017o – List ordinals and honest abstentions: define an exemption by role, not shape](learning/017o-list-ordinals-and-honest-abstentions.md)
- [017p – answer_v3, not promoted: a prompt change moves every answer](learning/017p-answer-v3-not-promoted.md)
- [017q – An ordinary-passport variant, reverted: best-score fusion cannot be steered by adding a variant](learning/017q-ordinary-passport-variant-reverted.md)
- [017r – Texting-style Romanized Nepali: vocabulary as data with evidence](learning/017r-texting-romanized-nepali.md)

(Also still missing from this index, noted earlier and not fixed yet: 011e, 011f and 011g, whose
note files do exist in `docs/learning/`.)

## Decisions

Every standing decision, newest first. A decision lives here once it is settled; the step section
that made it carries the evidence.

### Process
- **Stop tuning retrieval; build what a citizen sees** (2026-10-20). 016, then 017's eval set, then the
  website. Retrieval tuning becomes step **017b**, gated before 023 deploy. Reason: day 11 of a
  one-month build had 0 of 7 website steps done, and four retrieval sub-steps bought ~1 question.
- **Work directly on `main`** — no step branches, no issues, no PRs (2026-10-10). Plan → code → test →
  review → learning note all happen before the commit, so nothing lands unreviewed.
- **Commits carry no attribution trailer** (developer's decision).
- **Planner delegates; subagents implement** (`coder`, `tester`, `reviewer`, `learning-writer`). The
  planner writes no implementation code, and sends work back with specific feedback rather than
  rewriting it.

### Retrieval
- **Vector search is the default retrieval path** (2026-10-20, 015b-3). The vector+keyword hybrid was
  built and measured at 7/20 against vector's 9/20, so it was **not shipped**. Nothing had defaulted to
  it, so this is a finding rather than a revert. The fusion code stays, because alias variants need it.
- **Fuse by rank position only, never by score** (015b-2). Cosine and `ts_rank` share no scale. Keyed on
  `(source_url, chunk_index)`, never `chunks.id`, which renumbers on every reload. `RRF_K=60`,
  `FUSE_FETCH=30`, unweighted, untuned.
- **No transliterator or translator subsystem** (2026-10-10, delivered as 015c-1). Romanized Nepali has
  no standard spelling, so rule-based conversion fails on exactly the messy queries that need help, and
  the existing Python libraries target names and addresses. Instead: a hand-curated TOML alias table
  whose **Devanagari spellings are all verified present in the corpus**, fused as extra query variants.
- **Alias expansion is not the default yet** (2026-10-20, 015c-2). Directionally positive, one rescued
  question, and each variant costs another hosted embedding call. Decided in 017b, after measuring
  whether the variant embeddings can be batched into one request.
- **No Devanagari→English alias expansion yet** (015c-1). It would import the English report and
  consular-handbook noise 015b-3 measured into the 9 questions whose keyword leg already works.
- **No per-document cap yet** (014b, re-deferred twice). Real problem — questions whose whole top-5 came
  from one document — but adding it mid-measurement would confound the thing being measured. 017b.
- **Keyword search uses the `simple` config with OR over content terms** (015a). Postgres has no Nepali
  stemmer. OR beats AND on coverage (20 of 21 questions against 9). `pg_trgm` is still **not** created —
  nothing needs it.
- **Ranking reads a stored generated `tsvector`** (015b-1, migration 004). `ts_rank` had been re-parsing
  every matching row, so the most common terms cost the most. 5.49 s → 0.58 s over the smoke set, with
  byte-identical results.
- **`chunks.text` stays byte-identical; matching uses a separate normalised column** (015a). Every answer
  cites its source, so a citizen must see the government's own bytes, never ours.

### Data and hosting
- **The hosted database is Neon, not Supabase** (2026-10-20, 013c). 1 GB against 500 MB, and no 7-day
  idle pause. Always the **direct** connection string, never `-pooler`: PgBouncer in transaction mode
  drops session `SET`, so an index build would silently crawl at the 64 MB default.
- **`office_name` holds the Nepali name; `office_name_en` was added ahead of the bilingual UI**
  (2026-10-19), because adding a column after the hosted upload would mean rewriting 36,644 rows.
- **Vectors are `halfvec(1024)`**; query embeddings come from a **separate small service**, because the
  hosted API cannot load `bge-m3`. Documents and queries must always use the same model and revision.
- **The corpus cleanup comes before the big eval set** (2026-10-20). 22 of the keyword leg's 95 top-5
  slots are categories CLAUDE.md's own Skip rule excludes — tender notices, press releases,
  annual/progress reports, firm name lists — and 21 of those 22 are irrelevant. Building 017's gate on
  the dirty corpus would bake that distortion in.
- **Phase 3 (753 local levels + 77 DAOs) is out of scope this month**, by decision, not oversight.

### Evaluation honesty
- **All relevance verdicts so far are model-judged and `human_verified: false`** (014b, 015b-3, 015c-2;
  105 + 117 + 34 marks). Phase 1's gate needs the developer's own verification of a sample.
- **Judge from the full chunk text, not an excerpt** (2026-10-20, 015c-2). Marking from 300 characters
  of a 1,914-character chunk produced a wrong `r` that briefly carried the headline.
- **An unjudged hit is `unknown`, never a miss** (015b-3). Against the verdict set as it then stood, 88%
  of the keyword leg's top-5 slots were unjudged against 7% of vector's, so defaulting the missing label
  would have manufactured the conclusion we already suspected. `eval/score.py` flags any affected number
  INCOMPLETE.
- **A test that cannot fail is not a test** (015b-2, 015c-1). Shown twice: a score-blindness test that
  passed with `hit.score` wired into the sort key, and a typo'd TOML section that loaded an empty table
  and raised nothing. Pin an invariant by watching the test fail.

## Next task when work resumes
This section is append-only: each round's notes are kept, and superseded plans are marked rather than
deleted, so a wrong call stays visible next to the correction. The scannable checklist is at the top.

**Recommended next (2026-10-20, after all of 015b landed): 015c, the alias table — and it is now the
*only* remaining part of 015.** Vector search stays the default retrieval path, because 015b-3
measured the hybrid and it is not better (9/20 → 7/20 hit@5). That is a finding, not a revert: no
code shipped hybrid as a default.

**015c is still worth doing, and 015b-3's data says why.** q08 returns an **empty keyword leg**, and
the reason is the one the alias table exists to fix: term selection works fine (`nagarikta`,
`pramanpatra`, `kasari`, `banaune` — four terms), but **no chunk contains the Latin-script
spellings**. Measured: `nagarikta` matches 0 chunks while `नागरिकता` matches 712 and `प्रमाणपत्र` 970.
No amount of fusion tuning can match a string the corpus does not contain; only a cross-script alias
table (passport / राहदानी / rahadani) can. And 015c fuses alias **query
variants** through 015b-2's existing machinery, where both legs are vector-quality: the
agreement bias that hurt the vector+keyword hybrid is appropriate between variants of the same
question. So 015c tests fusion in the setting it actually suits.

**Then the corpus cleanup, which 015b-3 gave a sharper argument for.** 22 of the keyword leg's 95
top-5 slots are documents CLAUDE.md's **Skip** rule already excludes (tender notices, press releases,
annual/progress reports, firm name lists), and 21 of those 22 are irrelevant. That is on top of the
4,426 Preeti-damaged and 1,935 annual-report chunks already queued. **Today's verdict on fusion was
reached on a corpus that violates the project's own skip rules, so fusion deserves a re-measurement
after the cleanup — before anyone tunes a constant.**

**Superseded — Recommended next (2026-10-20, after 015a landed): 015b, RRF fusion.** The developer's direction is
015 in full, then the corpus cleanup, and all three input languages must work (Romanized Nepali,
Nepali, English). 015b does the fusion; 015c adds the alias table that makes the third language work.

**015b must do four things, in this order:**
1. **Fix the ranking cost before wiring fusion.** `ts_rank` re-parses `to_tsvector` per matching row
   (0.10 s at 547 rows, 0.30 s at 2,014). Either a stored `tsvector` generated column (migration
   004) or rank only a capped candidate set. Fusing on top of a 0.24 s keyword leg makes the hosted
   path slower than the 78 ms round trip it already pays.
2. **Rename `Hit.similarity` to `score`**, in the same commit as the fusion, because this is the
   first code path that sees cosine and `ts_rank` together. The fusion function takes `list[Hit]` and
   **never reads the score** — test it with identical rankings carrying wildly different scores.
3. **RRF proper:** `1/(60 + rank)` summed over the lists that returned a chunk; fuse on
   `(source_url, chunk_index)`, never `chunks.id`, which is an identity column and renumbers on every
   reload; over-fetch about 30 per list before cutting to k, since fusion can only reorder what it is
   given; unweighted to start, because RRF exists precisely so two incomparable scales need no
   calibration; and degrade to vector-only when term selection yields nothing.
4. **Measure four numbers, not one:** hit@5 for vector alone, keyword alone and fused over the same
   21 questions; whether fusion *regresses* questions vector already answered; and how many fused
   top-5 chunks came only from the keyword list — that last one says whether keyword search
   contributes signal or noise.

**Judging is now cheap, which is the point of `eval/verdicts/014b-model.json`.** It holds all 105
model-judged verdicts keyed by `(source_url, chunk_index)`, so a ranking change needs verdicts only
on hits that are genuinely new — roughly 20-40 per iteration instead of 105. Those verdicts are
**model-judged and not human-verified**, and `expected_url_substrings` is still deliberately empty.

**Then 015c, then the cleanup step** (4,426 Preeti-damaged chunks + 1,935 annual/progress-report
chunks, about 17% of the index, both actively taking top-5 slots). The developer chose 015 first.

**Superseded — Recommended next (2026-10-20, after 014b landed): fill in the verdicts, then 015.** Step 014 is
complete end to end — see "014b is FINISHED" near the top. Two things are worth doing in this order.

**First, a task only the developer can do:** `eval/reports/014b-baseline.md` has 105 blank
`- verdict:` lines and every `hit@k` reads `unjudged`. Recall@5 of 100% proves only that the index
matches exhaustive vector search; **nothing yet says any hit answers the question.** Judging those
hits, then filling `expected_url_substrings` in `eval/questions/smoke.jsonl`, converts the worksheet
into the regression gate 015 must beat. Rerunning the report requires `--force`, which exists
precisely so a rerun cannot erase that work.

**Then 015, keyword search + hybrid with RRF,** with three things 014b established:
- **Do not tune the vector index.** Recall@5 is 100% and rank-1 agreement 20/20, confirmed at k=50
  and k=200 with `ef_search` up to 400. There is no recall to recover there.
- **Weigh a per-document cap** (for example at most 2 chunks per `source_url`). 2 of 20 questions
  returned all five hits from one document, and a single source cannot corroborate itself when
  citations are required and sources may conflict. Keyword search alone will not fix concentration.
- **Keep the `simple` text search config and/or `pg_trgm`** (Postgres has no Nepali stemmer), and
  apply 009's joiner/normalisation constraint recorded further down this section.

**Also waiting, in rough priority order:** 016 needs an "I am not sure" rule that is **not** a score
threshold (the true negative outscored an answerable question, 0.5476 to 0.5401). One step should fix
`rag/selection.py`'s `annual_report` rule and reload — 1,935 chunks, 5.3% of the corpus, are annual
or progress reports that are actively taking top-5 slots. And `--target hosted` has never been run
for 014a or 014b, so hosted retrieval remains unverified end to end.

**Superseded — Recommended next (2026-10-20, after 014a landed): 014b, the smoke questions and the honest
baseline.** 014a can search; nothing yet says whether what comes back is *right*. `eval/` holds only
`filter_labels.jsonl`, so there is no question set and no score to regress against. 014b writes 10
questions (at least 4 Nepali, ~3 English, at least 2 Romanized Nepali, per CLAUDE.md's rule that
Romanized Nepali is a first-class query type) covering services we actually crawled — passport,
national ID, driving licence, PAN, company registration, foreign employment, social security,
immigration — then reports three things: HNSW **recall@5 vs exact search** (013c measured speed,
never recall), how often the top 5 collapses onto a single document, and the developer's own
relevance judgement per question. That judgement is the baseline 015's hybrid search must beat.

Questions only — **no expected answers and no fees.** Expected sources get filled in after looking
at what actually came back, so no government fact is invented. Build and measure against **local**:
hosted's 78 ms is round trip, not database.

**Two things 014a left unverified**, both cheap to fold into 014b: `--target hosted` has never been
run, and the exit-1 empty-table branch has never been executed.

**Superseded — Recommended next (2026-10-20, after 013c landed): 014, vector search.** Step 013 is complete end
to end — see "013c is FINISHED" near the top of this file. Both databases hold 8,701 documents and
36,644 chunks, both verified index-backed by `EXPLAIN`. Local answers a top-5 cosine search in
59 ms wall clock; hosted answers in 78 ms, of which **78 ms is the round trip to Singapore** and
0.5 ms is the database. Build and measure 014 against local, or you will be timing your ISP. `python -m db.load_chunks --target local --yes`
rebuilds local in about 40 s and `--target hosted` in about 85 s, so neither is precious.

Build 014 against **local**: it is faster to iterate on, costs none of the hosted CU-hours, and
retrieval quality is the open question, not hosting. `eval/` still has no question set, so 014 needs
about 10 hand-written smoke questions including at least one in Romanized Nepali
("passport kasari banaune"), per CLAUDE.md's rule that Romanized Nepali is a first-class query type.

**Supersedes the previous entry**, which recommended 014 *because 013c was blocked*. 013c is no
longer blocked; it is finished. The recommendation is the same, the reason is not.

**Two chores worth doing while they are cheap:**
1. **013a's learning note was never written** (commit `bbf75b8` skipped steps 5 and 6 of the
   per-step loop). The numbers are in the section at the top of this file and the code is
   `rag/embed_run.py` + `rag/selection.py`.
2. **Move the throwaway-database test fixture into a `tests/conftest.py`.** `tests/test_load_chunks.py`
   imports the private `_fail_or_skip` from `tests/test_db_schema.py` and repeats its fixture. It
   works, and the reviewer explicitly did not block on it, but it couples two test modules.

**Also worth knowing before 014:** `db/load_chunks.py` is 494 lines and step 013b totals ~826 lines
across 4 files, against CLAUDE.md's ~200-line guideline. Judged acceptable (about 40% of the loader
is comments and report output, and it reuses `rag/embed_run.py` rather than duplicating it), but 013c
and 014 should be scoped tighter.

**Superseded — Recommended next (2026-10-19): 013, document embeddings + upload — but fix the office
names first.** (Done: the office names were fixed on 2026-10-19 and 013a/013b are finished.) This supersedes the 011b entry below it: the re-crawl and all of processing are finished,
and **012 is done**, so there is a full chunked corpus on disk (49,392 chunks, see the "012 is
FINISHED" section above). Nothing is blocking 013 technically. Three things should be settled
before the 11-hour embedding run, because two of them are cheap now and expensive later.

**1. ✓ DONE 2026-10-19 — 31,619 of 49,392 chunks (64.0%) carried `TODO_VERIFY` as their office name.** The known-gaps
note above says "11 sites still have `TODO_VERIFY` office names. Fixing one costs a single
`metadata_run` re-run, seconds" — which is true but badly understates it. `documents.office_name`
is `NOT NULL CHECK (office_name <> '')` and **every citation shows the office to the user**, so
uploading as-is puts the literal string `TODO_VERIFY` in front of citizens on two thirds of the
corpus. Affected: `opmcm` 7,703 chunks, `donidcr` 4,669, `moha` 4,187, `dofe` 3,985, `ssf` 2,379,
`immigration` 2,366, `nepalpolice` 2,158, `ird` 1,918, `moest` 1,339, `ocr` 682, `dotm` 233. The
fix is to verify each site's two real office names against its crawled text (the way
`nepalpassport`'s were), put them in that site's `[metadata]` block, then re-run `metadata_run`
**and** `chunk_run` for those 11 sites — minutes in total, and **no re-embedding**, because the
chunk text does not change. Done after upload instead, it is a rewrite of 31,619 hosted rows.

**2. ✓ DECIDED 2026-10-19 — `office_name` is filled from `office_name_ne` (the Nepali name).** The developer chose it, and the evidence agrees independently: the Nepali name outnumbers the English one on every single site (`immigration` 193 records to 58, `ocr` 41 to 1). The English name is still carried on every chunk, so a later migration can add a column without re-tagging. The original framing was: `tags.json` carries both
`office_name_ne` and `office_name_en` because the column is a single `NOT NULL` text. 013 picks
which one fills it. The UI is bilingual, so consider whether the column should hold the Nepali name
with the English one added as a second column in a later migration, rather than discarding one.

**3. ✓ DONE 2026-10-19 — `bge-m3` was not on this machine; it is now downloaded and verified (1024 dims, unit norms, batch-vs-single identical). Measured throughput: 615 tokens/sec on this CPU, so the corpus's 20.57M tokens is ~9–12 h. Two revisions landed in the cache (4.3 GB, see "Office names" below), so pin a revision before embedding.** The original note was: The HF cache died with `D:`; only the tokenizer was
re-downloaded (2026-10-19, for 012's token counts). The model is ~2.2 GB and must be pulled before
anything can be embedded. `HF_HOME` is still absent from `.env` and `.env.example` — an outstanding
item since 003 — and `rag/embeddings._apply_hf_home()` must run before `huggingface_hub` is
imported or the cache lands in the default `C:` location anyway.

**What 013 must honour, carried forward from earlier steps:**
- **It cannot upload everything.** All 49,392 chunks would cost roughly 424 MB hosted against a
  500 MB cap and a 400 MB alert, and 015's trigram index (50–100 MB) would push it over. Select,
  using `chunks/index.json`'s per-site, per-`document_type` and per-language breakdowns.
  **`document_type` cannot carry the selection**: null on 99.4% of chunks, and measured on the
  other 16 sites only 31.0% of records even have a usable title, with title + decoded URL slug
  together reaching 28.9%. A likely-better basis is site plus title/slug class plus chunk size.
- **Drop the HNSW index, bulk load, then recreate it** (004: `migrate` will not recreate a dropped
  index, and building during inserts is slower and yields a worse graph). The statement and the
  `maintenance_work_mem` setting are in a comment in `001_initial_schema.sql`.
- **Build incremental embedding keyed by content hash** (003: "the real cost is re-embedding, not
  embedding"). 012's `content_hash` per chunk is the key; this is worth more than a GPU.
- **Decide whether to embed `embed_prefix`.** 012 records the title line per chunk but never puts
  it in `text`. Embedding it helps a chunk from the middle of a long document, but the choice is
  locked in by the 11-hour run, so make it deliberately and record it.
- Chunks must not be uploaded unclassified *as a rule we wrote in 004's comments* — with 99.4%
  null that rule now blocks almost everything, so it needs restating in terms of what is actually
  measurable, not quietly ignored.
- A re-crawl that changes a document's metadata (above all `crawl_date`) requires rewriting its
  chunks, or citations show a stale date (004's consistency rule).

**Done since this was last written: 011e, 011f, 011g, 012.** The learning notes index above is
missing 011e/011f/011g lines; 012's is there.


**Superseded — Recommended next (2026-10-15): 011b, the Phase 1 re-crawl.** (Done; the corpus was re-crawled and is on disk. Kept because its account of the drive failure is the record.)
This superseded every "next step"
below it, for a reason none of them anticipated: **the `D:` drive failed and `data/` is gone.**
The repo itself came back from GitHub intact at `09cb8cb`, but raw and processed data are
gitignored, so the whole Phase 1 corpus had to be crawled again. **012 (chunking) could not run** —
there was nothing on disk for it to consume. (Both are resolved: the corpus was re-crawled and
012 finished on 2026-10-19.) The earlier recommendations below assumed that corpus
existed; they are still correct about *what* to do, just not about *when*.

**Done since this was last written: 011d**, a parallel crawl runner, built because the re-crawl
made the old one-site-at-a-time approach too expensive to repeat. `scripts/run_crawls.py` runs
every site at once inside one wall-clock window, grouping sites that share a host so no server's
rate goes up. Measured during a real parallel run: every host stayed at or above the 2 s floor.
See [011d](learning/011d-parallel-crawl-runner.md).

**Also restored on 2026-10-15** (all local-only, none of it in git): `.venv`, `.env`, the Nepali
`tessdata`, the `immigration` + `election` CA intermediates — which were a listed 011b blocker and
are now **fetched and verified**, so both sites should crawl this time — plus `CLAUDE.md` and
`.claude/` recovered from old session transcripts. The Postgres `saral` database was on `C:` and
survived: `db.check_db` passes clean, 0 documents / 0 chunks.

**Superseded — Recommended next: 010b, metadata tagging.** It fills the columns step 004's schema requires and is
the last thing between us and chunking. Its sub-tasks and the one open decision (`office_name` is a
single `NOT NULL` column, but the office has an English and a Nepali name) are in the checklist above.

**Done since this was last written: 010a.** 010 was planned as one step and split: 010a is dedup,
010b is metadata tagging.

**010a emits a plan and never rewrites text**, the same contract as 008c's router. Per record it
decides which of three possible texts is authoritative (text layer, OCR, Preeti conversion), whether
the record owns the shared body or strips it, and whether it may be chunked at all. The site is a
Next.js app that embeds the whole FAQ in every `/process/` page's payload, so a page is ~70,000
characters of which ~658 are its own: 5,878,631 characters become 371,312, with the 549 shared blocks
surviving once on `/process/-12` and the other 78 carrier URLs recorded so no citation is lost.
Exact duplicates by whole-body hash: **0** — the duplication is at block level, not document level.

**The rule that came out of 010a's review, and it generalises.** Dedup is a decision about trust, not
about text. A hash is proof, so exact duplicates collapse automatically. A similarity score is only
evidence, so near-duplicates are reported for a human and never merged — merging two dated charters
could publish a superseded fee. And every automatic drop must **fail closed**: a record needs
*positive* evidence to be chunked (an explicit `usable` route, or a verified repair), because the
absence of a problem flag is not evidence. Review found two fail-open paths of the same shape: first
`choose_authoritative` never read 008c's routes, so a document declared damaged whose repair record
was missing fell through to its damaged text layer; then `build_plan` still hard-coded HTML as
`usable`. **A category-wide default like "this kind needs no route" is fail-open that nobody has
tested yet.** Put the check at the lookup rather than exempting a class in code.

**Severity rule worth reusing:** a missing input for the whole run stops it (exit 1, no plan written);
a gap in one record excludes that record loudly (exit 2, plan still written so a human can see what
was dropped). Exit codes are a contract for scripts: 0 clean, 1 could not run, 2 done but incomplete.

**What 012 must honour from `plan.json`** (the schema is in `processing/README.md`): skip
`include_in_chunking: false`; refuse to run if `counts.reasons` holds `ocr_missing`, `preeti_missing`
or `route_unknown`; and copy the owner's `url`, `duplicate_urls` **and** `shared_body_carrier_urls`
into chunk metadata, or 78 URLs vanish from citations. `authoritative_text` is meaningless when
`include_in_chunking` is false, so check that field first.

**THE CHARTER TASK FOR A HUMAN, and the only thing that settles it:** open the two
`नागरिक बडापत्र` PDFs (`_2b55d5bdcb.pdf` and `2083_5_17_1f414175c3.pdf`) side by side and decide
whether they are two different charters or one charter whose two OCR readings diverged. They score
Jaccard **0.278** on their OCR text, far below the 0.5 threshold, with 1,283 and 1,388 shingles — so
the 20-shingle floor is **not** the cause. Two OCR renderings of similar documents genuinely diverge,
which makes Jaccard-on-OCR-text a weak detector for exactly the case that motivated "report, never
collapse". The pair the plan *does* report at 0.5548 is the two `राहदानी नियमावली` (Passport
Regulations), not the charters.

**A limit to state plainly:** only **41 of 119** records are comparable for near-duplicates, so
"no near-duplicate pairs" does not mean "no near-duplicates". A short duplicate, such as a one-page
fee notice, is never reported. Dedup also cannot detect a changed fee inside two otherwise similar
documents; that stays 009b's human check.

**008e repaired transposed glyphs in the source, and the Preeti document is STILL quarantined.**
The earlier diagnosis in this file — "fix 008a's matra placement" — **was wrong and has been
withdrawn**. The converter maps correctly (`g]kfn` -> नेपाल, plus six other words tested). The real
cause is the PDF's text extraction emitting some Preeti glyphs transposed, with `]` one position too
far right; the same document holds both `g]kfn` and the scrambled `gk]`. The repair fires only where
the converted result is **provably illegal** Devanagari and leaves ambiguous cases alone: 8 words
fixed, `नपे ाल` now 0 occurrences against `नेपाल` x19. Misplaced-matra words 19 -> 11 (a floor);
15 illegal signs remain. **008b now reports `clean` and `safe_to_chunk` is still false**, because
`clean` means "no evidence found" and 11 mangled words remain. That is the system working.

**The open question that still blocks indexing the Preeti document.** Its output reads
`प्रमाणापत्र`, `विशेषा` and `कारणावश` — a spurious ा after ण and ष — which suggests `0f` should map
to ण and `if` to ष as **pairs**, exactly as `If` -> क्ष already does. The public Preeti charts
**conflict** on where ष sits (variously `i`, `s`, `k`), so this was NOT acted on; it needs checking
against the font's own glyphs, which is a few minutes' work with Preeti installed. The hypothesis and
its evidence are recorded in comments beside the two entries in `processing/preeti_map.py`. These
errors are legal Devanagari, so neither the repair nor 008b can see them — probably why the document
is untrustworthy despite `clean`. Settle this, re-run 008d, then have a human compare the text with
the PDF before chunking it.

**009b made fees usable the only safe way: as a cross-check worksheet, not an extractor.** Cropping
each table cell and OCR'ing it recovers the structure but **gets the money wrong** — OCR
systematically misreads ५ as २, and once turned `रु.२५,०००` into `रु.२२५,०००`. The 007b text layer is
the opposite: 008b's corruption wrecks its *letters* and leaves its *digits* intact. So every cell now
carries BOTH readings, every disagreement is flagged, and no code path prefers a source. Measured:
4,260 cells over 7 documents, 118 digit disagreements, **every document `safe_to_publish: false`** and
only **2 of 71 tables** with no disagreement at all (`d60f6327` p11 t7 and p12 t9) — and even those
are `verified: false`.

**THE FEE TASK FOR A HUMAN, and the only thing that unblocks quoting a fee:** open the digital
charter `aca3d4e4`'s **page-5 fee table** — structure reliable (0.0 `no_cell`), 6 digit disagreements
all in the fee columns, each with both readings — settle each against the source PDF, and put the
confirmed figures in hand-curated `content/` as CLAUDE.md requires for federal service pages. Until
that happens **no fee may reach an answer.** The one-liner that lists those six cells is in the 009b
learning note.

**A correction worth keeping, because the wrong version was published here.** The "letters cannot
change an amount" assumption behind 009b's first gate was the planner's and it was wrong:
`१५ दिन` vs `१५ महिना` (days vs months), `निःशुल्क` vs `शुल्क` (free vs chargeable) and
`पाँच सय` vs `सात सय` (500 vs 700 in words) all classified as "letters differ" and **passed the gate
as safe to publish**. Any disagreement now blocks it. Likewise, normalising digits had hidden
`१.५%` vs `१५%` (a factor of ten) and collapsed the range `१०-१५` into `१०१५`.

**Two lessons from this round, both from review finding real defects:**
- **A safety check must be asked of the repair's OUTPUT, not just its trigger.** Fuzzing found 008e's
  first version turning `प्रेास` into `पे्रास` — a different kind of invalid Devanagari — and counting
  it a success, because the acceptance test reused the trigger's narrow definition of "legal".
- **A test that cannot fail is worse than no test.** Two 008e tests asserted guards with fixtures that
  would have passed with the guard removed; 009b's "no chosen value" test was a deny-list that would
  have passed if someone added a `best` or `resolved` key. Exact key-set assertions replaced it.

**Known gaps left deliberately:** the OCR index is written only at the end of a run, so a crash leaves
orphan records that no index names while still claiming `supersedes_text_layer: true`; `2167b70c`'s six
tables are 50-60% `no_cell`, so their row/column coordinates are artefacts and their 21 digit
disagreements are probably mostly grid noise; and the cell comparison still cannot see currency marks,
units, brackets, punctuation outside digit runs, line breaks or word order.

**A cross-cutting normalisation constraint for step 015 (keyword search) and the query path:** 009
strips ZWNJ/ZWJ before NFC, but `extract_html.normalize_text` does NFC only and keeps them, so HTML
and OCR text can differ on a joiner. **User queries must be normalised exactly as the documents are**,
or exact and keyword matching will silently disagree. One shared normalisation function is the fix.

Also still open, inherited:
- The `०`–`९` vs `0`–`9` digit mixing in `नियमावली २०८१` (`208१`) needs a normalisation pass.
- 008a's per-line bar leaves genuine Preeti lines under 8 characters unconverted while the same `5`
  mid-line becomes द. Revisit when there is more Preeti evidence.
- 008a's and 008b's thresholds are each tuned on a **single** document or corpus. A second Preeti
  document, and any non-Nepali Devanagari (Phase 2, Madhesh), are the cheapest tests.

**CORRECTED, and kept here because the wrong version was written in this file:** after 008a I recorded a
lead that the wrong-Unicode problem "may be substantially a glyph-ORDER problem, not only a bad
`/ToUnicode` map", and advised testing a reorder pass before building a remap. **008b measured it and
that was wrong.** Ordering explains exactly **1 of 7** cases (`नपे ाल`). The other six are
*substitutions* — ि overwritten by a copy of the preceding consonant (`नियमावली`→`ननयमावली`,
`नागरिक`→`नागररक`, `पहिलो`→`पहहलो`, `अधिकारी`→`अधधकारी`) — and a substitution is
**not recoverable from the text**, because `ननयमावली` is a valid Devanagari string. The lesson: a
hypothesis that explains one vivid example is not thereby the general cause. Measuring it cost one
short script.


**Superseded, kept for the record — step 008 as originally scoped:** one step for "Preeti detection and
conversion". 007b's evidence split it into three (genuine Preeti / plausible-but-wrong Unicode / scans
with a junk layer), and it was done as 008a (complete), 008b and 008c.
**Superseded, kept for the record - step 007b as planned:** 16 PDFs + 1 `.docx` from the kept set, with `pdfplumber`
(developer's decision, 2026-10-12: MIT-licensed, exposes per-character **font names** that step 008
needs to detect Preeti, and tables for fee schedules; PyMuPDF rejected as AGPL for a public-facing
product). All four `.doc` files are skipped staff paperwork, so no legacy-`.doc` reader is needed.
Must record per-page text **and** font names, and flag gibberish rather than fixing it (008 fixes).

**Superseded, kept for the record — step 007 as originally scoped:** 006 is done, so extraction has a work list: 119 kept items
(112 service + 7 context) and 32 skipped, each with a reason. Two things 006 proved that 007 must honour:
**content lives in three places** on this site (the DOM, the Next.js flight payload, and PDFs on the
asset host), so a DOM-only extractor would silently lose the office contacts on `/concurrent-locations`;
and the seven legal pages carry no text of their own, so their citation URL and their content come from
different places.

<details>
<summary>Step 005c as planned, for the record (completed 2026-10-12)</summary>

**Step 005c, fetch the asset-subdomain documents — before step 006.** Looking *inside* the pages that
005b newly reached showed the authoritative text is not in any of them. All seven documents are PDFs
on `verification1.nepalpassport.gov.np`, which the exact-host rule skips, so the corpus currently
holds **no legal text at all**. The URLs are now known, so this is a small, defined step:

| document | PDF on `verification1.nepalpassport.gov.np/uploads/` |
| --- | --- |
| नागरिक बडापत्र (citizen charter) | `2083_5_17_1f414175c3.pdf` |
| राहदानी ऐन, २०७६ | `_d584ecb991.pdf` |
| राहदानी नियमावली, २०७७ | `_3d4c0b22b2.pdf` |
| राहदानी कार्यविधि, २०७८ | `_9e7df32bc2.pdf` |
| राहदानी नियमावली, २०८१ | `2081_aa9800b22d.pdf` |
| राहदानी निर्देशिका (पहिलो संशोधन), २०७१ | `Passport_Directives_First_Amendment_2071_a80a08a7fd.pdf` |
| डिजिटल नागरिक बडापत्र | `_2b55d5bdcb.pdf` |

Scope: extract `<iframe src>` and linked files, fetch them from the asset subdomain under **its own**
robots.txt check and delay (do not weaken the exact-host rule for HTML pages), and record them with
the referring page's `title_hint`. Then step 006.
</details>

**Then step 006, page filtering** (keep service info, skip news/galleries/tenders). Unblocked by 005b:
every Nepali page carries a `title_hint`, so the rules can be title/content-based rather than
slug-based — which matters because 45 of 86 `/process/` slugs are bare numbers. Most of `/process/`
turns out to be a **FAQ where the title is the question**: good for retrieval, but it means heavy
near-duplicate content (step 010) and large pages to chunk (step 012).

**Carry forward, do not forget:**
- **Anchor-derived titles can be noisy.** `/blogs/PrivacyPolicy` picked up
  "Privacy PolicySun Apr 20 2025 | Depa..." from concatenated card text. Payload titles are curated;
  anchor titles are best-effort.
- **The charter PDF is the step 008 test case:** born-digital (`%PDF-1.5`, 688,766 bytes, producer
  "Microsoft Word 2013") but **84 `/Font` references against only 4 `/ToUnicode` maps**, the classic
  signature of text that extracts as gibberish. No OCR needed; Preeti/legacy-font conversion is.

## Findings from step 008b (wrong-Unicode detection, measured 2026-10-12)
Detector + CLI in `processing/unicode_damage.py` / `unicode_damage_run.py`, sidecar at
`data/processed/<host>/<run>/quality/unicode_damage.json` keyed by `body_sha256`. 42 tests; full suite
416 passed / 1 skipped. **Detects only — it never repairs, and cannot return text.**
- **THE HEADLINE: 9 of the 12 documents with usable text are damaged (75%).** 17 documents total:
  3 clean, 5 `insufficient_text` (no text layer), 4 `partial`, 5 `severe`. The only clean three are
  `Important information on ePassports`, `Documents required for Official/service/Diplomatic Passports`
  and `सङ्गठनात्मक चित्रपट` — **peripheral info sheets. Not one Act, Rule, Procedure or charter.**
- **Why repair is impossible from the text.** 6 of 7 measured corruptions are *substitutions*, not
  reordering: ि (U+093F) is overwritten by a copy of the preceding consonant. `ननयमावली` is a
  perfectly valid Devanagari string, so nothing in the text distinguishes it from a document that
  genuinely reads that. Repair would be guessing; 009 repairs by going back to the source (OCR).
- **The ि/े ratio is a strong corruption statistic and beats 007b's detector.** Both are common vowel
  signs, so healthy Nepali keeps them comparable. Measured: healthy 1.0–2.4, damaged 0.08–0.42 — about
  an order of magnitude apart. Threshold 0.6, with a 500-Devanagari-char floor. It catches **two
  documents `suspect_encoding` missed**: Passport Brochure (0.12) and `नियमावली २०७७` (0.42).
- **But the ratio provably misses PARTIAL damage, and that nearly fooled the planner.** Charter
  `2083_5_17` scores a healthy **1.07** and reads `नागररक` 25 times. The planner's brief asserted 5
  healthy documents on ratio evidence; only 3 are. Two charters (1.07) and `कार्यविधि २०७८` (1.13)
  are damaged — `नागररक` ×46 in कार्यविधि alone. **The lexicon, the signal the planner nearly treated
  as secondary, is what caught them.** When one signal passes and another fails, the failing one is the
  information.
- **Three signals of deliberately different strength, all returned as evidence:** the ि/े ratio (bulk,
  misses partial damage); `known_bad_forms`, 8 corruption forms **observed in our own corpus**, each
  commented with its source document (precise, but only knows what it has seen); and
  `doubled_consonants_per_1000`, measured at 12–30 across **both** healthy and damaged documents, so it
  **does not separate them** and never decides — reported anyway, because a measured-and-rejected signal
  is worth recording.
- **`KNOWN_BAD_FORMS` is a `tuple`, not a `dict`.** It began as wrong→intended mapping, which is a
  ready-made repair table a later step could `str.replace` with — exactly the guessing this step
  refuses. Intended spellings now live in comments. A structure that cannot be misused beats a
  convention saying do not misuse it.
- **The zero-`े` trap.** 500+ Devanagari chars with no `े` at all left the ratio undefined and fell
  through to **`clean`**. Implausible for real Nepali prose, so the absence is itself evidence; now
  `partial` with reason `no_e_matra_to_compare`. A missing-data path had quietly become the unsafe answer.
- **False positives are the expensive direction and are bounded.** A wrong flag quarantines real
  government content, so `severe` is documented to mean **"needs OCR verification", not "discard"** —
  the cost is one OCR pass. Independent check over ~120 healthy HTML records: **0 lexicon hits, 0 ratio
  fires**, ratios 1.35–2.4. `MIN_E_MATRA_FOR_SEVERE = 15` stops a document near the floor being
  quarantined on counting noise. Boundary verified: ratio exactly 0.60 does **not** fire.
- **Sidecar, not mutation.** Re-running extraction would wipe fields added to its records, so the verdict
  lives beside them and joins on `body_sha256` (the content hash CLAUDE.md already requires). Writes are
  idempotent — sorted keys, no timestamps, temp-file + `os.replace`; SHA-256 identical across three runs,
  and 007b's records verified untouched by mtime.
- **Consumer contract for 010/012/013:** the verdict describes the **text layer** of a hash, not the
  document. Today `severe` and `partial` both mean "do not chunk this text layer". Once 009 writes OCR
  text for the same hash, the chunker must prefer the repaired record or a fixed document stays
  quarantined forever.
- `tables` are deliberately **not** scanned separately: 007b established `tables_included_in_text: true`,
  so the page text already contains the cells and a second scan would double-count. Recorded so nobody
  "fixes" it later.
- **Stated limits:** the lexicon only knows its 8 forms; thresholds are calibrated on **Nepali only**
  (Hindi/Maithili/Bhojpuri differ, Phase 2 brings Madhesh, unmeasured); a long list of proper nouns might
  score under 0.6 while being fine (untested). CLI closes with **"no flag means 'no evidence found',
  NOT 'verified clean'"**, pinned by a test.

## Findings from step 008a (Preeti conversion, measured 2026-10-12)
Converter + detector as pure functions in `processing/legacy_text.py`, table in `processing/preeti_map.py`.
30 tests; full suite 374 passed / 1 skipped. Verified against the one genuinely-Preeti document,
`Passport_Directives_First_Amendment_2071` (4 pages, 4,505 chars, font `EYMCQG+Preeti`).
- **Ground truth came from a different source than the code**, which is the only reason this step was
  verifiable: the crawled `title_hint` gives the government's own title, so
  `/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!` has a known answer,
  `राहदानी (पहिलो संशोधन) निर्देशिका, २०७१`.
- **Four review rounds, each finding a smaller instance of ONE defect class: invisible wrong Devanagari.**
  1. `km` is a two-key sequence for फ; mapping `k` and `m` separately gave `दपफा` where the law says दफा.
     Proved by four real words: `bkmf`→दफा, `pkbkmf`→उपदफा, `kmf/fd`→फाराम, `dflkmssf]`→माफिकको.
     `æ`/`Æ` turned out to be Preeti's `“`/`”`, found only because they surfaced in the unmapped report.
  2. **Deciding per document while converting per character.** English inside a Preeti page was rewritten:
     `www.dop.gov.np` → `धधध।मयउ।नयख।लउ`, and because every English letter is in the table, **none of it
     appeared in `unmapped`**. Fixed with three gates (document → line → token).
  3. **The per-line bar measured the wrong thing.** One `|`, `;` or `[` cleared the 1% signature share, so
     `Home | About | Contact | Sitemap` converted wholesale and `Version 3.0 [draft]` converted with an
     **empty** `unmapped`. Fixed with an English-line veto built on a measured asymmetry: Preeti tokens are
     poor in Latin vowels (`gfd` 0.00, `bkmf` 0.00, `lgb]{lzsf` 0.00) because Preeti's vowel signs are
     `f l ] '`, while English is vowel-rich (`Home` 0.50, `Contact` 0.29).
  4. **`str.isalpha()` is False for `-`, `'` and digits**, so hyphen-glued English counted as *not* English
     and slipped under the veto: `Non-Resident Nepali; Pre-approved Re-issue` converted with an empty
     `unmapped`, and `Form-7` is ordinary government English. Fixed by splitting on internal `-`/`'`.
- **`unmapped` can only report keys we chose not to map — never keys we mapped wrongly.** It is a safety
  net, not a correctness measure. Unconfirmed keys (`1 2 4 Q >`, backtick) stay unconverted and counted:
  a visible hole can be found later, invented Devanagari in a quoted law cannot.
- **Over-widening a review aid destroys it.** `ambiguous_digit_tokens` widened to "any token containing a
  digit" went from 9 precise entries to 72, of which 63 were ordinary Preeti words that use a digit key
  (प्रमाणपत्र is typed `k|df0fkq`). Split into a narrow, checkable `ambiguous_digit_tokens`
  (`['5' ×8, '/2']`) and a bulk-signal-only `digit_bearing_tokens`.
- **Final numbers on the real document:** 74 lines, 5 skipped (4 bare numerals that are probably Word list
  markers, 1 genuine short Preeti line), `skipped_tokens` empty, `unmapped` 7 distinct chars in 4,505,
  दफा ×5, फाराम ×2, 8 standalone द, busiest line's `english_like_share` 0.25 against a 0.5 threshold.
- **Stated limits, deliberately not polished away** (all in the module docstring too): thresholds tuned on
  **one** document; an English word on an otherwise-Preeti line (`Tel`) is still converted unflagged;
  common pure-letter Preeti words (`ljefu`, `ePsf`, `dfly`) can trip the veto and leave real Preeti
  unconverted (fails safe, appears in `skipped_lines`); genuine Preeti lines under 8 chars are never
  converted; an empty `skipped_lines` does **not** mean nothing was wrong, since a document-level veto
  signals only via `converted: False`; `assume_preeti=True` is **not idempotent**
  (`-!_` → `(१)` → `९१०`) and must never be applied to the converter's own output.
- `_SUBSET_PREFIX_RE` promoted to a public `strip_subset_prefix()` in `extract_docs.py`, so 008a need not
  import a private name. Pure refactor, both call sites, `tests/test_doc_extraction.py` still green.
- Chore noticed, not this step's business: `ruff format --check` fails on **18 pre-existing files**
  (including a Python block inside learning note 007a). Worth one sweep as its own `chore:` commit.

## Findings from step 007b (document extraction, measured 2026-10-12)
Extracted the 17 kept documents (16 PDFs + 1 `.docx`) with `pdfplumber==0.11.10`,
`pdfminer.six==20260107`, `python-docx==1.2.0`. Per-page text, **font names**, structural tables and
script counts. Evidence only: nothing is converted, OCR'd or filtered (NFC normalisation aside).
- **Three encoding states, not one - this reshapes 008 and 009:**
  1. **Genuine Preeti:** `निर्देशिका २०७१` -> `/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!`, font
     `EYMCQG+Preeti`, 1,714 chars.
  2. **Plausible-but-wrong Unicode:** charter `2083_5_17` -> `नपे ाल`, `नागररक`, `सेिाहरू`, `अधधकारी`.
     7,633 Devanagari chars in `ABCDEE+Kalimati` / `ABCDEE+Nirmala UI`. Every automated check passes.
  3. **Scan + junk text layer:** **`राहदानी ऐन, २०७६` - the Act itself** - 16 pages, 2-4 images per
     page, Helvetica only, **zero Devanagari chars**, text reads `ilqrf,ffirfirRrfr`. Page 1 was
     rendered during verification: a scanned Nepal Rajpatra title page. `Sample of Application for
     Enlistment` has the same signature. **A Preeti converter does nothing for these.**
- **A font WITH a valid `/ToUnicode` map still produced wrong text.** The "100% of chars in map-less
  fonts" reading holds only by font *name*: each name in that PDF covers two objects, one mapped and one
  not, and charter 2083's page 1 uses a **mapped** Kalimati object and still extracts `नपे ाल`. So a
  wrong or mis-ordered map does the same damage as a missing one, and font metadata is evidence, not
  proof. New `font_resources.mixed_map_font_names` lists the double-mapped names for 008 to inspect.
- **`suspect_encoding` flagged 7 documents, and its floor is stated in code and config.** Known misses:
  the **Passport Brochure is damaged at 7.8%** (`ऄन्तरावविय`) - below the ~8% floor, and the CLI prints
  `partial map loss 7.8% (1184/15102 Devanagari chars), not flagged`; the **6-page charter** reads
  `नागररक` with no map-less chars by name; **`नियमावली २०७७`** reads `ननयमावली` from a wrong map; the
  **Enlistment sample** is a scan whose Latin title defeats the title signal; and wrong text from a
  mapped font is invisible by construction. The CLI therefore closes with **"no flag means 'no evidence
  found', NOT 'verified clean'"**.
- **99 tables across 9 documents, and not all are tables.** The MRP form's 3 sit on a page with **no
  text layer at all** (ruled boxes) and the Brochure's first is a layout box with prose in cells. Each
  table now carries `n_rows`, `n_cols`, `non_empty_share` and `bbox` so 012 need not re-derive them.
- **Every record carries `tables_included_in_text: true`** - `extract_text()` already contains the table
  cells, so **step 012 must embed the text OR the rows, never both**, or a fee schedule lands twice.
- **1 page of 16 PDFs has no text layer** (MRP offline application form) -> 009.
- `राहदानी नियमावली २०८१` mixes ASCII and Devanagari digits in one string (`208१`): digit
  normalisation has real work to do.
- **Two extractors, one output directory, each deleting only its own records.** 007a's old
  "delete any unrecognised 64-hex file" sweep would have wiped all 17 document records; each CLI now
  keeps its own index and the order is write -> delete stale -> `os.replace` the index, so a crash at
  any point is recoverable. Pinned by tests in both directions.
- Tests: 332 passed, 1 skipped; ruff clean. Test PDFs are built byte by byte in the tests, so no
  government file is committed. Quirk: without a `/FontDescriptor`, pdfminer names a font "unknown".

## Findings from step 007a (HTML extraction, measured 2026-10-12)
Extracted the 102 kept HTML pages of run `2026-10-12T032237Z` into
`data/processed/<domain>/<run>/text/` (per-page JSON + `index.jsonl` + `shared_blocks.json`), each
segment tagged `dom` or `payload`. Idempotent, reconciled with an explicit `raise`, writes before
deleting stale files, and refuses to run if the output path resolves inside the raw run directory.
- **A text filter was silently deleting the passport fees.** The first `is_human_text` gate, meant to
  separate payload prose from CSS and SVG noise, rejected **every** high-value string the reviewer
  tested: `रु १०००`, `रु. ५,०००`, `३५ दिन`, `कार्यालय समय: १०:०० - ५:००`, `२०८१/०५/१२`, `Rs 100`,
  `NPR 5000`, `Fee: 1,000`, `10:00 AM`, `Kathmandu`. **Root cause:** `str.isalpha()` is False for
  Devanagari **digits** (category Nd) and for **combining vowel signs** (Mn/Mc), so Nepali text failed a
  0.5 letter-ratio gate - and a fee is mostly digits, so it failed even in ASCII. Bare `1130` was kept
  while `१०००` was not. **Measured loss:** 39 distinct lines, 509 chars, across 80 pages - including the
  real fee lines `पृष्ठको लागि रु. १२,००० ।-` and `रु. २०,०००।-` (79 pages each), the `३४`/`६६` page
  counts, and `/concurrent-locations`'s `Tel: +968 24696883`, `Phone : +977-01-6614437 (C.D.O.)` and
  `P.O.Box 517, PC 116`. **Fixed and verified**: those fee lines are now in 79 records. Nothing crashed
  and no test failed - only reading the output caught it. **Lesson: a prose filter's tests must be built
  from the corpus's most valuable strings, because silent drops never surface as errors.**
- **Chrome removal is a threshold read off a measured gap.** Document-frequency histogram: ~1,514 blocks
  on 0-10% of pages, **549 blocks on ~64%** (the entire FAQ), 1 block at 88%, ~114 blocks on 90-100%
  (the real chrome). Nothing between 0.65 and 0.88. `chrome_df_share = 0.75` sits in that gap;
  **0.5 would have deleted the whole FAQ** (median surviving text 105 chars, two pages at zero).
  Guard: `run()` raises `ExtractionError` if any block comes within `df_gap_margin = 0.05` of the
  threshold, so a drift to ~0.70 fails loudly *before* anything is deleted, plus a chrome-block count
  check (114, +/-10%).
- **98.4% of extracted text is shared** - 5,519,177 of 5,607,784 chars. All 79 `/process/` pages embed
  the entire FAQ verbatim (~69,900 chars), so each page's own contribution is a median of **650 chars**.
  **Consequence: dedup (010) is now a prerequisite for chunking (012), not an optimisation** - otherwise
  we embed the same FAQ 79 times and step 016 cites an arbitrary one of 79 URLs. The shared set is
  persisted to `shared_blocks.json` (549 blocks, hash + page share + text) so 010 need not recompute it.
- **Payload extraction earns its place on exactly one page.** `/concurrent-locations` yields 12,276
  chars with **zero DOM segments**: its office phone numbers exist only in the flight payload.
- **8 shell pages, not 7:** the seven legal pages plus `/ne/pages/Organizational-structure`, each
  recording a `document_url` on the asset host and flagged `text_in_document`.
- **7 pages are genuinely empty on the government site**, flagged `short_text` at 18 chars - their text
  is "No contents found." Verified from the stored bytes, not assumed.
- **Flight-stream details beyond 005b:** `T<hex length>` rows carry raw HTML by byte length,
  `dangerouslySetInnerHTML.__html` strings carry rich text, and **chunks are split mid-string across
  `push()` calls**, so all chunks must be joined before parsing or text is lost.
- **Provenance has an honest limit:** `to_segments` merges consecutive same-source blocks and emits DOM
  before payload, so a page has **at most two segments**. "Per segment" means per source; citations in
  016 must not claim finer position than that.
- Tests: 304 passed, 1 skipped (opt-in real-model test); ruff clean. No new dependency.

## Findings from step 006 (page filtering, measured 2026-10-12)
Classified all 151 rows of run `2026-10-12T032237Z`: **112 `keep_service`, 7 `keep_context`, 32 `skip`**,
every row with a reason code. Output is `data/processed/<domain>/<run>/classification.jsonl`, which is
**metadata, not deletion** - `data/raw/` is never touched, so a wrong rule is reversible. Byte-identical
across two runs (same SHA-256), and the record count is asserted against the manifest.
- **Three classes, not a boolean** (developer's decision, 2026-10-12): `keep_service` answers a citizen's
  question; `keep_context` is department background, **capped at 10% of kept items** (currently 7 of 119,
  5.9%, so the cap has never bitten); `skip` carries the reason why.
- **The rule that saved the legal corpus:** a page with almost no text but an **embedded document** is
  `keep_service` / `shell_with_document`, and that check runs *before* any text threshold. Seven pages -
  both charters and five legal texts - are exactly that shape, so the obvious "too little text -> skip"
  rule would have deleted every law we have. Pinned by a regression test.
- **Content lives in three places** (DOM, flight payload, PDF), and the filter must count payload text:
  `/concurrent-locations` has **917 DOM chars - below the 960 chrome baseline** - yet 66,776 payload chars
  holding real office phone numbers, so its keep rests *entirely* on the payload signal. By contrast
  `/pages/district_list` and `/pages/mission_list` have chrome-only payloads: **measurably empty**, their
  data fetched client-side by JS we do not have. **TODO: find that data API** (step 011 or later).
- **Thresholds are narrow and per-site.** Chrome baselines are ~960 DOM / ~24,300 payload chars; the
  margins are +200 DOM / +3,000 payload. The largest *empty* page is +41 DOM / +2,202 payload; the
  smallest *real* page is +716 DOM. Calibrated on one site of fifteen, and the configured chrome (960)
  is *above* the observed minimum (917), so it is an estimate, not a measured floor. Rules and baselines
  live in `processing/site_rules.toml`; an unconfigured site is a hard error, never a default.
- **`broken_source_link` is not a standalone signal.** `verification1.nepalpassport.gov.npundefined/`
  appears in the `og:image` of **14** pages, including ones with real content and the legal pages, so it
  only counts when the page is *also* empty. A naive rule there would have skipped the Acts. The two
  pages it does skip are `/pages/np-public-holidays-2082` and `/pages/Self-publishing`, whose documents
  the government site links with a literal `undefined`.
- **5 of the 22 documents are staff property-declaration forms** ("ka.sa.mu", "Property Details") -
  government HR paperwork, not citizen services - skipped by the developer's decision.
- **Ground truth: `eval/filter_labels.jsonl`**, 151 hand-authored labels with reasons. Agreement is
  **151/151, precision and recall 1.000 on all three classes - but this is in-sample, not held-out**:
  the labels were authored from the same run, and the config was chosen with the labels visible. It
  measures that the rules encode the stated criteria, not that they generalise. The honest test is site
  two (step 011).
- Tests: 206 passed, 1 skipped (opt-in real-model test); ruff clean.

## Findings from step 005c (asset documents, measured 2026-10-12)
Run `2026-10-12T032237Z`, finished naturally in **297 s**: 151 items, 167 requests, 151x200, 12x307,
2x404, two 502s recovered by the retry policy, max depth 5, 3745 duplicate URLs filtered.
**129 HTML pages + 22 documents** on `verification1.nepalpassport.gov.np`: 16 PDFs, 4 `.doc`, 2 `.docx`,
11.6 MB of PDFs.
- **The corpus finally holds the law.** All seven embedded documents are stored **byte-identical to their
  recon `Content-Length`**: 688,766 (नागरिक बडापत्र), 387,216 (राहदानी ऐन, २०७६), 585,626 (राहदानी
  नियमावली, २०७७), 168,345 (राहदानी कार्यविधि, २०७८), 629,046 (राहदानी नियमावली, २०८१), 56,195
  (राहदानी निर्देशिका (पहिलो संशोधन), २०७१), 198,903 (डिजिटल नागरिक बडापत्र).
- **`robotstxt/request_count: 2`, both 200.** The new host's robots.txt was fetched and obeyed, not
  assumed. It returns 124 bytes of Strapi default with **every rule commented out**: no rules, and no
  `Crawl-delay`, so the asset host runs on its own 2 s slot.
- **15 documents we did not know existed.** An MRP offline application form (2.83 MB), a **second
  Regulations file** titled राहदानी नियमावली, २०७७-१ (1.92 MB), a sample application for enlistment, a
  passport brochure, a proactive-disclosure document, a district verification sample, information on
  the online form, the ISO 3166 country-code list, and a `.docx` titled "Documents required for
  Official, service and Diplomatic Passport". Forms and required-document lists are Phase 1 material.
- **Defect found by looking at what landed on disk: 6 of 22 documents were stored as `.bin`.**
  `_EXTENSIONS` had no entry for `application/msword` or the Office XML types, so `extension_for()`
  fell through to its deliberate `.bin` fallback - including that high-value `.docx`. Bytes and
  `content_type` were intact, but step 007 selects by extension and would have skipped them. Fixed by
  adding `.doc`, `.docx`, `.xls`, `.xlsx` to `_EXTENSIONS` **and** to `_NON_HTML_SUFFIXES` (a `.doc` URL
  answered with HTML is the same soft-200 case this site already produces for `robots.txt`). The
  already-stored `.bin` files were **not** renamed: raw data is never modified, and the next crawl
  stores them correctly. **Lesson: a fallback that never raises is a fallback that hides things.**
- **The documents-only gate was traced, not assumed.** An asset-host URL is requested only when its
  path ends in a document extension; HTML on that host is never fetched; and a response *from* that
  host yields no outgoing requests at all. Verified against query strings, uppercase extensions,
  `/x.pdf/../page`, trailing slashes, non-asset subdomains, redirects and soft-200s.
- **`discovered_language` is still only a menu claim:** most documents carry `en` because they were
  found through the English downloads listing, while the files themselves are Nepali.
- **A `title_hint` is a label, not an identifier:** two different PDFs ended up labelled नागरिक बडापत्र,
  because a listing page's anchor text reused the label.
- Readable-named copies of all 22 documents were generated into `data/preview/` (gitignored, copies
  only) for manual browsing; `data/raw/` remains the record.
- Tests: 173 passed, 1 skipped (opt-in real-model test); ruff clean.

## Findings from step 005b (discovery, measured 2026-10-12)
Run `2026-10-12T030451Z`, previous full run in brackets. Finished naturally in **292 s** [197 s]:
**129 items** [97], 143 requests, 128x200 (one is robots.txt), 12x307, 2x404, one 502 recovered by the
retry policy, max depth 5, 3723 duplicate URLs filtered [743], 0 duplicate bodies, 40.7 MB stored.
Discovery split: payload 36, anchor 91, seed 2. Language hint: ne 103, en 24, none 2.
- **The flight payload works, and no browser was needed.** All five high-value documents are now in
  the corpus in both languages: citizen charter, Passport Act 2076, Regulations 2077, Procedure 2078,
  Regulations 2081, Directives 2071. **32 newly reached URLs**; English pages went **1 -> 25**.
- **Titles: 86 of 86 `/process/` pages** now carry a `title_hint`, and 125 of 127 responses of 200.
  The two exceptions are `/` and `/en` - the seeds, which nothing links to, so that is correct.
- **`/en/<path>` construction would have been wrong** (the original queued plan). English pages have
  their own slugs: `/pages/PassportAct2076-en`, `/pages/en-passport-regulations-2081`, `/pages/page-5`
  for "Download". English is *discovered* from the `/en` seed's own payload, never constructed.
- **5 of the 12 redirects left no trace.** `/ne/<path>` 307-redirects to `/<path>`; 7 produced manifest
  rows, but 5 landed on an already-fetched URL, so Scrapy's dupefilter dropped the redirected request.
  `/ne/downloads` appears **nowhere** in the manifest although we hold its content under `/downloads`.
  **Consequence for step 016:** a URL a citizen typed can be absent from our records while the page is
  in the corpus. Revisit when crawl status moves into the DB (step 011).
- **`discovered_language` is a menu claim, not a body claim - and the run proves it.** The `/downloads`
  row carries `en` because the English menu reached it first, while the page itself serves Nepali.
  The body's real language is decided later, in `processing/`.
- **The two 404s are the government site's own broken links**, unchanged from the last run: an `href`
  with a stray Devanagari virama, and `info@nepalpassport.gov.np` written as a relative link.
- Tests: 159 passed, 1 skipped (opt-in real-model test); ruff clean.

## Findings from the first full crawl (nepalpassport.gov.np, 2026-10-10)
Ran uncapped (`-s DEPTH_LIMIT=0`) and **finished naturally in 197 s**: 97 pages, 6.9 MB **on the wire**
(the files on disk measure 38.7 MB: we store decompressed bodies, and the 2026-10-12 run measured the
factor exactly - 7.3 MB wire vs 40.8 MB decoded, 5.6x. Plan HDD space from the disk figure), 95x200,
2x404, max depth 5, 743 duplicate URLs filtered, 0 duplicates stored, 0 soft-200s, 0 errors.
Sections: `/process` 88, `/pages` 3, homepage 2, then `/gallery`, `/suggestion-form`,
`/online-payment`, `/concurrent-locations` (1 each). All `text/html` - not one PDF.
**"0 errors" hid five real problems** (the first, third and fourth were fixed by step 005b)**:**
- ~~**15 high-value pages were never fetched.**~~ Fixed in 005b. The nav items for नागरिक बडापत्र (citizen charter),
  ऐन र नियमहरू (acts and rules) and हाम्रो बारे are Radix dropdown triggers and a bare
  `<div role="button">` with **no `href`**, so link-following cannot see them. Their URLs **are** in the
  embedded Next.js flight payload: `/pages/CitizenCharter`, `/pages/PassportAct2076`,
  `/pages/PassportRegulations20771`, `/pages/PassportProcedure2078`, `/pages/passport-regulations-2081`,
  `/pages/passport-directives-2071-ne`, `/pages/np-public-holidays-2082` and others. Two verified by
  hand: HTTP 200, ~54 KB. **A browser is not needed** - only a second extraction source.
- **The citizen charter's content is not on its page.** It is a 7-page PDF in an `<iframe>`, served from
  a third subdomain, `verification1.nepalpassport.gov.np`, which the exact-host rule skips. Structure
  measured: `%PDF-1.5`, 688,766 bytes, producer "Microsoft Word 2013", so born-digital - **no OCR
  needed**. But **84 `/Font` references against only 4 `/ToUnicode` maps**, the classic signature of
  fonts that extract as gibberish. **This document is the test case for step 008 (Preeti/legacy fonts).**
- ~~**Nothing on a page states what the page is.**~~ Title hints added in 005b. 45 of 86 `/process/` slugs are bare numbers (`-6`,
  `-44`); every page carries the identical `<title>` "Department of Passports"; there are **no `<h1>`-`<h6>`
  tags at all** (Tailwind `div`s). The meaning exists only in the **referring page's anchor text** -
  e.g. `/process/-41` is "राहदानीका लागि लाग्ने दस्तुर" (passport fees). Consequences: step 006 cannot
  filter Nepali pages by URL, step 012 cannot chunk on headings, and step 016 would otherwise cite 86
  different pages all titled "Department of Passports".
- ~~**English is unreachable by link-following.**~~ Discovered from the `/en` payload in 005b (25 pages). The `/en` page's own internal links are all bare paths,
  which now correctly serve Nepali, so the crawl came out 96 `ne` / 1 `en`. English needs deliberately
  constructed `/en/<path>` URLs. This and the cookie bug are the same root cause: the site holds the
  language in a cookie, not in the URL.
- **Two genuine 404s are broken links on the government site**: an `href` containing a stray Devanagari
  virama, and `info@nepalpassport.gov.np` written as a relative link instead of `mailto:`.
- **Independent check on the target list:** the passport homepage links straight to `mofa`, `moha`,
  `nepalconsular`, `immigration`, `dofe` and `donidcr` - 6 of our 15 Phase 1 sites.

## Findings from step 005 (crawler, measured 2026-10-10)
Full site list, per-domain recon and shared rules live in [crawl-targets.md](crawl-targets.md).
The Phase 1 set is the **15 sites** in its Tier 1 and Tier 2 (developer's decision, 2026-10-10).
- **The first spider works end to end.** A capped run of `nepalpassport.gov.np` with TLS verification on:
  10 responses of status 200, 7 redirects, 9 items, 9 html files, 9 sidecars, one manifest line each,
  no leftover `.part` files, zero errors. 127 tests pass (38 in `tests/test_crawler_storage.py`).
- **Five real defects, none visible to the unit tests - every one came from running it:**
  1. **Scrapy ignores robots.txt `Crawl-delay`**, which 8 of the 15 sites declare as 10 s. Fixed with a
     per-domain `CRAWL_DELAYS` map; `ROBOTSTXT_OBEY` enforces Allow/Disallow only.
  2. **`DOWNLOAD_DELAY_JITTER` defaults to 0.5**, randomising every delay by +/-50%, so our 2 s floor
     could become 1 s. Set to 0. (`RANDOMIZE_DOWNLOAD_DELAY` is deprecated in 2.19 - do not use it.)
  3. **The original URL was lost on every redirect.** 14 of 34 responses were 307s, yet all 18 stored
     rows had `url == final_url`, because after a redirect `response.request` *is* the redirected
     request. Now read from `response.meta["redirect_urls"][0]`: 7 of 9 rows in the latest run carry a
     different original URL. **Citations in step 016 depend on this.**
  4. **Scrapy does not verify TLS certificates** (`DOWNLOAD_VERIFY_CERTIFICATES` defaults to `False`).
     Proved by fetching `immigration.gov.np` with HTTP 200 although `openssl` rejects its chain. We
     store what we fetch and later cite it as official, so this is the project's worst failure mode.
  5. **Turning verification on broke every site**, including ones with valid certificates: Twisted
     verifies through OpenSSL, whose Windows trust paths do not exist. `SSL_CERT_FILE` now points at
     the `certifi` bundle, and **`certifi` is a pinned direct dependency**. Two libraries on one
     machine can disagree about whether a site is trustworthy.
- **We fail closed on robots.txt.** Scrapy treats a *failed* robots.txt download as "no rules" and
  proceeds (`_robots_error` sets the parser to `None`). `crawler/middlewares.py` blocks the host
  instead. Verified live on `immigration.gov.np`: robots fetch failed 4 times, host blocked,
  `IgnoreRequest`, `parse()` never ran.
- **"Byte-for-byte" means the decoded body.** `HttpCompressionMiddleware` decompresses before we see it
  and then deletes the `Content-Encoding` header, which is why a first attempt recorded `null` on all 19
  rows while every response had been gzipped. A middleware at order 595 captures it first.
- **`allowed_domains` matches subdomains**, so the spider wandered into `online.` and `emrtds.`
  `nepalpassport.gov.np` - separate applications with their own robots.txt. Now the exact host only.
- **Deferred deliberately:** crawl status in the DB -> step 011 (`manifest.jsonl` is the record until
  then); the two missing intermediate certificates for `immigration.gov.np` and `election.gov.np`;
  `nepal.gov.np` needs a browser (31 characters of visible text without JavaScript).
- **Reshapes step 006:** IRD's `sitemap-pages.xml` lists only **9** static pages while its
  `sitemap-news.xml` is paginated across **5**. The document that states a fee or procedure is usually
  a dated notice or circular in the news stream, often a PDF. So "skip news" must mean skip
  news-as-news while keeping notices that define a service, a fee or a required document.
- **Outstanding:** `.env` needs `CRAWLER_CONTACT=<address>` (the crawler refuses to start without it,
  on purpose) and `.env.example` needs `CRAWLER_CONTACT=`, `SARAL_RAW_DIR=` and `HF_HOME=`.

## Findings from step 004 (database, measured 2026-10-10)
- PostgreSQL 17.11 + **pgvector 0.8.6** working locally. `halfvec(1024)`, the `<=>`/`<#>` operators and an **HNSW index on `halfvec_cosine_ops`** all verified by round trip, not just by version string.
- **`to_tsvector('simple', ...)` tokenizes Nepali correctly** - measured: `'नागरिकता':3 'नेपाल':1 'सरकारको':2 'सेवा':4`, combining marks intact. CLAUDE.md's `simple`-config assumption is now evidence, not hope.
- **Applied migrations are immutable**: `db/migrate.py` stores a SHA-256 per file (CRLF-normalized) and refuses to run if an applied one changed, so local / fresh-clone / hosted databases cannot silently diverge. Verified by tampering with the file.
- **`check_db` reports per-index sizes** and WARNs at 400 MB (exit 0) / FAILs at 500 MB (exit 1). The 400 MB budget is for the hosted chunks-only DB; the local one holds full documents and may legitimately exceed it.
- **Deferred deliberately, do not forget:**
  - **Trigram index on `chunks.text` -> step 015 (hybrid search).** Estimated 50-100 MB+ on 20-30k Nepali chunks against a 500 MB cap, and nothing queries it yet. The `pg_trgm` extension is installed; only the index is deferred. The exact `CREATE INDEX` statement is in a comment in `001_initial_schema.sql`.
  - **`hnsw.iterative_scan` -> step 014 (retrieval).** pgvector applies `WHERE` filters *after* the HNSW index scan, so a province-filtered search can return fewer than K rows.
  - **Split `requirements.txt` before the step 023 deploy.** 007b added `pillow`, `cryptography`,
    `pypdfium2` and `lxml` transitively, on top of `torch`, to a single file the free-tier Render API
    would also install - yet nothing in `api/` or `rag/` imports any of them (all pipeline imports are
    inside functions). Needs a pipeline-only vs API-only split, or the hosted build bloats for nothing.
  - **Canonical province list -> step 010 (tagging).** Today only "a provincial document must have a province" is enforced; "Bagmati" vs "Bagmati Province" would silently break location filtering.
  - **Step 013 must drop the HNSW index, bulk load, then recreate it.** Building it during inserts is slower and yields a worse graph, and `migrate` will not recreate a dropped index.
- **Consistency rule the denormalization implies:** any change to a document's metadata requires rewriting its chunks - above all `crawl_date`, or chunks will cite a stale date to users.

## Findings from step 003 (embeddings, measured 2026-10-10)
- `bge-m3` on CPU works: 1024-dim, L2-normalized, deterministic, and **batch-vs-single embedding is identical** (cosine 1.000000), so documents can be embedded in batches and queries one at a time safely.
- **Cross-lingual is strong.** Nepali vs its English translation beats unrelated text by 48-76% of the related score. An English question can retrieve Nepali documents with no translation step.
- **Romanized Nepali barely discriminates between services.** "passport kasari banaune" scored 0.506 against passport text and 0.501 against citizenship text - a **1.0% margin**. It beats off-topic text comfortably (38% margin) but cannot reliably tell two government services apart. Consequences: hybrid search (step 015) is **not optional**, a curated alias table for Romanized service names is **likely needed**, and Romanized queries that could match two services **must** be in the eval set (step 017).
- **Throughput (CPU, varies with contention):** ~2.5 chunks/sec at 317 tokens, ~1.2/sec at 542 tokens. So 20k chunks ~2-5 h, 50k ~6-12 h, 200k ~22-46 h. Peak memory ~2 GB. Model load 11-76 s depending on OS file cache.
- **GPU deliberately not attempted.** CPU is sufficient for Phase 1-2 scale on a local, offline, once-per-crawl batch job. Revisit before Phase 3 (200k+ chunks). The backend interface makes the swap one class plus one registry entry.
- **The real cost is re-embedding, not embedding.** Changing chunking re-embeds everything at hours a time, and steps 012-013 will iterate. Build **incremental embedding keyed by content hash** in step 013 - worth far more than a GPU.
- **Outstanding:** `.env.example` still needs an `HF_HOME=` line (the permission system blocked the subagent from editing it).

## Findings from step 002 (LLM, measured 2026-10-10)
- Gemini free tier **is** reachable from Nepal: no region block, no quota error. `gemini-flash-latest` resolves.
- Nepali generation quality is good; Devanagari survives the API and the Windows console.
- **Latency:** ~3-4 s warm. First call on a cold network path cost 72-79 s for a one-token reply, so the cost is connection setup (DNS/TLS), not generation. Step 021 needs a real progress state in the ask box, and step 023 must expect this to stack on top of free-hosting cold starts.
- Free-tier rate limits were **not** measured - roughly a dozen requests hit no limit. Do not assume specific RPM/RPD figures.
- A newly created API key can return 401 for a minute or two before it activates.

## Environment notes (dev machine, set up 2026-10-10)
Installed: Python 3.12.10, Git 2.55.0, gh 2.102.0, Node 24.20.0, Tesseract 5.4.0, PostgreSQL 17.
Outstanding, carried into later steps:
- ~~Step 004 blocker: pgvector not installed~~ — resolved 2026-10-10: pgvector 0.8.6 installed from a third-party Windows build; hashes and provenance in `db/README.md`.
- ~~Step 004 blocker: PostgreSQL superuser password unresolved~~ — resolved 2026-10-10; `DATABASE_URL` is set in `.env`.
- **Step 009 note:** Nepali OCR data lives in `models/tessdata/` (gitignored), so OCR must set `TESSDATA_PREFIX` there and pass `-l nep+eng`.
- ~~`gh` not authenticated / no GitHub remote~~ — resolved 2026-10-10: `gh` is authenticated and `origin` points at the private repo `aashishdangal/Saral`.

### Drive failure, 2026-10-15
The project moved from `D:\Projects\Saral` to **`E:\Projects\Saral`** after the `D:` drive failed.
Any absolute `D:\...` path in an older note above is dead.
- **Lost:** all of `data/raw` and `data/processed`, and `models/tessdata` (re-downloaded since).
- **Survived:** everything committed (`main` was pushed through `09cb8cb`), the whole `C:` toolchain,
  and the local `saral` database — Postgres 17 + pgvector 0.8.6, schema intact, `db.check_db` clean.
- **Rebuilt:** `.venv`, `.env`, `CLAUDE.md` and `.claude/` (the last two recovered verbatim from old
  Claude session transcripts, since they are gitignored and were never pushed).
- **New gotcha:** `scripts/fetch_intermediates.py` shells out to `openssl`, which is not on PATH.
  Git for Windows ships one at `C:\Program Files\Git\usr\bin\openssl.exe`; prepend that directory
  to `$env:Path` or the script dies with `FileNotFoundError [WinError 2]`.
- **Worth fixing separately:** `.env.example` documents `DATA_RAW_PATH`, but `crawler/pipelines.py`
  reads `SARAL_RAW_DIR`. The default resolves to `<repo>/data/raw` either way, so behaviour is
  correct today, but the documented key is not the one the code honours.
