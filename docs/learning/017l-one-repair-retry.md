# 017l – One repair retry when the validator rejects an answer

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
When the validator rejects a model answer because of specific problems, `rag/ask.py` now asks the model once more. The second prompt contains the original prompt, the model's previous answer, and the list of problems. The new answer goes through the same validator. If it fails again, or the model gives up, the user gets the usual "I'm not sure" abstention. Suite: 2119 passed, 2 skipped. ruff is clean. Review: APPROVE.

## Why we did it
[017k-0](017k0-temperature-and-run-noise.md) showed that the biggest cost was the all-or-nothing rule: one inexact quoted span rejects a whole good answer. The developer chose between three options on 2026-10-30:
- **A:** keep all-or-nothing.
- **B:** serve only the claims that pass.
- **C:** retry once with the validator's problems fed back.

C was chosen. It keeps the rule that every served claim is checked, and gives the model a fair second chance.

## New concepts
- **Validator-guided repair:** you show the model exactly what was wrong ("claim 2: quoted span not found in the source") and ask it to fix that. Like a teacher returning an essay with margin notes.
- **Bounded retry:** a fixed maximum number of tries (here 2 model calls total), written as plain straight-line code, not a loop. A loop that "tries until it works" can burn your free quota and make the user wait forever.
- **Goodhart's law:** when a measure becomes a target, it stops being a good measure. If the model is shown the checker's errors, it may learn to satisfy the checker rather than be faithful to the source. So repaired claims are judged by a person, not just counted as passes.
- **Quota and latency budget:** the free Gemini tier has rate limits, and the frontend gives up after 60 seconds. Every extra call spends both.

## How it works
- `rag/prompts/repair_v1.md` (versioned prompt): holds the original prompt verbatim, the model's previous raw answer, and the problem list, all labelled as data. It says: fix exactly these problems and change nothing else; all original rules still apply (sources only); if a claim cannot be fixed faithfully, remove it; if what remains no longer answers the question, abstain. It never says "make it pass the check".
- `build_repair_prompt`: fills in the template in ONE regex pass, so a placeholder-looking string inside a value (say, `{problems}` in a quoted source) is never expanded a second time. Problem details are cut to 200 characters in the repair prompt only.
- `rag/ask.py`: retries only when the decision is a rejection **with problems** (validator failures or unparseable output). A clean abstention is never retried, because "I'm not sure" is a correct answer, and a served answer has nothing to fix.
- The repaired answer goes through the **same** `decide_answer`, with the same retrieved hits and language. The model never grades its own fix. This was the reviewer's teaching point.
- The first call keeps `RetryingProvider` (up to about 14 s of backoff on rate limits). The repair call is a single attempt with no backoff, because two backoff chains plus a cold start could pass the 60 s timeout. Any `LLMError` on the repair, 429 included, turns the first rejection into an abstention (not a 503). A failed repair already degrades safely.
- `rag/answer_cache.py`: only served answers are cached. The key now includes `repair_v1`, next to prompt version and temperature, so old rows stop matching. Records and `AskResult` carry `attempts` and `first_problem_codes`; the API response shape is unchanged.
- Two older tests changed from "exactly one call on a rejection" to two. That is deliberate, since the behaviour changed. 15 new tests are in `tests/test_repair.py`.

## Measured result
Answer prompt v1, alias retrieval, temperature 0, no cache, 21 smoke questions (`eval/reports/017l-v1-retry.jsonl`). 5 questions were retried, 1 repair passed, 5 extra calls. Answered: 3 (q10, q13, q14), against 2 in both 017k-0 runs.

| Question | What happened |
|---|---|
| q14 (tourist visa fee) | First try: `too_many_numbers` + `ambiguous_number_reuse`. The repair split it into three claims (15 days $30, 30 days $50, 90 days $125). Passed. |
| q01 | Same one-span problem after the repair, so it abstains. The model cannot produce that exact span even when told what is wrong. |
| q03 (22 problems), q06 | After the repair the model chose to abstain. Honest, as the prompt asks. |
| q09 | Unparseable first, then `missing_key` again, so it abstains. |

Judging q14: the planner checked the full source chunk. The number pairings are correct, with 0 ungrounded and 0 wrongly paired claims. But all three are only partly right (`p`): they say "visitor visa fee" while the chunk's heading is "On-Arrival Visa Fees", and a visa from a mission abroad is a different route. That is the same verdict 016c gave. A pass from the validator is not the same as a fully correct answer.

## Alternatives we didn't choose
- **A, keep all-or-nothing:** safest, but 19 of 21 questions abstained.
- **B, serve only the passing claims:** more answers, but a partial answer can mislead (the missing claim might be the "except if..." part).
- **Retry in a loop:** burns quota and latency. One bounded attempt is enough to learn if repair helps.
- **Retry on "I'm not sure":** that is a correct output, not an error.
- **Let the model re-check its own repair:** it would be grading itself. Only the validator decides.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_repair.py
```
Expect 14 passed. They cover which decisions get retried, the call limit, a failed repair falling back to abstention, and the cache key.

## Problems we hit
The repair is not magic. 1 of 5 retries passed, and the one that did pass still needs a human to judge its wording. The risk is Goodhart's law, so the repair prompt never mentions passing the check.

## What's next
017k-2: compare v1+retry against v2+retry at temperature 0, then judge the answers by hand.

## Check your understanding
1. Why is the repaired answer checked by the same `decide_answer` and not by the model?
2. Why is a clean "I'm not sure" never retried?
3. Why does the repair call get no rate-limit backoff?

<details>
<summary>Answers</summary>

1. A model grading its own fix could approve a wrong claim. The validator is the fixed, independent check, and it must be identical on both attempts.
2. Abstaining is the correct behaviour when sources are weak. Retrying would push the model toward guessing, and it costs a call.
3. Two backoff chains (about 28 s) plus a cold start could pass the frontend's 60 s timeout. A failed repair already falls back safely to an abstention.
</details>
