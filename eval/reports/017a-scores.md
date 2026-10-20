# 017a corpus cleanup — retrieval before and after

Vector mode, k=5, local target, 20 scored questions (q21 `not-in-corpus` excluded).
Marks come from `eval/verdicts/014b-model.json`, `015b-model.json` and `015c-model.json`,
joined on `(question_id, source_url, chunk_index)` — the key that survives a reload, since
`chunks.id` renumbers.

Numbers here carry **+/-1 question of rebuild noise** (measured above), so read "identical" as "within noise", not as proof of no effect. Comparison is **vector mode only**. `--mode hybrid` does not run after this cleanup (see the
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

## The metric moves on its own: +/-1 question from an index rebuild alone

Measured 2026-10-21, after 017a-2 dropped the 90 reviewed chunks. Three readings of the SAME
corpus, same code, same cached query vectors, differing only in that `db.load_chunks --yes`
rebuilt the HNSW index between them:

| reading | hit@5 | MRR | unjudged slots |
|---|---|---|---|
| after 017a | 9/20 | 0.327 | 8 |
| after 017a-2 | **8/20** | 0.317 | 11 |
| after reloading the identical data again | **9/20** | 0.327 | 13 |

**Nothing about the corpus changed between the last two rows.** The 8/20 reading lost q07
("passport kasari banaune"), whose relevant chunk 13 fell from rank 5 to rank 6, displaced by a
chunk scoring 0.5358 against its 0.5338 - a gap of 0.0020 in cosine similarity.

Checked before blaming the cleanup, because "our change cost a question" is the easy story:
`rag/selection.py` as it stood at 1e8ada0 (pre-017a) and as it stands now keep **identical chunk
sets** for both documents involved. Neither rule touched either one. The displacement is entirely
retrieval-side.

**What this means for every number in this file, and for 015's numbers too.** hit@5 over 20
questions carries at least +/-1 question of noise from HNSW graph construction. A 1-point
difference is therefore not evidence of anything, in either direction. It does not change 017a's
conclusion - "no measured gain" survives, and for a stronger reason: **this eval cannot resolve a
change of this size at all.** It is the same argument 017b already makes about tuning constants at
a 20-question sample, now with a measured cause attached.

**Two consequences worth acting on, both carried:**
- `db/load_chunks.py`'s check "nearest neighbour of chunk id N is itself" runs
  `ORDER BY embedding <=> %s LIMIT 1` with the HNSW index and no `hnsw.ef_search` setting, so it
  asserts an approximate result as an exact fact, on a different probe chunk each run. It failed
  once during 017a-2 and passed on every rerun. The data was never in question: the round trip
  read 1.000000 and no embedding was NULL.
- **An open question for 017:** 014b recorded q07's top-5 as 0.5401 / 0.5369 / 0.5345 / 0.5343 /
  0.5338 with no 0.5358 chunk in it, although that chunk scores above three of those and sits in
  the same index today. With deterministic cosine over unchanged vectors, 014b's run missed it,
  and 014b's own approximate-versus-exact recall check reported 100% regardless. Whether that
  check can actually catch a miss of this shape needs testing before 017 scores 50+ questions.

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
