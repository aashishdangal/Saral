# 017k-2 – Promoting answer_v2 to the default prompt

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We compared the old answer prompt (`answer_v1`) with the new one (`answer_v2`) on the 21 smoke questions, judged every served claim by hand, and checked the results against a rule we wrote down first. The rule was met, the developer approved, and `PROMPT_VERSION` in `rag/answer.py` is now `"answer_v2"`. v1 stays in `PROMPT_VERSIONS`, so rollback is a one-line change. Suite: 2120 passed, 2 skipped. Review: APPROVE.

## Why we did it
[017k-1](017k1-prompt-v2-and-a-noisy-ab.md) built v2 but the comparison was too noisy to trust. [017k-0](017k0-temperature-and-run-noise.md) fixed the noise with temperature 0, and [017l](017l-one-repair-retry.md) added the repair retry. Now both prompts could be compared fairly, with the retry on for both.

## New concepts
- **Decision rule fixed before the runs:** if you pick the pass mark after seeing the numbers, you will unconsciously pick one your favourite passes. So we wrote the rule first. Here: promote v2 only if (1) 0 ungrounded or recombined served claims; (2) v2's grounded claims >= v1's; (3) no more `x`/`p` than v1, unless each extra is explained; (4) v2's statuses are identical across two runs.
- **Verdict letters:** `g` = grounded (fully right), `p` = partly right (true but drops a condition), `x` = wrong or off-target for the question, `u` = ungrounded (not in the source), `w` = wrongly paired numbers, `m` = missed (the system refused something it could have answered).
- **Carrying verdicts across identical claims:** the same claim text gets the same verdict in every run, so we judged 41 distinct claims, not one per run. Refusals and rejected claims are left `null` on purpose, since nothing was served to judge (except q01/q06 under v1, marked `m`).
- **Promotion with rollback:** changing the default is cheap only if undoing it is cheap. The old version stays registered.
- **Grounding vs correctness:** the validator checks that a claim is consistent with the source text, not that the source itself is correct. See the q06 finding below.

## How it works
- `rag/answer.py`: `PROMPT_VERSION = "answer_v2"`. `PROMPT_VERSIONS` still lists v1 too.
- `tests/test_answer.py`, `tests/test_ask.py`, `tests/test_api.py`: tests that pinned v1 as the default now expect v2, with no assertion weakened. A new API test proves `/ask` builds its prompt from v2, using a fake provider (no model call).
- Verdicts live in `eval/verdicts/017k2-v1-retry-claims.json`, `017k2-v2-run1-claims.json`, `017k2-v2-run2-claims.json`. Reports are in `eval/reports/`.
- Setup for all runs: temperature 0, repair retry on, alias retrieval, no cache, index 8,374 documents / 29,786 chunks.

## Results
| Arm | Answered | Served claims |
|---|---|---|
| v1 + retry (once, the 017l run) | 3 | g8 p3 x3 |
| v2 + retry, run 1 | 5 | g16 p6 x3 |
| v2 + retry, run 2 | 5 | g13 p4 x3 |

`u` and `w` were 0 everywhere. v2's statuses were identical on 21/21 questions across the two runs. But the claim text and counts differed (25 vs 20 claims). Temperature 0 gives repeatable *statuses*, not identical *wording*.

Per question:
- **q01 (national ID documents):** v2 answers (g4 p1); v1 refused over one quoted-span slip. The `p` drops the condition "only if your address differs from your citizenship".
- **q06 (PAN):** v2 answers (v1 refused). One `p` serves a garbled word, "इग्नट". That is the model's rendering of legacy-font junk in IRD FAQ chunk 246, where the source meant "Print Out". The validator passed it because the span was copied faithfully from a broken source.
- **q10:** g8 in every arm, but every arm stops at "Submit" and never serves the last step (print and take documents to the tax office). A completeness gap in the answer.
- **q13:** x3 in every arm (employer-facing steps, not the user's). v2 even split "password and SSID" into its own claim.
- **q14:** p3. Pairings are right, but "On-Arrival" is dropped.
- **q03:** still rejected for the minors' rows. The repair did not drop the "under 10" qualifier, which is the safe outcome.

## Reading our own rule honestly
(1) passed. (2) passed: 16 and 13 against 8. (4) passed. **(3) passed only through its "explained" clause, not its numbers.** `x`+`p` went from 6 to 9 and 7. Each extra was explained: mostly one table split into several claims (q14 times 3), and q06, which v1 had refused (a refusal can't be wrong, but it is not helpful either). Say that plainly; do not claim the numbers alone passed.

## Alternatives we didn't choose
- **Keep v1:** safe, but 3 answers against 5, with the same x count.
- **Promote on one run:** run-to-run wording differs, so we required two runs with identical statuses.
- **Delete v1 after promotion:** we would lose one-line rollback.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_answer.py tests/test_ask.py tests/test_api.py
Select-String -Path rag\answer.py -Pattern 'PROMPT_VERSION'
```
Expect all tests to pass, and the grep to show `answer_v2` as the default.

## Problems we hit
The reviewer's teaching point: the garbled "इग्नट" in q06 shows that a grounding validator checks consistency with the source, not that the source is correct. CLAUDE.md's Preeti/legacy-font rule says cleaning must come before answer evaluation. So fixing IRD FAQ chunk 246 is a **hard gate before deploy 023**.

## What's next
Fix chunk 246 (first measure how many chunks share the HTML legacy-font pattern), then the hosted DB reload, then deploy 023.

## Check your understanding
1. Why was the decision rule written before the runs?
2. Rule 3 passed. Was that because v2 had fewer `x`/`p` than v1?
3. Why can a faithfully copied quote still be a bad answer?

<details>
<summary>Answers</summary>

1. So the threshold could not be bent to favour v2 after seeing results.
2. No. v2 had more (9 and 7 against 6). It passed only through the "unless each is explained" clause, and we said so.
3. The validator only checks the quote against the source. If the source text is itself garbled (legacy-font junk), the quote is faithful but wrong. Clean the data first.
</details>
