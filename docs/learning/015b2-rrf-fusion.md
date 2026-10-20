# 015b-2 – Reciprocal rank fusion: merging the vector and keyword lists

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
Search can now run two searches and merge them into one ranked list. A new file, `rag/fuse.py`, holds the merging logic (reciprocal rank fusion, explained below). `rag/search.py` gains `hybrid_search()` and a `--mode {vector,keyword,hybrid}` option on the command line. The default is still `vector`, so existing behaviour is unchanged, and `--mode keyword` loads no embedding model at all. **Nothing is measured in this step.** We do not yet know whether fusion finds better answers than vector search alone; that is 015b-3.

## Why we did it
[015a](015a-keyword-search.md) built the keyword leg and [015b-1](015b1-ranking-cost.md) made it fast. CLAUDE.md locks the search design as "pgvector similarity + keyword search, merged with reciprocal rank fusion". Vector search is good at meaning but can miss exact terms; keyword search is good at exact terms but knows nothing about meaning. Merging them is meant to cover both weaknesses. The pipeline position is: crawl -> process -> embed -> **retrieve (now two legs, fused)** -> answer -> website. This step builds the merge and, on purpose, stops before judging it.

## New concepts
- **Leg.** One of the two ranked lists being merged: the "vector" leg (nearest by meaning) and the "keyword" leg (matching words). Each leg returns chunks best first.
- **Score-based vs rank-based fusion.** Score-based fusion adds or averages the raw scores. Rank-based fusion ignores scores and uses only each chunk's *position* in each list (1st, 2nd, 3rd...). We use rank-based, because the two scores cannot be mixed. Vector scores are cosine similarity, roughly 0 to 1, where 0.8 means "close in meaning". Keyword scores are `ts_rank` values: tiny, unbounded, with no IDF (down-weighting of common words) and no length weighting, so a long OCR chunk full of common words can score high. Adding 0.8 to 0.03 is like adding kilometres to kilograms.
- **Reciprocal rank fusion (RRF).** Every leg gives each chunk it returned a contribution of `1 / (rrf_k + rank)`, where `rank` is the 1-based position. A chunk's fused score is the sum of its contributions. Example with `rrf_k = 60`: a chunk at rank 1 in the vector leg and rank 3 in the keyword leg scores `1/61 + 1/63 = 0.016393 + 0.015873 = 0.032266`. A chunk only in one leg at rank 1 scores `1/61 = 0.016393`. Higher is better; sort descending.
- **What the 60 does (`RRF_K`).** It flattens the curve. With a small constant, rank 1 would be worth far more than rank 2. With 60, rank 1 is worth `1/61` and rank 30 is `1/90`: within one leg, rank changes the weight by only 1.48x. 60 is the conventional default.
- **`FUSE_FETCH = 30`.** Each leg fetches 30 results even when the user wants 5. Fusion can only reorder what it is handed: a chunk at keyword rank 12 can only help if the keyword leg returned 12 or more rows. If each leg fetched only 5, fusion would almost never see a chunk that is middling in one list and excellent in the other.
- **Identity key.** To know that the vector leg's chunk and the keyword leg's chunk are the same chunk, we need an identity. `fusion_key()` uses `(source_url, chunk_index)`: the page address plus the chunk's position in that page. Migration 001 makes `documents.source_url` UNIQUE and `(document_id, chunk_index)` UNIQUE, so the pair is unique per chunk.
- **Provenance.** Each fused result remembers which legs returned it and at what rank, in `FusedHit.ranks` (for example `{"vector": 4, "keyword": 15}`). It is a debugging tool (why is this chunk here?) and a measurement tool (015b-3 counts fused chunks that came only from the keyword leg).
- **Total order and deterministic tie-breaking.** If two chunks have the same fused score, which comes first? If the answer depends on dict order or input order, the same query could return different lists on different runs, and you could never trust a before/after comparison. A *total order* means any two distinct items are always decidable. The sort key is `(-rrf_score, best rank, source_url, chunk_index)`. The last two parts can never tie because the key is unique per chunk.
- **Mutation testing (by hand).** Deliberately breaking the code to check that a test notices. See its own section below.

## How it works
- `rag/fuse.py` -> `fuse(legs, *, limit, rrf_k)`: takes a named mapping like `{"vector": [...], "keyword": [...]}`. For each leg and each hit it adds `1/(rrf_k + rank)` into that chunk's list of contributions, records the rank under the leg's name, and remembers the `Hit` from the leg where the chunk ranked best (on a tie, the first leg in the mapping). Then it sorts on the total order above and cuts to `limit`. `math.fsum` adds the contributions exactly, so the order in which legs were supplied cannot change a sum. `fuse()` never reads `hit.score`; a comment marks that as an invariant.
- `FusedHit` is a frozen dataclass: `hit`, `rrf_score`, `ranks`. The `hit` still carries a `.score`, but that is a leftover from one single leg (cosine *or* `ts_rank`) and is meaningless to compare across fused entries. `rrf_score` is the only ordering value.
- `fuse()` raises `ValueError` for `limit < 1`, `rrf_k <= 0`, and a duplicate key inside one leg. The duplicate guard cannot fire on real database data (the UNIQUE constraints above), so it protects against a *caller* mistake, not against the database.
- `Hit` is imported in `fuse.py` only under `TYPE_CHECKING`. `rag.search` imports `rag.fuse` at module level, so a real import the other way round would be circular. `from __future__ import annotations` keeps the annotation a plain string, so Python never needs it at runtime.
- `rag/search.py` -> `hybrid_search(conn, query, k, *, vec, fetch=FUSE_FETCH)`: fetches `max(fetch, k)` from each leg (vector first, so vector wins a best-rank tie), then calls `fuse(..., limit=k)`. The query vector is passed in so embedding and querying can be timed apart.
- `_provenance()` turns `{"vector": 4, "keyword": 15}` into `vector 4, keyword 15`, or `vector only`. `_print_hit()` shows `[rrf 0.03227; vector 4, keyword 15]` for fused hits and hides the raw `h.score`.
- `main()`: `--mode keyword` skips the embedding model entirely. With one empty leg, `fuse()` returns the other leg's order exactly, because each leg's contributions strictly decrease with rank. We checked this on the CLI: the stop-words-only query "के कसरी गर्ने" selects no content terms, so the keyword leg was empty and all five hits came back `vector only`, in pure vector order.
- `tests/test_fuse.py`: 16 tests (worked arithmetic example, key identity, tie-break chain, degrade path, error cases, and the two score-independence tests described below).

## What the constants imply (the most important thing in this note)
At `RRF_K = 60` and `FUSE_FETCH = 30`:
- the best possible score for a chunk in one leg only (rank 1) is `1/61` = **0.016393**;
- the worst possible score for a chunk in both legs (ranks 30 and 30) is `2/90` = **0.022222**.

So **every chunk both legs returned outranks every chunk only one leg returned**, whatever the positions. In practice, fusion here means: everything both legs agree on first, ordered by summed rank, then the single-leg hits. This follows from the *constants*, not from RRF itself: at depth 100, a both-legs pair at ranks 100/100 scores `2/160` = 0.0125 and loses to a single-leg rank 1.

Two real runs (`--mode hybrid --k 5`) show it:
- "passport banauna kati lagcha": the top two fused hits were at vector 11 / keyword 15 and vector 16 / keyword 16, pushing each leg's own rank-1 hit down to third and fourth.
- "राहदानी बनाउन कति शुल्क लाग्छ?": all five fused hits were in both legs: `vector 4, keyword 15`; `vector 1, keyword 24`; `vector 24, keyword 3`; `vector 30, keyword 2`; `vector 2, keyword 30`. Chunks at vector rank 30 and 24 displaced better-ranked vector hits purely by also appearing in the keyword list.

What this means: the fused top-5 is mostly a statement about *where the two legs agree*. If the keyword leg is noisy, noise that happens to land in both top-30s can outrank a good vector hit. **We deliberately did not tune the constants.** Tuning before measuring would just fit the 21 eval questions. 015b-3 measures first.

## The mutation-testing story (the lesson of this step)
The first version of `test_fusion_ignores_score_scales` **could not fail**. It fed two legs with different score scales and asserted the fused result, but the scores happened to fall in the same order as the ranks. A function that sorted by `score` would have produced the same answer. The reviewer proved this by mutation: it copied `rag/` and the test file to a scratch folder, wired `hit.score` into the sort key in the copy, and all 15 tests still passed.

The fix was two tests in `tests/test_fuse.py`:
- `test_fusion_ignores_scores_that_disagree_with_rank`: vector scores 0.1, 0.2, 0.3 *rising* as rank worsens, and keyword scores 1e9, 1e6, 1.0 on the opposite chunks. A score-reading implementation gives a different answer.
- a tie test that gives exactly-tied hits scores pointing *against* the documented `source_url` tie-break.

We re-ran the mutation on a throwaway copy: 16 tests pass on the real code; with `score` as a tie-break the exact-tie test fails; with `score` as the primary sort key the new anti-correlated test fails too.

**The lesson:** to prove a function ignores a value, make that value *disagree* with the correct answer, then watch the test fail when you wire the value in on purpose. A test you have never seen fail is not evidence. Note the symmetry with RRF: we fuse by position precisely because the two score scales have no shared meaning, and the test has to make the scores misleading to prove we really did ignore them.

## Alternatives we didn't choose
- **Adding or averaging the two scores.** Meaningless without calibration (see above).
- **Weighting the legs** (say, vector counts double). RRF exists so two incomparable scales need no calibration. Start unweighted; let 015b-3's numbers decide whether a weight is earned.
- **Keying fusion on `chunks.id`.** It is an identity column that renumbers on every `load_chunks` reload, so a list keyed on it would silently stop merging after a reload. `eval/verdicts/014b-model.json` is keyed on `(source_url, chunk_index)` for the same reason.
- **A positional `list[Hit]` argument** (what `docs/PROGRESS.md` first specified). A named mapping carries the leg name, which 015b-3 needs to count keyword-only chunks.
- **A per-document cap** (at most N chunks per page). 014b found questions whose whole top-5 came from one document, and one hybrid run put three hits from `nepalpassport.gov.np` in the top five. Deferred on purpose: adding it now would confound 015b-3's measurement of whether fusion itself helps.

## Try it yourself
These need the local database and the query-vector cache or model. Do not run anything in `eval/` for this step; it is untouched, and its default report path holds hand-written verdicts.
```powershell
.venv\Scripts\Activate.ps1
python -m rag.search "passport banauna kati lagcha" --mode hybrid --k 5
python -m rag.search "passport banauna kati lagcha" --mode keyword --k 5
python -m rag.search "passport banauna kati lagcha" --k 5
python -m rag.search "के कसरी गर्ने" --mode hybrid --k 5
python -m pytest -q tests/test_fuse.py
```
Expected: hybrid lines look like `1. [rrf 0.03xxx; vector 11, keyword 15] ...` (your ranks depend on your data). The keyword run prints "model load skipped" and is quick. The run without `--mode` behaves as before. The stop-words query shows every hit as `vector only`. The last command should report 16 passed. The full suite finished at 1550 passed, 1 skipped, and `ruff check` was clean on the four files touched.

To try the mutation lesson yourself, copy `rag/` and `tests/test_fuse.py` to a scratch folder (never edit the real files), change the sort key in the copy's `order()` to use `best[key][1].score`, and run the tests there: the anti-correlated test should fail.

## Problems we hit
- **A test that could not fail** (above). Found in review, not by the test run, which is why it was dangerous.
- **A pre-existing reproducibility hole, found in review, carried to 015b-3.** `_KEYWORD_SQL` breaks `ts_rank` ties with `ORDER BY rank DESC, id`, and `chunks.id` renumbers on every reload. So keyword ranks, and therefore fused scores, can shift across a `load_chunks` reload. This is the same class of bug the fusion key was designed to avoid, one layer down: we protected the merge from `chunks.id`, but the keyword leg's own tie-break still leans on it. Nothing committed depends on it yet; the rule is that fused runs must not be compared across a reload.

## Known gaps (recorded honestly)
1. `math.fsum` gives exact sums of the floats, but it does not make mathematically equal sums built from differently rounded terms compare equal. A true tie could in principle be decided by one ulp (the smallest float step) of noise instead of the documented tie-break chain. It is still deterministic, it is rare at these constants, and it is not fixed. An exact alternative would be summing `Fraction(1, rrf_k + rank)`.
2. `FusedHit.ranks` is a mutable dict inside a `frozen=True` dataclass. Cosmetic here.
3. The hosted database is still on migration 003 and has no keyword search, so hybrid search is local-only for now.
4. No retrieval-quality number exists yet. The agreement-dominance behaviour above is observed on two queries, not measured.

## What's next
015b-3 does the measuring. `eval/run_retrieval.py` gets a `--mode hybrid` and writes both the worksheet and a machine-readable results file; `eval/score.py` joins that against `eval/verdicts/014b-model.json` and reports hit@5 and precision@1 for vector alone, keyword alone and fused, over the same 21 questions. The baseline to beat is 014b: **9 of 20** questions with a relevant hit and precision@1 **5 of 20**. It also reports which questions fusion makes *worse* than vector alone, and how many fused top-5 chunks came only from the keyword leg. Only if those numbers justify it does a `FUSE_FETCH` / `RRF_K` sweep follow, choosing constants on one split of the questions and confirming on a held-out split so they are not fitted to the eval set.

## Check your understanding
1. Why can't we just add the cosine similarity and the `ts_rank` score together?
2. With `RRF_K = 60` and `FUSE_FETCH = 30`, why does a chunk at ranks 30 and 30 in the two legs beat a chunk at rank 1 in only one leg? Would that still hold at depth 100?
3. A test feeds `fuse()` scores that happen to rise and fall in the same order as the ranks, and it passes. Why is that not proof that `fuse()` ignores scores, and what would be?

<details>
<summary>Answers</summary>

1. The scales share no meaning: cosine is roughly 0..1 and means closeness in meaning; `ts_rank` is tiny, unbounded, and has no IDF or length weighting. Adding them mixes incompatible units, so we fuse by rank position instead.
2. `2/90 = 0.0222` is larger than `1/61 = 0.0164`, so any both-legs chunk beats any single-leg chunk at this depth. At depth 100 it fails: a both-legs pair at ranks 100/100 scores `2/160 = 0.0125`, which loses to a single-leg rank 1. The property comes from the constants, not from RRF.
3. Because a function that sorts by score would give the same answer, so the test cannot tell the two apart. Make the scores disagree with the correct answer (rising as rank worsens, wildly different magnitudes, or pointing against the tie-break), then wire `score` into the sort key in a throwaway copy and confirm the test fails.
</details>
