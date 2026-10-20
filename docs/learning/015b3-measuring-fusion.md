# 015b-3 – Measuring fusion: the measurement worked, the hypothesis did not

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
We measured the thing [015b-2](015b2-rrf-fusion.md) built. `eval/run_retrieval.py` gained `--mode hybrid`, which runs the 21 smoke questions once and records the vector list (30 deep), the keyword list (30 deep) and the fused top 5. The planner (a model, not a person) then judged the 117 fused top-5 hits that no earlier verdict covered, and a new file, `eval/score.py`, joined results to verdicts and computed the numbers.

**The answer was no: hybrid search did not beat vector search alone.** Two different things must be kept apart. The *step* succeeded: the measurement is complete, reproducible, and honest about its limits. The *hypothesis* ("merging keyword search into vector search will find better answers") did not survive it. Nothing shipped hybrid, so there is nothing to revert; vector stays the default.

## Why we did it
CLAUDE.md locks the search design as "vector + keyword, merged with reciprocal rank fusion". 015b-2 deliberately stopped before judging it, and warned that its constants might make fusion behave oddly. Now we know. Pipeline position: crawl -> process -> embed -> **retrieve (measured)** -> answer -> website.

## New concepts
- **Relevant, and why only `r` counts.** Each retrieved chunk gets a mark per question: `r` (relevant: answers it), `p` (partly relevant), `n` (not relevant). Only `r` counts as a success. A `p` is a chunk the user would still have to look past, and counting it would reward lookalikes. See [014b](014b-retrieval-baseline.md) for how marks were made.
- **hit@5.** The share of questions with at least one `r` in the top 5. Example: 9 of 20 questions had one, so hit@5 is 9/20.
- **precision@1.** The share of questions whose very first result is `r`. The "user clicks the top link" metric.
- **MRR@5 (mean reciprocal rank).** For each question take 1 divided by the position of the first `r` (0 if none in the top 5), then average. First `r` at rank 1 gives 1.0, rank 2 gives 0.5, rank 4 gives 0.25. It rewards putting the answer high, not merely present.
- **Per-question relevance.** A chunk can be perfect for one question and useless for another, so a mark belongs to a *pair*. The join key in `eval/score.py` is `(question_id, source_url, chunk_index)`. Without `question_id`, one question's verdict would leak into another.
- **Excluding `not-in-corpus` questions.** One smoke question has no real source in our corpus. It *should* retrieve weakly, so counting it as a miss would punish correct behaviour. It is left out of every mean, which is why denominators are 20, not 21.
- **Coverage.** The share of top-5 hits that actually have a mark. Treated below as a correctness property of the measurement itself.
- **IDF (inverse document frequency).** A weight that makes rare words count more than common ones. "Office" appears in thousands of documents so it says little; "parichaypatra" says a lot. Postgres `ts_rank` has no IDF, so a common word repeated in a chunk can outscore a rare, meaningful one.
- **`hnsw.ef_search`.** A knob on the vector index: how many candidates it examines before returning the best k. Here it is `max(40, 2k)`: 40 at 014b's k=5, 60 at this run's depth-30 fetch. A deeper fetch can return slightly different top-5 sets, so comparing against a baseline taken at a different depth has to be said out loud.

## How it works
- `eval/run_retrieval.py` -> `run_hybrid()`: one pass; embeds each question through the query-vector cache, fetches both legs at `max(FUSE_FETCH, k)` and fuses with 015b-2's `fuse()`.
- `build_hybrid_json()` writes `eval/reports/015b-hybrid.json`: per-question `overlap` (chunks both legs returned), single-leg counts, 200-character excerpts, and (via `find_unjudged()`) every top-5 hit no verdict covered. Those 117 hits were judged into `eval/verdicts/015b-model.json`. The human-readable worksheet is `015b-hybrid.md`.
- `eval/score.py` -> `load_verdicts()`: merges the 014b and 015b verdicts. A key with two different marks raises an error instead of "last file wins".
- `metrics()`: a pure function from "top-5 marks per question" to hit@5, precision@1, MRR@5 and the coverage counts. Pure functions are easy to test.
- `regressions()` lists questions fusion lost or rescued; `r_chunk_ranks()` shows where each relevant chunk sat in each list; `keyword_contribution()` splits fused slots by supplying leg; `overlap_table()` groups results by overlap.
- `verdict_prose()` reads the constants from the data instead of typing them, so the written conclusion cannot drift from the numbers. Its wording is deliberately cautious ("not better", not "hurt").

## The numbers
Over the 20 scored questions:

| mode | hit@5 | precision@1 | MRR@5 |
|---|---|---|---|
| vector (baseline) | 9/20 | 5/20 | 0.327 |
| keyword alone | 6/20 | 3/20 | 0.202 |
| fused | 7/20 | 5/20 | 0.292 |

By language, fusion never wins: `ne` 5/9 for both vector and fused; `rn` 2/5 vector against 1/5 fused; `en` 2/6 against 1/6. Fusion **lost q02, q07, q14** and **rescued q01**.

Of the 100 fused top-5 slots:
- **66 both-legs**: only **6** marked `r`, 32 `p` (so 28 `n`).
- **19 vector-only**: 4 `r`.
- **15 keyword-only**: only **1** `r`, 2 `p`, and **12** `n`.

**7 chunks marked `r` that sat in vector's top 5 are absent from the fused top 5** (q02, q03, q04, q07, q14 with two, q19).

hit@5 by overlap group (how many chunks both legs returned): overlap 0 (4 questions) vector 2/4, fused 2/4; overlap 1-4 (5 questions) vector 1/5, fused **0/5**; overlap 5+ (11 questions) vector 6/11, fused 5/11.

The 117 new marks came out r=7, p=37, n=73. For contrast, 014b's 105 vector-only marks were r=15, p=34, n=56. So the hits keyword and fusion newly surfaced were relevant 6% of the time, against vector's 14%.

## Why it failed: two separate causes
**1. The constants made fusion agreement-first.** As 015b-2 warned, at `RRF_K=60` and `FUSE_FETCH=30` the worst both-legs score (`2/90` = 0.0222) beats the best single-leg score (`1/61` = 0.0164). Every chunk both legs returned outranks every chunk only one returned. So the fused top 5 is mostly "where the legs agree", and agreement did not track relevance: only 6 of 66 both-legs slots are `r`. Worse, it discarded right answers. **q14's two relevant chunks were vector ranks 1 and 4 but keyword ranks 16 and 20**, and agreement-weighting dropped them out of the top 5. The hybrid did not fail at finding things; it failed at *not throwing away what vector already had right*.

**2. `ts_rank` has no IDF, so common words win.** The keyword leg for q09 ("rastriya parichaypatra ko lagi kun office jane parchha") was made entirely of **procurement tender notices**, because "office" is common and tender boilerplate repeats "Name of the Office:". Three reached the fused top 5, one at rank 1. q18 ("register a private limited company") matched `PVT. LTD.` in page after page of recruitment-agency name lists. q19 ("birth registration in my municipality") pulled a customs bonded-warehouse form and a right-to-information request form into fused ranks 2 and 4.

**Part corpus problem, part not.** About a quarter of the keyword leg's top-5 slots (22 of 95) are document categories CLAUDE.md's own "Skip" rule already excludes (tender notices, press releases, annual/progress reports, firm name lists), and 21 of those 22 are marked `n`. The queued cleanup step will remove that part. But over half of the remaining `n` marks are *legitimate* government documents ranked wrongly (a consular handbook surfacing for a driving-licence question). That is the IDF problem, and cleanup will not touch it.

**Keyword did win once.** q10 ("PAN number online kasari banaune") is where keyword genuinely won: three relevant chunks, including the page with the actual OTP registration flow, which vector had missed. The idea is not worthless; this recipe on this corpus did not capture it.

## The honesty sections
**Coverage.** `score.py` treats an unjudged hit as *unknown*, never as a miss. It counts it in a coverage line and flags every affected number INCOMPLETE (`*`). Here is why that matters, in numbers. Counting only the marks that existed *before* the 117 were judged (014b's vector-only verdicts), each mode's top 5 carried this many unjudged hits:

- vector: 7 of 100 (7%)
- keyword: 84 of 95 (88%)
- fused: 53 of 100 (53%)

If a missing label had defaulted to "not relevant", the modes would **not** have been penalised equally: 88% of the keyword leg's slots would have been marked irrelevant by default, against 7% of vector's. The table would have confidently said keyword search is terrible and fusion mediocre, which is the same conclusion this step actually reached, but as an artifact of which hits happened to have been judged in an earlier step, not as a fact about retrieval. A number that cannot disagree with you is not evidence. That is the real reason the 117 hits had to be judged *before* any number was computed. Because `score.py` refuses to guess, the **100% coverage** figure for all three modes is meaningful rather than decorative: no figure rests on an unjudged hit, and the script would have said so loudly if one did.

**Reproducing the baseline.** Vector reproduced 014b's 9/20 and 5/20 exactly, even though 4 questions' (q09, q11, q17, q18) vector top 5 differed from the set 014b judged. That is explained by `ef_search` (40 at k=5, 60 at depth 30). It is reported, not "fixed".

**The sensitivity that bounds the finding.** The three questions fusion lost are exactly the ones where borderline `p`-versus-`r` calls decide the outcome. q07's only relevant chunk is a **014b** mark: a Passport Brochure fee-by-mission list, a stretch as an answer to "passport kasari banaune". Had it been marked `p`, fused would be 8/20 against vector's 9/20, not 7/20. **The direction of the finding survives every plausible flip; its size does not.** A 20-question set judged by one model can show that fusion is not clearly better. It cannot say by how much. Both verdict sets are model-judged and not human-verified.

**A correction review caught.** The verdict file's provenance first said marks were judged from 300 characters, but the committed results JSON stores a 200-character excerpt, so the committed file cannot show everything the judge read. The provenance now records both numbers and the gap.

## Alternatives and decisions
- **Vector stays the default.** A finding recorded, not a revert.
- **The fusion code stays.** It is correct and tested, and 015c needs it to fuse *query variants* (passport / राहदानी / rahadani), where both inputs are vector-quality and agreement-weighting is appropriate rather than harmful.
- **No constant sweep.** With 20 questions one question moves a rate by 5 points, so tuning `RRF_K`/`FUSE_FETCH` now would fit noise. Step 017's 50+ question set is the place, picking constants on one split and confirming on a held-out split.
- **No per-document cap yet**, for the same reason.

## Try it yourself
`python -m eval.score` reads JSON only and needs no database. But `eval/reports/015b-hybrid.*` and `eval/reports/015b-scores.md` already exist, and the tools refuse to overwrite them. That refusal is deliberate: they are a measured result that 117 hand-written verdicts point at. So send output to a temporary path with `--out`.
```powershell
.venv\Scripts\Activate.ps1
python -m eval.score --out "$env:TEMP\my-scores.md"
Get-Content "$env:TEMP\my-scores.md" -Encoding UTF8 | Select-Object -First 40
python -m pytest -q
```
Expected: three coverage lines at 100%, the headline table above, "Reproduces: **yes**", and the lost/rescued lists. The committed report is `eval/reports/015b-scores.md`. The full suite finished at 1563 passed, 1 skipped; `ruff check .` has one finding, pre-existing, in a file this step did not touch. Re-running retrieval itself (`python -m eval.run_retrieval --mode hybrid --out "$env:TEMP\h.md"`) needs the local database and query-vector cache, and also writes `h.json` beside it.

## Problems we hit
- The provenance mismatch (300 vs 200 characters), above.
- Four questions whose vector top 5 differed from 014b's judged set (explained by `ef_search`).

## What's next
**015c**: the trilingual alias table (passport / राहदानी / rahadani) fused as extra *query variants* through 015b-2's machinery. It is the only thing that can reach q08, whose keyword leg is empty not because term selection failed — it picks four terms — but because no chunk contains the Latin-script spellings: `nagarikta` matches 0 chunks where `नागरिकता` matches 712. Then the **corpus cleanup**, which will remove the ~17% of the index that is Preeti-damaged or annual/progress-report chunks, plus the tender and procurement notices CLAUDE.md already says to skip. After that, fusion is worth re-measuring, because today's verdict was reached on a corpus that violates the project's own skip rules.

## Check your understanding
1. Why does `score.py` count an unjudged hit as "unknown" instead of "not relevant"?
2. q14's two relevant chunks were vector ranks 1 and 4. Why did fusion drop them from the top 5?
3. Fused hit@5 was 7/20 against vector's 9/20. Can we conclude fusion is worse by exactly two questions?

<details>
<summary>Answers</summary>

1. A missing label is a gap in the measurement, not a verdict. Defaulting to "not relevant" would hit modes very unevenly (before the 117 were judged: 88% of keyword slots unjudged against 7% of vector's), manufacturing the conclusion we already believed. Reporting coverage and flagging INCOMPLETE keeps the number able to disagree with us.
2. Their keyword ranks were 16 and 20, so they were weak in the keyword list. At these constants any chunk found by both legs outranks any chunk found by one, so chunks that merely sat in both top-30s beat them, even though most such chunks were not relevant.
3. No. One model judged 20 questions, and borderline `p`/`r` calls decide the three lost questions (flipping q07 alone gives 8/20). The direction (fusion is not better) is robust; the size of the gap is not.
</details>
