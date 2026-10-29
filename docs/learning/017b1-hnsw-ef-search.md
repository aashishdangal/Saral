# 017b-1 – Raising `ef_search` so eval scores stop depending on index luck

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29 · Committed straight to `main`

## What we did
`HNSW_EF_SEARCH` in `rag/search.py` went from an effective 40 to **400**. The per-query `SET` now uses `max(HNSW_EF_SEARCH, 2k)`, clamped to pgvector's hard cap of 1000 (`HNSW_EF_SEARCH_MAX`). We also threaded an `exact` flag (default off) through `retrieve` and `variant_search`, and added `python -m eval.score_urls --exact`, which writes `017-<mode>-exact.*` reports next to the normal ones without overwriting them.

## Why we did it
[014a](014a-vector-search.md) said the HNSW index is approximate and that nobody had measured how much it loses on our corpus. [014b](014b-retrieval-baseline.md) set up the baseline. Then [017g-2](017g2-personal-data-verdicts.md) showed the real problem: an index rebuild alone moved up to 2 questions in the eval, with no code change. With about 4 points per question on 25 tune questions, tuning a constant against that noise would fit the graph, not the ranking. So this step comes first, before the 017b tuning sweeps.

Pipeline position: embed -> **retrieve** -> answer.

## New concepts
- **Recall@k versus exact search.** Exact search compares the query with every vector, so it gives the true top-k. Recall@5 is the share of those true 5 that the index also returned. With 66 questions x 5 = 330 slots, "293/330" means 293 matched: 0.888.
- **`ef_search`.** How many candidates the graph walk keeps while looking (explained in 014a). The walk's path depends on the exact graph, and a rebuild produces a slightly different graph. At 40, the answer therefore depends on which graph you happened to get. At 400 the walk is thorough enough that nearly every graph finds the same neighbours.
- **Index noise.** Score changes caused by the approximate index rather than by anything you changed. You can only call a change "real" if it is bigger than this noise.
- **Exact mode as a reference.** Keeping an exact option lets you ask "does the approximate answer match the truth?" at any time.

## How it works
- `rag/search.py` -> `vector_search(conn, vec, k, *, exact=False)`: validates `k` with `check_k`, then runs `SET LOCAL hnsw.ef_search = ...` inside a transaction. `SET LOCAL` cannot take bound parameters, so the number is f-string-interpolated; that is safe only because it comes from a constant or a validated int. If `exact=True`, `set_exact_mode()` also turns off index scans, so Postgres sorts every row.
- `rag/ask.py` -> `retrieve(..., exact=False)` passes the flag down to `vector_search` and `variant_search`. Default off, so normal answers are unchanged.
- `eval/score_urls.py` -> `--exact`: sets the report stem to `017-<mode>-exact`, so the approximate and exact reports sit side by side. The reports reproduce byte-for-byte across runs.

Measured (local DB, 29,827 chunks, 66 questions):

| ef_search | recall@5 vs exact | questions with exact top-5 | cost |
|---|---|---|---|
| 40 (old) | 0.888 (293/330) | 49/66 | |
| 100 | 0.945 | 57/66 | |
| 200 | 0.958 | 59/66 | |
| 400 | 0.985 | 62/66 | ~3.5 ms/query |
| exact | 1.0 | 66/66 | ~158 ms/query |

The tester independently got 0.9848 and 62/66. The 4 that differ (q07, q09, q27, q65) differ only in non-relevant neighbours.

URL-scored eval on the frozen 017-2 labels: ef 40 vector hit@5 23/47, p@1 12/47, MRR 0.355. ef 400 = ef 1000 = exact = 24/47, 13/47, 0.377 (en 9/16, ne 12/15, rn 3/16). Alias mode: 27/47, p@1 16/47, MRR 0.436, back to its value before 017g-2; that dip to 15/47 was index noise. Exact runs equal the non-exact headline numbers, and no question's first relevant rank differs.

## Alternatives we didn't choose
- **Eval always in exact mode.** Exact is 158 ms/query and not what users get. We keep the real path as the default and exact as a check.
- **Leave ef at 40 and accept the noise.** Cheap, but then every later measurement is ambiguous.
- **ef 1000 (the max).** Gave identical scores to 400, so there is no gain.
- **Hosted (Neon, pgvector 0.8.0): not measured.** The inference is that a few extra ms is negligible against about 78 ms of network latency. TODO: spot-check one hosted query when the hosted DB is reloaded.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m eval.score_urls --mode vector --force
python -m eval.score_urls --mode vector --exact --force
```
Expect headline numbers (hit@5 24/47, MRR 0.377) to match between the two, and both report files to exist (`017-vector.*` and `017-vector-exact.*`). Then change `HNSW_EF_SEARCH` to 40 temporarily and rerun with `--out-dir` pointing somewhere outside the repo (never `--force`, or you overwrite the committed reports): hit@5 should fall below 24/47. On the index built 2026-10-29 it gave 23/47, but the exact figure depends on the graph each rebuild happens to produce — which is the whole point of this step. Restore the constant afterwards.

## Problems we hit
None.

## What's next
017b-2: a read-only diagnosis of the Romanized-Nepali misses (rn hit@5 is 3/16 for vector and 5/16 for alias, versus ne 12/15). Is an alias concept missing, is the right document ranked 6-30, or is it not in the corpus at all?

## Check your understanding
1. Why did the old ef 40 make eval scores unreliable even with no code changes?
2. Why is the `SET LOCAL` value interpolated into the SQL string, and what keeps that safe?
3. Why not just run every eval in exact mode?

<details>
<summary>Answers</summary>

1. HNSW is approximate and ef 40 examines few candidates, so results depend on the particular graph a rebuild produced. A score could move by a question or two for no real reason.
2. `SET` cannot take bound parameters. The value comes from a constant or from `check_k`-validated ints, clamped to 1000, so no user text gets in.
3. Exact is about 45x slower (158 vs 3.5 ms) and is not the path users hit. It is a reference to compare against; the default eval measures the real system.
</details>
