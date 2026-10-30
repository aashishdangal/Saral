# 017p – Answer prompt v3: tried, measured, not promoted

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
On the local site, "How do I get passport?" abstained, and some English answers had Nepali fragments in them (for example "रु. थप ७,०००।-"). We wrote a new prompt, `rag/prompts/answer_v3.md`, to fix both, and measured it against v2 using a pass mark fixed beforehand. **v3 failed, so v2 stays the default.** v3 is registered in `PROMPT_VERSIONS` in `rag/answer.py` as a measured variant, and switching to it is a one-line change. A test in `tests/test_answer.py` pins exactly which lines differ from v2.

## Why we did it
Two causes were found in v2:
- **Rule 3 ("no partial answers")** made the model refuse. The sources describe ordinary, fast-track, official and online passport routes, but no single page summarises them. So it abstained.
- **Rule 5 ("copy numbers exactly as the source writes them")** made it paste Nepali text around the numbers into English answers.

## New concepts
- **Prompt version:** the prompt is a versioned file (`answer_v2.md`, `answer_v3.md`). A new version is a new file, so we can compare old and new.
- **Line-diff test:** a test that compares v3 to v2 line by line and fails if anything changed except the lines we meant to change. This stops accidental edits.
- **Skeletal answer:** an answer that is technically not a refusal but is too thin to act on. Example: "apply at your district office" with no documents, fees or steps.
- **Regression:** something that worked before and broke because of an unrelated change.

## How it works
v3 is v2 with two rules changed, plus one added example row:
- **Rule 3 narrowed:** for a "how do I" question with several routes, answer the ordinary citizen route if the sources fully cover it, and only name the other routes. Never present an officials-only route as the general answer.
- **Rule 5 reworded:** digits may be in either script. In an English answer, translate the words around the number. If the source writes a number only as a word, keep that word and never drop it. We cannot turn it into "2" or "two", because the validator (rules 5 and 7d) would reject a number that is not in the source.
- `rag/answer.py` → `PROMPT_VERSIONS`: registers v3. The default stays v2.

## Decision rule (fixed before the runs)
Same style as [017n](017n-retrieval-depth.md). v3 is promoted only if all hold: (1) 0 ungrounded or recombined claims; (2) grounded claims at least as many as v2; (3) no unexplained new `x`/`p` verdicts; (4) v3 statuses identical across two runs; (5) the passport question answered in at least 2 of 3 phrasings.

## Results
Setup: temperature 0, repair retry on, k=5, no cache. 21 smoke questions plus 3 passport phrasings (p01-p03).

| Run | Answered | Claims |
|---|---|---|
| v2 | 5 | 27 |
| v3, run 1 | 5 | 30 |
| v3, run 2 | 5 | 16 |

- **Stability failed.** v3 agreed with itself on only 22 of 24 questions (q13 and p02 flipped).
- **Regression.** q01 (National ID documents) was a grounded 5-claim answer in v2. In both v3 runs it was lost (`span_not_in_cited`).
- **Passport "worked" but was thin.** v3 answered 3 of 3 phrasings in run 1 and 2 of 3 in run 2, so rule 5 passes. But the answer to "how do i get passport?" had only 2 claims: apply at the district administration office that issued your citizenship, and a fast-track service exists. There were no documents and no steps, and a Nepali word ("इलाका") was still in the English text.
- **Language mixing barely moved.** English claims with Devanagari outside numbers: v2 0 of 12, v3 1 of 20 and 1 of 8.

We did not draft claim verdicts, because the rule had already failed on stability and the regression.

## Alternatives we didn't choose
- **Promote v3 because passport now answers:** a two-claim answer is not the help a user needs, and it cost us q01.
- **Keep adding rules to v3:** each rule moves every answer, not just the target.
- **Delete v3:** kept, because a measured variant is evidence.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
Get-ChildItem eval\reports\017p-*.jsonl | Select-Object Name, Length
Compare-Object (Get-Content rag\prompts\answer_v2.md) (Get-Content rag\prompts\answer_v3.md)
```
Expect the report files, and a short list of differing lines (rules 3 and 5, and the example row).

## Problems we hit
Rule 5 could not be fully fixed by wording. The validator only accepts numbers it can find in the source, so the prompt cannot ask for a translation of a word-number.

## What's next
The passport how-to probably needs **retrieval** to surface the ordinary e-passport procedure (`process/-12`, chunk 2), not more prompt rules. After that: 019 (the site), the hosted DB reload, then 023 (deploy).

## Check your understanding
1. Why was "passport answered 3 of 3" not enough to promote v3?
2. Why did we keep the source's word for a number written in words instead of writing "2"?
3. Relaxing a refusal rule gave a two-claim answer, not a good one. What does that suggest the real problem is?

<details>
<summary>Answers</summary>

1. Stability failed (22/24 agreement) and q01 regressed in both runs. Fixes elsewhere do not cancel regressions, and the passport answer was skeletal.
2. The validator rejects numbers not found in the source (rules 5 and 7d), so a converted number would be flagged as ungrounded.
3. The model was not missing permission to answer, it was missing the right passage. Retrieval must surface the ordinary procedure.
</details>
