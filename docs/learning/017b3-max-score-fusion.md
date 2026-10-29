# 017b-3 – Max-score fusion for alias variants

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29 · Committed straight to `main`

## What we did
Alias mode ([015c](015c2-measuring-aliases.md)) searches with several versions of a question (the original plus alias-expanded variants) and merges the result lists. Before this step it merged them with RRF. Now, when every list is a vector search, it merges by each chunk's **best cosine similarity** across the lists. Any path that includes a keyword list still uses RRF. The production API default stays `mode="vector"`; only callers who pass `mode="alias"` see the new ranking.

## Why we did it
[017b-2](017b2-romanized-misses.md) found "cause B": for q11, q36 and q58 one variant ranked the right document **first**, yet the fused top 5 missed it. RRF rewards chunks that several lists rank mediocrely, and buries a chunk only one list loves. Pipeline position: embed -> **retrieve (fusion)** -> answer.

## New concepts
- **Shared scale.** Two scores can be added or compared only if they mean the same thing. Alias variants are all embedded by the same bge-m3 model and compared with the same chunks, so a cosine of 0.70 from variant 1 means the same as 0.70 from variant 2. Cosine and `ts_rank` do not share a scale (see [015b-2](015b2-rrf-fusion.md) for why), so for those, rank-only RRF is the safe choice.
- **Max-score fusion.** Each chunk's score is its highest cosine over all lists; sort by that. Example: chunk X scores 0.71 in variant 2 and is absent elsewhere; chunk Y scores 0.60, 0.61, 0.62 in three variants. RRF likes Y (it appears three times); max-score picks X (the best single evidence).
- **Agreement bias, both sides.** RRF's "reward agreement" is a strength across unlike retrievers (two different ways of searching agreeing is real evidence) and a weakness across near-duplicate variants, where only one variant is any good and the others are noise.
- **Total order.** Ties are broken fully so results never depend on input order: score, then the chunk's rank in its best-scoring list, then earlier list, then `(source_url, chunk_index)`.

## How it works
- `rag/fuse.py` -> `fuse_max_score(legs, limit)`: walks each list, remembers each chunk's best (score, rank, list number, hit), sorts by `(-score, rank, leg_no, url, chunk_index)`. A chunk appearing twice in one list raises `ValueError`, since that means a bug upstream.
- `FusedHit.rrf_score` holds the best cosine on this path. The field name was kept so report schemas and printers did not change; the class comment documents the exception.
- `rag/search.py` -> `variant_search()`: builds one `vector:N` list per variant. If `include_keyword` is false, it returns `fuse_max_score(...)`; otherwise it adds `keyword:N` lists and calls `fuse(...)` (RRF) as before.

## Results (local DB, `ef_search` 400, frozen 017-2 labels)
| | before (RRF) | after (max) |
|---|---|---|
| alias hit@5 (47) | 27 | 30 |
| precision@1 | 16 | 18 |
| MRR | 0.436 | 0.494 |
| rn hit@5 | 5/16 | 8/16 |
| holdout (22) / tune (25) | 10 / 17 | 11 / 19 |

en (10/16) and ne (12/15) are unchanged; `--exact` is identical; the vector report is byte-identical; reports reproduce byte for byte. First-relevant-rank moves: q08 4->3, q11 none->1, q36 none->1, q48 5->2, q58 none->1, and one regression, q64 1->3 (another variant's chunk now has a higher cosine; still in the top 5). Tests: 2032 passed, 1 skipped; ruff clean; review APPROVE.

**Not-in-corpus check** (017b-2's worry for the future "I don't know" behaviour): max fusion can only raise top-1 scores. 7 of 19 not-in-corpus questions rose (largest q47, 0.6626 -> 0.7045); the highest overall is still q15 at 0.7245, unchanged. This is informational: `rag/answer.py` never abstains on a score threshold, because 014b found a true negative scoring above an answerable question.

**Honest framing.** We chose this method after looking at q11, q36 and q58, then re-scored on the same 47 questions. +3 on 47 and +1 on a 22-question holdout is directional support, not proof. The main reason to adopt it is the principle (same model, same chunks, so a lone strong match should count); the evidence behind it is small and picked after the fact.

## Alternatives we didn't choose
- **Sweep `RRF_K`:** only reshuffles ranks; cannot let one strong list win (see 017b-2).
- **Max-score everywhere, including keyword legs:** `ts_rank` is not on the cosine scale, so the max would just be whichever scale is bigger.
- **Average or sum of cosines:** punishes a chunk for variants that are noise, which is the problem we are fixing.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m eval.score_urls --mode alias --out-dir $env:TEMP\saral-try
python -m pytest tests -q -k fuse
```
Expect `hit@5 30/47 (0.638) | p@1 18/47 (0.383) | MRR@5 0.494` (needs the local DB), and a `017-alias.json` in that folder byte-identical to the committed `eval/reports/017-alias.json`. Writing to a folder outside the repo keeps the committed reports untouched. The tests cover `fuse_max_score`, including ties and the duplicate-in-a-leg error.

## Problems we hit
None blocking. One regression (q64) was accepted and is explained above.

## What's next
Cause A from 017b-2: transliterate Romanized function words across the whole query, with a word list chosen independently of the eval questions and confirmed on the holdout. Also q09/q63, and whether alias becomes the production default, which needs the hosted query-embedding cost (up to 3 embeddings per question, so batching first), plus a hosted DB reload.

## Check your understanding
1. Why is max-score fusion fine for alias variants but not for vector plus keyword?
2. Why can the 7 higher not-in-corpus scores not simply be ignored as a risk, and why are they only informational today?
3. Why is "+3 on 47 questions" weak evidence here?

<details>
<summary>Answers</summary>

1. Variants are the same model scoring the same chunks, so cosines are comparable. Cosine and `ts_rank` are on different scales, so only rank-based RRF is safe.
2. Max fusion can only raise top-1 scores, which would hurt any future score-threshold abstain rule. Today `rag/answer.py` does not use a threshold, so nothing breaks.
3. The method was picked after inspecting q11/q36/q58 and scored on the same questions; the holdout gain is just one question. It supports the idea but does not prove it.
</details>
