# 017b-2 – Why Romanized questions miss: a diagnosis, not a fix

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29 · Read-only step: **no code was changed and nothing was committed besides this note**

## What we did
We looked at why Romanized-Nepali ("rn") questions score so badly: vector hit@5 is 3/16 and alias mode is 5/16, against 12/15 for Devanagari ("ne"). Nothing in the repo changed. The planner took the 11 questions that alias mode misses (q07, q09, q11, q24, q27, q30, q33, q36, q39, q58, q63), looked at where the right source ranked, and ran a few throwaway experiments. Measured on 2026-10-29 on the local DB at `ef_search` 400 ([017b-1](017b1-hnsw-ef-search.md)) with the frozen 017-2 labels.

## Why we did it
Before tuning anything, find out what is actually wrong. 017b-1 ended by asking: is an alias concept missing, is the right document ranked 6-30, or is it not in the corpus? The answer turned out to be "three different things", and one number (rn hit@5 = 5/16) was hiding all of them. Pipeline position: embed -> **retrieve (diagnosed)** -> answer.

## New concepts
- **Ceiling test.** Ask "what if the query were perfect?" and see how well retrieval does. If a perfect query finds the source at rank 1, the query was the bottleneck; if not, retrieval or the corpus is. Here the planner hand-translated the 11 misses into full Devanagari and full English. These translations were **not** added to the eval set: writing eval-shaped questions and then tuning against them would fit the test instead of the product.
- **Half-translated query.** `expand_query` in `rag/aliases.py` swaps only the service word and leaves everything else as typed: "passport kasari banaune" becomes "राहदानी kasari banaune". The function words ("kasari", "ke garne", "kati din lagcha", "kagaj chahincha") stay Romanized. bge-m3 barely understands Romanized Nepali (step 003 measured a 1% margin between passport and citizenship for "passport kasari banaune"), so the variant is still mostly noise to the model.
- **Agreement bias between variants.** RRF (see [015b-2](015b2-rrf-fusion.md)) rewards a chunk that shows up in several lists. [015b-3](015b3-measuring-fusion.md) saw this hurt the vector+keyword hybrid; [015c-2](015c2-measuring-aliases.md) warned it could return between query variants. It did.
- **Max-similarity fusion.** Instead of ranks, score each chunk by its best cosine similarity across all legs, then sort. Fair here because every leg is the same model scoring the same chunks, so the numbers are comparable (they would not be across vector and keyword).

## How it works (what we found)
Rank of the first relevant source in the top 100 (`-` = not found). Columns: original query / best single alias variant / full Devanagari / full English.

| q | orig | alias | ne | en | q | orig | alias | ne | en |
|---|---|---|---|---|---|---|---|---|---|
| q07 | 33 | 6 | 3 | 10 | q36 | 80 | 1 | 4 | 2 |
| q09 | - | 50 | 56 | 80 | q39 | - | - | 3 | 1 |
| q11 | 29 | 1 | 22 | 6 | q58 | 42 | 1 | 1 | 27 |
| q24 | 98 | 56 | 3 | 7 | q63 | 26 | 50 | - | - |
| q27 | - | 88 | 1 | 2 | q33 | 7 | 23 | 41 | 4 |
| q30 | - | 38 | 1 | 3 | | | | | |

Three separate causes:
- **A. Half-translated query** (q07, q24, q27, q30, q39, and q33 in English). A full translation puts the source at rank 1-4. q39 (senior citizen allowance) gets no alias variant at all, because that concept is not in the table. Fix direction: translate the whole query, not just one word.
- **B. Fusion buries a good result** (q11, q36, q58). One alias variant ranks the right document **first** on its own, yet the fused top 5 misses it. The original Romanized leg (and sometimes a second variant) does not contain it, so a chunk ranked 1 by one leg loses to chunks that several legs rank mediocrely. This is `fuse()` in `rag/fuse.py` working as designed: its strength, rewarding agreement, is a weakness when only one leg is good.
- **C. Hard cases** (q09 rank 50+ in every form, q63 not found in any form). No query form helps, so this is a corpus or labelling question, not a query one.

Quick test of a fix for B (exploratory, **not shipped**): fuse the variants by each chunk's best cosine similarity instead of RRF. Same embeddings, so no extra cost.

| | RRF (now) | max-similarity |
|---|---|---|
| hit@5, all 47 scored | 27 | 30 |
| precision@1 | 16 | 18 |
| MRR | 0.436 | 0.494 |
| rn hit@5 | 5/16 | 8/16 |
| holdout (22) | 10 | 11 |
| tune (25) | 17 | 19 |

en (10/16) and ne (12/15) did not change.

Caveats, stated plainly. We picked this alternative **after** seeing the data, so a gain on the tune set alone proves little; the holdout agreeing helps, but with 22 holdout questions one question is about 4.5 points. Also unmeasured: max fusion probably raises top-1 scores for not-in-corpus questions too, which could weaken the abstain behaviour planned in 019 ("I don't know"). 017b-3 must check this before shipping.

## Alternatives we didn't choose
- **Sweep `RRF_K` (or other constants) first.** A constant cannot fix A (the query is wrong) or C (the document is not reachable). It could only shuffle B.
- **Add the hand translations to the eval set.** It would make the numbers look better by fitting the test.
- **Fix everything at once.** Three causes need three different fixes; mixing them makes it impossible to tell which one worked.

## Try it yourself
No new code exists to run. You can see cause A directly (needs the local DB and venv):
```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -c "from rag.aliases import expand_query; print(expand_query('passport kasari banaune')); print(expand_query('passport harayo bhane ke garne')); print(expand_query('jyestha nagarik bhatta kasari paincha'))"
```
Expect the original plus variants such as `राहदानी kasari banaune` (Romanized tail intact), and, for the last query, only the original. Exact variant lists depend on the alias table.

## Problems we hit
None. The surprise was that one metric hid three unrelated causes.

## What's next
017b-3 (proposed): ship max-similarity fusion for alias mode, gated on the not-in-corpus check. Then cause A: transliterate common Romanized function words across the whole query, using a word list chosen independently of the eval questions and confirmed on the holdout. q09 and q63 are looked at separately.

## Check your understanding
1. Why can't sweeping `RRF_K` fix causes A and C?
2. What does the ceiling test tell you that the hit@5 number alone does not?
3. Why is RRF's "reward agreement" a problem for q11, q36 and q58?

<details>
<summary>Answers</summary>

1. A is a bad query (half Romanized) and C is a document that no query form reaches. `RRF_K` only changes how ranks from lists are combined, so it cannot add information the lists lack.
2. Whether the query or retrieval is the bottleneck. For q07, q24, q27, q30 and q39 a perfect query finds the source at rank 1-4, so the query was the problem.
3. One variant ranks the right document first, but the other legs do not contain it. Chunks that several legs rank mediocrely collect more RRF score than a chunk one leg ranks 1, so the good result is pushed out of the top 5.
</details>
