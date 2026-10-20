# 017a corpus cleanup — retrieval before and after

Vector mode, k=5, local target, 20 scored questions (q21 `not-in-corpus` excluded).
Marks come from `eval/verdicts/014b-model.json`, `015b-model.json` and `015c-model.json`,
joined on `(question_id, source_url, chunk_index)` — the key that survives a reload, since
`chunks.id` renumbers.

Comparison is **vector mode only**. `--mode hybrid` does not run after this cleanup (see the
bottom of this file), so no fused or keyword number here is post-cleanup.

| | before (015) | after 017a |
|---|---|---|
| hit@5 (a FLOOR, see INCOMPLETE below) | 9/20 | **9/20** |
| precision@1 (floor) | 5/20 | **5/20** |
| MRR (floor) | 0.327 | **0.327** |
| mean recall@5 | 100.0% | 100.0% |
| rank-1 agreement | 20/20 | 20/20 |
| questions with all 5 hits from ONE document | 2 | **4** |
| kept chunks | 36,644 | 31,397 |
| database size | 423.8 MB | 368.2 MB |
| by language (>=1 relevant hit) | ne 5/9, rn 2/5, en 2/6 | ne 5/9, rn 2/5, en 2/6 |

**INCOMPLETE: 8 of the 100 top-5 slots are unjudged** (q01 ranks 4-5, q08 ranks 3-5, q12 rank 5,
q19 ranks 4-5). Dropped documents freed slots that new, never-judged chunks now fill. Those 8 could
hold relevant hits, so hit@5 is a floor, not a verdict. They are deliberately left unjudged here:
015b-3 established that the planner may judge newly surfaced hits, but Phase 1's gate needs the
developer's own verification, and a cleanup should not also grade itself.

## What this says

**The cleanup bought no measured retrieval gain.** 014b wrote that "cleaning the corpus may buy
more than any ranking change in 015". On these 20 questions that is **not supported**: every
headline number is identical to the pre-cleanup baseline.

**What it did buy** is not visible in hit@5, and the honest version of the claim is narrower than
the tempting one. 5,247 chunks are now unreachable by any query (1,787 + 560 annual/progress-report
chunks, 2,900 chunks of Preeti-damaged text) and the index is 55.6 MB smaller. The damaged 2,900
genuinely cannot be read; the annual-report chunks are low-value rather than provably empty - some
carry FAQ appendices, which is how they reached q01's top 5 in the first place.

**It is not true that a garbled fee or procedure can no longer surface.** 90 chunks across 13
damaged documents are still in the index on purpose, held for the developer to rule on, and some
are exactly fee and procedure documents. The reduction in that risk is real but partial, and it is
unmeasured: nothing here counts how often damaged text would have been served as an answer.

**Two holes in the damage rule, both unmeasured:**
- A long, mostly-clean PDF with a badly damaged appendix averages below 10% and is kept whole. The
  "damage is near-uniform across a text layer" argument is what justifies the document unit, and
  this is the case where that argument does not hold.
- `MIN_DAMAGE_WORDS = 50` counts across all of a document's chunks, so only documents shorter than
  roughly one chunk escape judgement. The cost is bounded at about one chunk each, but how many
  such documents exist was not counted.

**Concentration got worse, and that is the real finding.** Questions whose five hits all come from
one document went 2 -> 4. Removing documents pushes the top-5 further onto the survivors, and a
single source cannot corroborate itself when CLAUDE.md requires citations and warns that sources
conflict. **The per-document cap 014b argued for is now more justified than before the cleanup**,
not less.

## Reproduce

```powershell
.venv\Scripts\python.exe -m rag.embed_run --dry-run          # selection counts + the review list
.venv\Scripts\python.exe -m db.load_chunks --yes             # truncate and reload the local DB
.venv\Scripts\python.exe -m eval.run_retrieval --mode vector --k 5 --out eval/reports/017a-after-cleanup.md --force
```

`--mode hybrid` does **not** run after this cleanup: the keyword plan guard fails because the
planner now chooses a sequential scan over `idx_chunks_text_search_tsv` on the smaller table
(7,723 matching rows of 31,397). The index still exists and `db.check_db` passes on it. See
PROGRESS for the carried item.
