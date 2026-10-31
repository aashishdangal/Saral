# 017q – Ordinary-passport query variant: tried, measured, reverted

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-31

## What we did
"How do I get passport?" ranks the Official/Service/Diplomatic passport page 1st and the ordinary e-passport procedure (`nepalpassport.gov.np/process/-12`, chunk 2) 6th. Asking for an "ordinary passport" or "साधारण राहदानी" puts that chunk 1st or 2nd on its own. So we tried adding one extra query variant, the citizen default, when the question names no qualifier. We implemented it, tested it, and **reverted it: retrieval did not move at all.** What we keep is the evidence (see "Try it yourself").

## Why we did it
[017p](017p-answer-v3-not-promoted.md) ended with the conclusion that the passport how-to needs retrieval to surface the ordinary procedure, not more prompt rules. This was the cheapest retrieval fix we could think of.

## New concepts
- **Query variant (alias mode):** one question is searched under several wordings, and the results are merged. Variants are built from each concept's *first* spelling only (at most 3).
- **Best-score fusion:** each chunk keeps its single highest cosine score across all variants ([017b-3](017b3-max-score-fusion.md)). A chunk is not rewarded for appearing in many variants.
- **Qualifier:** a word that says which kind of thing is meant (कूटनीतिक, विशेष, सरकारी, official, diplomatic). If the question has one, we must not add the "ordinary" default.

## How it works (what we tried)
- The variant was added in code, not data. Making "साधारण राहदानी" the first spelling of the passport concept would turn "diplomatic passport" into a contradiction.
- It was added as ONE extra variant, and only when no qualifier appeared in the question. We checked that every qualifier word occurs in the corpus.

## Decision rule (fixed before the runs)
Keep it only if: chunk 2 enters the top 5 for p01-p03; p04 "How do I get a diplomatic passport?" keeps the diplomatic page first; the URL eval does not drop; no answer is lost.

## Results
- Chunk 2 stayed at rank 6/6/5. The top 10 was identical with the variant on or off.
- p04 was unaffected, as intended. URL eval unchanged (31/47, MRR 0.504).
- No newly served answer. Small differences in q10/q13/q14 are run-to-run wording (no passport in them).

**Why it did nothing:** with best-score fusion, the original wording already gives the official page, and other chunks of the same page, slightly higher best scores than the new variant gives chunk 2. A variant can only help a chunk that it scores *higher than every competitor scores on any variant*. Here it did not, so adding it cost one extra embedding per passport query for no gain.

## Alternatives we didn't choose
- **Keep it "just in case":** it costs an embedding on every passport query and changes nothing.
- **Make the ordinary spelling the first alias:** breaks diplomatic queries.
- **Change fusion to reward variant agreement:** a bigger change, and it would need the full 017b-3 comparison again.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
Get-ChildItem eval\reports\017q-*.jsonl | Select-Object Name, Length
Select-String -Path eval\questions\passport_phrasings.jsonl -Pattern "diplomatic"
```
Expect the two report files (`017q-smoke.jsonl`, `017q-passport.jsonl`) and the p04 line.

## Problems we hit
The stored `eval/reports/017-alias.json` (MRR 0.509) predates today's index changes. 15 questions' top-5 differ from it identically with the variant on or off, so that is drift, not 017q.

## What's next
A plain "how do I get a passport?" is exactly what the hand-curated, human-verified passport **service page** is for (the 020 template). The ask box can link to it, which is more reliable than fighting the ranking.

## Check your understanding
1. Why can adding a query variant fail to move a chunk up under best-score fusion?
2. Why did we put the default in code instead of making it the first spelling in the data?
3. Is a reverted change a failed step?

<details>
<summary>Answers</summary>

1. Each chunk keeps only its best score. The variant helps only if it scores the target higher than every competitor scores on any variant, and here it did not.
2. The first spelling is used for every passport query, so "diplomatic passport" would be expanded into "ordinary passport", a contradiction.
3. No. We fixed the pass mark beforehand, measured, and learned why the idea cannot work. Reverting avoids paying for code that does nothing.
</details>
