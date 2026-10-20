# 014b – Retrieval baseline: is vector search any good?

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
We wrote `eval/run_retrieval.py` and a 21-question set in `eval/questions/smoke.jsonl` (10 Nepali, 5 Romanized Nepali, 6 English; 16 `answerable`, 4 `thin`, 1 `not-in-corpus`). The developer picked these from candidates the planner proposed, each grounded in measured corpus coverage. The runner sends every question through 014a's search twice, once via the HNSW index and once via an exhaustive exact scan, compares the two, and writes `eval/reports/014b-baseline.md`: a **worksheet** with a blank `- verdict:` line under each of the 105 hits (21 questions x 5) for a human to judge. 20 new tests; the full suite is 1,501 passed, 1 skipped. `ruff` is clean except three errors that were already in the repo.

Headline numbers: mean recall@5 is **100.0%** over the 20 scored questions and rank-1 agreement is **20/20** (per language: ne 9 questions, en 6, rn 5, all 100%). The reviewer independently confirmed recall stays 1.0 at k = 5, 50 and 200 with `ef_search` 40, 100 and 400. But the more useful results are the ones that are *not* flattering, below.

## Why we did it
Pipeline position: crawl, process, chunk ([012](012-chunking.md)), embed and load ([013b](013b-loading-postgres.md)), upload ([013c](013c-uploading-to-neon.md)), search ([014a](014a-vector-search.md)), **measure retrieval (014b)**, then keyword search, the LLM and the website. 013c measured how *fast* the index is; nobody had measured whether it *loses* anything. And before adding keyword search (015) we need a baseline, because "hybrid is better" is only a claim until there is a number to beat. CLAUDE.md also says to measure retrieval separately from answer quality; this is that measurement, with no LLM involved.

## New concepts
- **Recall@k.** Take the true top-k chunks (from the exhaustive scan) and ask what fraction the index also returned. If the true top 5 are chunks A-E and HNSW returns A, B, C, D, F, recall@5 is 4/5 = 80%. It is computed on chunk ids in `recall_at_k()`. HNSW walks a graph toward the query instead of checking every vector, so it *can* miss true neighbours; an approximate method must be measured, not assumed to be fine.
- **Exact (exhaustive) search.** Postgres compares the query against all 36,644 vectors and sorts. Slow, but it cannot miss anything, which is why it works as the ground truth for the index. Forcing it takes two settings, `SET LOCAL enable_indexscan = off` and `SET LOCAL enable_bitmapscan = off`, which tell the planner it may not use any index. `SET LOCAL` (explained in [014a](014a-vector-search.md)) lasts only for the current transaction, so the "no index" rule cannot leak into the next ordinary query on the same connection.
- **A tautological metric.** If both lists secretly come from the same code path, recall reads 100% and means nothing. A number that *can* read 100% must be proven able to read less. This is the central lesson of the step (see How it works).
- **hit@k and "unjudged".** hit@k asks: did any of the top k hits come from a source we *know* answers the question? That needs a human to say which URLs are right, via `expected_url_substrings` in the question file (for example `"donidcr.gov.np"`). It is empty on purpose in this first run, so every hit@k prints `unjudged`.
- **Document concentration.** How many of the k hits come from the same PDF. The report prints `distinct documents: 4/5`. Five chunks of one document is a worse answer than five chunks from five sources, because CLAUDE.md requires citations and warns that sources can conflict: a single source cannot corroborate (or contradict) itself.
- **Worksheet idiom** (same idea as 009b). The tool measures what a machine can measure (recall, rank agreement, concentration) and leaves relevance to a person, because relevance is a judgement about whether a citizen's question was actually answered.

## How it works
- `rag/search.py` -> `set_exact_mode(conn)`: the two `SET LOCAL` statements in one function. `vector_search(..., exact=True)` calls it.
- `eval/run_retrieval.py` -> `run()`: loads the model once for all questions (only if some question is not in the query cache), embeds each question, opens a read-only connection, checks both plans, then for each question calls `vector_search` normally and again with `exact=True`.
- **The plan guards: `check_approx_plan()` and `check_exact_plan()`.** The proof that the two lists differ is the query plan, not the flag we set. `explain_search()` runs `EXPLAIN` on the real `SEARCH_SQL`. The approximate plan must contain `Index Scan using idx_chunks_embedding_hnsw`. The exact plan must contain `Seq Scan` and must *not* contain that index mark. Observed: approximate `Index Scan using idx_chunks_embedding_hnsw on chunks (cost=818.61..77996.88 rows=36644)`; exact `Sort -> Seq Scan on chunks (cost=0.00..7690.05 rows=36644)`. Costs are the planner's unit-less estimates; the point is that the plans are visibly different.
- **The hole the reviewer found.** The first version guarded only the exact side. If the HNSW index were ever dropped (or the planner stopped choosing it), the "approximate" path would also read every row, the exact-side guard would still pass, and both lists would be identical by construction: 100% recall measuring nothing. The fix is symmetric: guard both sides. Rule of thumb: if a metric can silently read perfect, check every input to it.
- **A guard must verify the thing that actually ran.** The first version repeated the two `SET LOCAL` lines inside the EXPLAIN helper instead of sharing them. Someone editing one copy would have left the guard checking different settings from the query that produced the numbers. Now `set_exact_mode()` is the single copy, called by both `vector_search` and `explain_search`.
- **What "exact" does not mean.** Both paths compare 16-bit `halfvec` distances (see 014a), so the exact path is exhaustive over halfvec distances, not infinite-precision truth. The report states this limit in its header. Naming a limit beats implying precision you do not have.
- `summarize()`: aggregates over `answerable` and `thin` questions only. A `not-in-corpus` question *should* retrieve weakly, so it is reported separately and never counted as a miss. It keys off the `expect` field, never an id.
- `validate_questions()`: refuses the whole run on any problem (missing field, duplicate id, bad `lang`/`expect`, NUL byte). A silently skipped row would quietly shrink the baseline.
- `main()`: refuses to overwrite an existing report without `--force`, and does so *before* loading the model or touching the database (see Problems).

## Alternatives we didn't choose
- **Trust the flag.** Setting `exact=True` and believing it. Rejected: the plan is the evidence.
- **Compare scores instead of chunk ids.** Two different chunks can tie on score (identical text gives identical vectors, as 014a found), so matching on `chunk_id` is the honest definition.
- **Judge relevance automatically** (for example with an LLM). That would make the judge a second unmeasured system. A person reading 105 hits is slow but trustworthy, and the result becomes a permanent gate.
- **Fix the corpus problems found here, now.** Recorded, not fixed; see Findings.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_search.py -q
# Writes to a scratch file so your worksheet is never overwritten:
python -m eval.run_retrieval --k 5 --out eval\reports\scratch.md
# Running it again on the same file is refused (exit 1) unless you add --force:
python -m eval.run_retrieval --k 5 --out eval\reports\scratch.md
```
Expected: two lines, `approximate-path plan check passed: ... Index Scan using idx_chunks_embedding_hnsw ...` and `exact-path plan check passed: ... Seq Scan ...`, then `mean recall@5 100.0% | rank-1 20/20 | single-doc 2`. A cold run took model load 8.68 s, total 12.87 s; a fully cached run totals 4.08 s. The second invocation prints the "already exists" error immediately. Open the report and look at q21 and q17, then delete `scratch.md`. (`--target hosted` has never been run.)

## Findings (the real output of this step)
- **A similarity score is not an "I don't know" detector.** q21 asks how to get a household drinking-water connection. The phrase धारा जडान appears in **0 chunks** of the corpus, yet its top hit scored **0.5476**, higher than q07 ("passport kasari banaune"), an answerable question correctly served from राहदानी विभाग at **0.5401**. Any single global cutoff that rejects the water question also rejects the passport question. Why: the water hits are topically adjacent policy prose. Of the 417 chunks containing the broader word खानेपानी, 360 come from प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय policy material (नीति परिक्षण प्रतिवेदन, the constitutional schedule 5-9 jurisdiction report, the economic survey). Embeddings measure *topic*, and the topic matches; that is the hardest kind of false positive to threshold away. So step 016's "I am not sure" rule needs something beyond a score threshold.
- **Document collapse is real.** 2 of 20 questions returned all 5 hits from one document: q17 (customs tariff; predicted, since customs is 428 chunks in only 29 documents) and q06 (PAN; not predicted). This matters more here than recall, and is the argument for a per-document cap in 015, which keyword search alone will not deliver.
- **Recall@5 of 100% only says the index matches exhaustive vector search.** It says nothing about whether any hit answers the question. Every hit@k is `unjudged` and all 105 verdict lines are blank.
- **Corpus-quality finding (recorded, not fixed).** Searching q01 put OCR'd annual progress reports in ranks 2-4, so the planner quantified it: **83 documents / 1,935 chunks (5.3% of the corpus)** are annual or progress reports that the `annual_report` skip rule in `rag/selection.py` failed to catch. The rule matches `annual.{0,3}report` plus two Devanagari phrasings, so it misses English "progress report", "annual progress statement", and filenames like `Annual_2078_79.pdf`; one PDF titled डाउनलोड ("Download") alone contributed 82 chunks. Fixing it means editing the rule, re-running selection and reloading both databases: its own step.

## Problems we hit
- **A guard that checked one side.** Described above; found by the reviewer. **Teaching point: a metric that can read 100% must be proven not to be tautological, and the proof must cover every input.**
- **A guard that checked a copy.** The duplicated `SET LOCAL` lines; fixed by `set_exact_mode()`.
- **The tool destroyed hand work.** The first version overwrote the worksheet on every run, which would silently erase verdicts a person spent an hour writing. A tool whose output is meant to be edited by hand must not clobber it, so it now exits 1 without `--force`, and checks first so you do not wait 13 seconds to be refused.
- **Two labelling errors, both the planner's, both fixed by measuring.** q19 ("मेरो नगरपालिकामा जन्मदर्ता कसरी गर्ने?") was marked `not-in-corpus` on the *assumption* that a municipal framing put it out of scope; the corpus actually holds **636 chunks of व्यक्तिगत घटना दर्ता content, 620 from राष्ट्रिय परिचयपत्र तथा पञ्जीकरण विभाग**. The federal framework is there; only the municipal counter is not. And q21's first note claimed "1 chunk in the entire corpus", which overclaimed: the precise phrase is absent, but खानेपानी appears in 417 chunks. A question set is data, and its labels need the same rigour as code: measure before you label, and say which phrase you measured.

## Known gaps (honest list)
- Relevance is unjudged (above).
- `--target hosted` has never been run, for 014b or 014a.
- The 1,935 annual-report chunks are recorded, not removed.
- The 417 broader खानेपानी mentions were not read one by one, so q21's label rests on the absence of the specific phrases plus the policy-document pattern.
- The cold-run timing header's wording is covered by a unit test, not by a real cold run.

## What's next
First, the developer fills in the verdict lines and `expected_url_substrings` from the worksheet. That turns this file into the regression gate: hit@k becomes a real number that step 015 must beat. Then step 015 adds keyword search and reciprocal rank fusion and should weigh a per-document cap. Step 016 needs an "I am not sure" rule that is not a score threshold.

## Check your understanding
1. Why does the runner `EXPLAIN` both the approximate and the exact query instead of just trusting `exact=True`?
2. q21 has no real source, yet outscored the answerable q07. Why can't a minimum-similarity cutoff fix that?
3. Why does the runner refuse to overwrite the report without `--force`, and why before loading the model?

<details>
<summary>Answers</summary>

1. Recall is only meaningful if the two lists come from different code paths. The plan is the evidence: approximate must show `Index Scan using idx_chunks_embedding_hnsw`, exact must show `Seq Scan` without it. Checking both sides matters: if the index vanished, both paths would seq-scan and recall would read 100% while measuring nothing.
2. Embeddings capture topic, and the water hits are policy prose on a nearby topic, scoring 0.5476 versus 0.5401 for the correct passport answer. Any cutoff that drops the first drops the second. Refusal needs a signal beyond the score.
3. The report holds hand-written verdicts, and overwriting would destroy them silently. The check comes first so a refusal is instant rather than after a ~13 s model load and database run.
</details>
