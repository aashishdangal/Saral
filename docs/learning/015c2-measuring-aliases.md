# 015c-2 – Measuring aliases: a small gain, and a correction to our own first result

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

> **The honest shape of this step:** it worked, the result is small, and the first version of the result was wrong because of one of our own relevance marks. The correction is the most useful thing in the step, so it has its own section below.

## What we did
We wired [015c-1](015c1-alias-table.md)'s query variants into search. `variant_search()` in `rag/search.py` builds one RRF leg per variant and fuses them with 015b-2's `fuse()`. `eval/run_retrieval.py --mode alias` runs three modes per question, `eval/score.py` was generalised to score whatever modes a results file holds, and the planner judged the 34 newly surfaced hits into `eval/verdicts/015c-model.json`.

Result: aliases help a little. hit@5 goes from 9/20 to 10/20 with vector legs only. That is **one question**, not enough to confirm anything at this sample size.

## Why we did it
015c-1 built a vocabulary table but nothing called it, and ended by promising a measurement against vector-only's 9/20. Pipeline position: crawl -> process -> embed -> **retrieve (aliases measured)** -> answer -> website. Keeping the measurement separate from the building is the habit from [015b-3](015b3-measuring-fusion.md): a change is not an improvement until it is measured.

## New concepts
- **One RRF leg per query variant.** Before, fusion merged two lists from two *methods* (vector, keyword). Now each variant of the question gets its own list: `vector:0` (the original), `vector:1`, `vector:2`, and with keyword on, `keyword:0..2`. Example: q09 has an original and two rewrites, so `alias_vector` fuses 3 lists.
- **Why variant agreement is weaker evidence.** 015b-2 showed that at `RRF_K=60` and `FUSE_FETCH=30` a chunk found by two legs scores at least `2/90`, beating any one-leg chunk's best `1/61`. More legs make that stronger. But two variants of one question are near-duplicates, so they often return the same chunks for boring reasons. A vector leg and a keyword leg agreeing is independent evidence (different methods). Two rewrites agreeing is cheap. More legs means more cheap agreement, which matters when reading the numbers below.
- **Baseline measured in the same run.** The `vector` mode (original query only) is produced in the same pass as the alias modes, with the same database, cache and `ef_search`. 015b-3 had to explain a baseline taken at a different depth; this step cannot have that problem.
- **Primary denominator.** 10 of the 20 scored questions are Devanagari and get exactly one variant, so they *cannot* change. Only q07-q16 and q18 (11 questions) can differ. Reporting only "x/20" dilutes a real effect with questions that were never in play, so both are shown.
- **Single-variant guarantee as a mechanical check.** For each one-variant question, `alias_vector`'s top 5 must equal `vector`'s first five on `(source_url, chunk_index)`, in order. `build_alias_json()` raises instead of writing the file if that ever fails. It held for all 10.
- **Coverage as correctness.** Same as 015b-3: an unjudged hit is "unknown", never "not relevant". Coverage is **100%** on all three modes, so no number rests on an unjudged hit.

## How it works
- `rag/search.py` -> `variant_search(conn, query, k, *, vecs, include_keyword, variants=None)`: for each variant index it runs `vector_search`, and (if enabled) `keyword_search` on that variant's text, then calls `fuse(legs, limit=k)`.
  - It takes the variant texts **and** their vectors as arguments, so the text that was embedded and the text that was searched cannot drift apart. A check rejects vector indexes outside the variant list.
  - An empty keyword leg is **skipped**, not passed in as an empty list, so `FusedHit.ranks` names only legs that contributed.
  - Vector legs are added first, so `vector:0` wins best-rank ties. `fuse()` still never reads `Hit.score`.
- `eval/run_retrieval.py` -> `run_alias()` / `build_alias_json()`: one pass, one connection; writes `eval/reports/015c-alias.json` and `.md`, including per-concept firing counts.
- `rag/aliases.py` -> `AliasTable.matched_concepts()`: a new public method, so the harness stops reaching into `_split_runs` and `_matches`. It shares one tokeniser with `expand()`, so the counts cannot drift from what expansion does.
- `eval/score.py` -> `infer_modes()`: scores whatever modes the file contains, instead of a hard-coded triple. Regenerating the 015b report afterwards gave SHA-256 `f86ff768...`, identical to the committed one. That is how we know the generalisation changed no existing number.

## The numbers (corrected)
Over the 20 scored questions (q21, `not-in-corpus`, excluded as before):

| mode | hit@5 | precision@1 | MRR@5 |
|---|---|---|---|
| vector (baseline) | 9/20 | 5/20 | 0.327 |
| alias_vector | 10/20 | 6/20 | 0.375 |
| alias_hybrid | 10/20 | 5/20 | 0.331 |

On the 11 questions that can differ (q07-q16, q18): hit@5 4/11, 5/11, 5/11; precision@1 2/11, 3/11, 2/11; MRR 0.245, 0.333, 0.253.

By language: `ne` is 5/9 in all three modes (identical by construction). `rn` goes 2/5 -> 3/5 -> 3/5. `en` is 2/6 in all three, **but English MRR@5 slips from 0.250 to 0.222 under `alias_vector`**. So "loses nothing" is true of hit@5 and precision@1 and false of English MRR.

- `alias_vector` rescues **q09** and loses nothing on hit@5.
- `alias_hybrid` rescues q01 and q09 but loses q02: same 10/20, worse precision@1 and MRR.
- The 34 new marks are r=6, p=17, n=11.

## The correction: our first result was wrong
The first version of this result was **11/20, rescuing q08 and q09**. It rested on one mark. The planner had marked q08's chunk 4 of `नेपाल-नागरिकता-नियमावली-२०६३` as `r`, judged, like all the marks, from **300 characters** of a chunk that is **1,914 characters** long. The reviewer read the whole chunk and found what the excerpt cut off: the provision requires applying to the Chief District Officer **"संविधानसभाको निर्वाचन हुनुअगावै"**, meaning before the Constituent Assembly election, a window that closed around 2008. It lists residence evidence and the *sarjamin*/*sanakhat* witness-attestation fallback, but as an answer to "how do I get a citizenship certificate" **today** it sends a citizen down an expired route. CLAUDE.md says a wrong answer costs a real person time and money, so that is worse than unhelpful. The mark was also **inconsistent with the planner's own scale**: chunks 0, 13 and 23 for the same question were marked `p` for equally related content.

Downgraded to `p`, the gain fell from two questions to one, and from 11/20 to 10/20. Three lessons:
1. **A result is only as strong as its weakest judgement call.** When a handful of subjective labels carries a finding, show the result with and without the doubtful one, and say how many questions it really covers.
2. **Judge from the full text, not an excerpt.** The character limit did not merely risk the error, it caused it.
3. **A borderline label that happens to support your hypothesis deserves more scrutiny, not less.** It was the label we liked that was wrong.

## What the small gain does and does not mean
One question out of 11 expandable, where one question moves a rate by about 9 points, is **not distinguishable from noise**. The honest statement: *directionally positive, consistent with the mechanism, too small to confirm at n=11.* What is solid:
- **q09's rescue is real**, verified from the full chunk: the National ID department's own notice naming the **77 district and 42 area administration offices**, now at fused rank 1. Its date is OCR-garbled, so its currency is unverified and a user-facing answer should carry a staleness caveat.
- **The mechanism works as designed.** q08's keyword legs are `{keyword:0: 0, keyword:1: 30, keyword:2: 30}`: the Romanized original matches nothing, both variants fill the fetch depth. That is exactly what the alias table was for, even though those hits did not become a measured win.
- Precision@1 and MRR both improve, so ordering got better even where hit@5 did not move.
- The Devanagari guarantee held (above).

## Why `alias_hybrid` is not better
Adding keyword legs loses q02, gains q01, and nets the same hit@5 with worse precision@1 and MRR. That repeats 015b-3 on a different leg arrangement. **A hypothesis, not a finding:** `keyword:0` runs the *Romanized original* against a Devanagari corpus, returns low-signal hits, and carries the same weight as the good legs. Dropping `keyword:0` for non-Devanagari queries would test it; we have not.

## Design points recorded
- Per-concept firing counts answer 015c-1's open question: `office` fired on exactly one question (q09, the rescue) and `online` on one (q10). Two of the 21 concepts never fired. That is thin evidence either way, so it is recorded, not acted on.
- **A results file must match its generator.** The JSON schema changed mid-step, so the committed file was regenerated and all 34 verdict keys re-verified to align. A report produced by older code is a different experiment.

## Alternatives we didn't choose
- **Tune `RRF_K`, `FUSE_FETCH`, a per-document cap, or Devanagari-to-English expansion now.** At 20 questions judged by one model, a 2-point change cannot be resolved; tuning would fit noise.
- **Report only x/20.** It hides that half the set was incapable of change.
- **Keep the 11/20 because the mark was "defensible".** It was inconsistent with its own scale and described an expired procedure.

## Try it yourself
This reads JSON only and needs no database. `eval/reports/015c-alias.*` and `015c-scores.md` already exist and the tools refuse to overwrite them without `--force`, which protects a measured result that 34 hand-written verdicts point at. So always send output to a temporary path with `--out`.
```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -m eval.score --results eval/reports/015c-alias.json --verdicts eval/verdicts/014b-model.json eval/verdicts/015b-model.json eval/verdicts/015c-model.json --out "$env:TEMP\scores.md"
Get-Content "$env:TEMP\scores.md" -Encoding UTF8 | Select-Object -First 40
```
Expected: three coverage lines at 100%, the headline table above, and "Reproduces: **yes**". Checks recorded: suite **1608 passed, 1 skipped**; `ruff check .` shows only the long-standing `BLE001` elsewhere; scoring is byte-reproducible across runs.

## Problems we hit
- The q08 mark, above: the biggest problem and the most useful one.
- The schema change mid-step that forced regenerating the results file.

## What's next
**Stop tuning retrieval and build what a citizen sees.** 016 is answer generation with citations and "I don't know", then 017's 50+ question eval set, then the website. A dedicated retrieval-tuning step comes **before deployment**, after the corpus cleanup: 22 of the keyword leg's 95 top-5 slots are document categories CLAUDE.md's own Skip rule already excludes, so tuning on that corpus would be tuning on noise.

## Check your understanding
1. Why is "10/20 against 9/20" a weaker statement than it looks, and which denominator is more honest about the effect?
2. Why is agreement between two query variants weaker evidence than agreement between a vector leg and a keyword leg?
3. The q08 mark was wrong. What two things went wrong, and what would have caught it earlier?

<details>
<summary>Answers</summary>

1. It is one question, and one question moves a rate by about 9 points on the 11 that could change, so it is not distinguishable from noise. The 11-question denominator is more honest because the other 10 (Devanagari, one variant) cannot change, though it also shows the small size of the gain (4/11 to 5/11).
2. Variants are near-duplicates of one query, so they often retrieve the same chunks for shallow reasons. The two methods fail differently, so their agreement is independent. More variant legs mean more cheap agreement, which the `2/90` versus `1/61` property rewards heavily.
3. The judge saw only 300 of 1,914 characters, so it missed that the provision applies before a Constituent Assembly election that has long passed; and the mark disagreed with the planner's own `p` marks on equally related chunks. Judging from full text, and showing the result with and without any borderline label that supports the hypothesis, would have caught it.
</details>
