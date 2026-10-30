# 017n – Does giving the model 8 sources instead of 5 help?

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We tested one cheap idea: send the answer model 8 retrieved sources instead of 5 (`k = 8` instead of `k = 5`). We wrote the pass mark first, ran k=5 once and k=8 twice on the 21 smoke questions, and checked the result. The rule failed, so **k stays 5**. No code changed. The three reports are committed in `eval/reports/` as evidence (`017n-k5.jsonl`, `017n-k8-run1.jsonl`, `017n-k8-run2.jsonl`).

## Why we did it
[017d-2](017d2-ocr-back-into-the-index.md) put the SSF registration procedure and the National ID Rules back into the index. But for the questions they should answer, they ranked 7th to 11th, and only the top 5 go to the model. The cheapest fix is to widen the window. Cheap to try, so we measured before believing it would work. The setup matched [017k-2](017k2-promoting-answer-v2.md): `answer_v2`, temperature 0, repair retry on, no cache. We re-ran k=5 fresh because 017m-2 and 017d-2 had changed the index. It differed from the 017k-2 run only where expected (q06 now abstains after the 017m-2 repair; q13 wording varies).

## New concepts
- **k:** how many retrieved chunks are pasted into the prompt. Example: k=5 means the model reads 5 chunks, however many exist.
- **Precision vs recall:** recall is "did the right source make it in?"; precision is "how much of what we sent is useful?". Raising k can raise recall but adds noise and sometimes sources that disagree.
- **Crowding:** one document filling several slots. Extra slots often go to more chunks of the *same* document, not new ones.
- **Stability as a requirement:** the same question, same settings, should give the same answered/abstained status. If it flips, we cannot trust or test the system.
- **"In the context" is not "answered":** a source can be in the prompt and still not contain the answer.

## Decision rule (fixed before the runs)
k=8 becomes the default only if all four hold: (1) 0 ungrounded or recombined claims; (2) at least as many grounded claims as k=5; (3) no unexplained new `x`/`p` verdicts and no new conflicting-source refusals; (4) statuses identical across the two k=8 runs.

## Results
| Run | Answered | Claims | Mean latency |
|---|---|---|---|
| k=5 | 4 | 18 | 2.6 s |
| k=8, run 1 | 4 | 18 | 3.2-3.8 s |
| k=8, run 2 | 5 | 27 | 3.2-3.8 s |

Offline URL eval on 66 questions: hit@5 was 31/47, hit@8 was 32/47 (one more). But questions crowded by 3+ chunks of one document went from 19 to 37.

**Rule 4 failed.** Two identical k=8 runs agreed on answered/abstained for only 18 of 21 questions (q06, q13, q20 flipped). More context made the answer-or-abstain decision less stable, even at temperature 0. We did not draft claim verdicts, since the rule had already failed.

**The target was not fixed either.** q05 had the SSF registration chunk (chunk 8, rank 7) in its k=8 context and still abstained, saying the sources do not clearly cover the process. That chunk is probably a definitions or schedule part, not the registration steps. Retrieval found the right document; it did not find the right passage.

## Alternatives we didn't choose
- **Adopt k=8 anyway** because hit@8 is one higher: one extra hit does not outweigh instability.
- **Pick the winner after seeing numbers:** this is why the rule was written first, as in 017k-2.
- **Larger k (10+):** crowding already doubled at 8, and a bigger prompt costs latency and free-tier quota.

## Try it yourself
```powershell
Get-ChildItem eval\reports\017n-*.jsonl | Select-Object Name, Length
Get-Content eval\reports\017n-k8-run1.jsonl -TotalCount 1
```
Expect three files and one JSON record per line. Compare each question's status between the two k=8 files to find the three that flipped.

## Problems we hit
None. A failed experiment that was recorded is a result: next time someone suggests "just raise k", the answer and the evidence exist.

## What's next
Finish 019 (the site), the hosted DB reload, then 023 (deploy). Better passage-level retrieval for q05 can be revisited later, but not by widening k.

## Check your understanding
1. Hit@8 was higher than hit@5. Why was that not enough?
2. Why does the stability rule matter even at temperature 0?
3. q05 had the right document in context and still abstained. What does that tell us?

<details>
<summary>Answers</summary>

1. Only one more hit, while crowding nearly doubled and the answered/abstained decision flipped on 3 of 21 questions between identical runs.
2. Temperature 0 makes wording nearly repeatable, but a bigger prompt still changed the decision. If identical runs disagree, we cannot test or trust the system.
3. Having the source in the context is not the same as having the answer in the context. The retrieved chunk was likely the wrong part of the document.
</details>
