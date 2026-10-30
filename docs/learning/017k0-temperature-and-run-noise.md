# 017k-0 – Temperature, and measuring run-to-run noise

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We made the model's sampling temperature a setting, `LLM_TEMPERATURE`, read in `rag/llm.py`. Unset or empty means 0.0. A bad value is a loud config error. The answer cache key now includes the temperature. `eval/run_answers.py` gained `--no-cache` (every call goes live) and writes a `temperature` field in every record. Then we measured the noise: the same 21 questions, run twice live at temperature 0. Suite: 2104 passed, 3 skipped (two known timing flakes also pass when run alone). ruff is clean. Review: APPROVE. The developer approved running the live API at temperature 0 too.

## Why we did it
[017k-1](017k1-prompt-v2-and-a-noisy-ab.md) found that a v1 versus v2 comparison could not be read, because the model samples randomly. This step is the cure, plus a check that the cure works. Rule: **measure the noise before you measure an effect.**

## New concepts
- **Temperature:** the model picks each next word at random from its likely choices. At 0 it nearly always takes the top one. "Nearly": it is *less* random, not *never* random.
- **Measuring noise:** run the same experiment twice with nothing changed. Whatever differs is noise. If two identical runs differ by as much as your two prompts do, the prompt comparison means nothing.
- **Cache key:** the cache stores answers under a key made from the inputs. If an input that changes the output is missing from the key, the cache replays a wrong answer. Same reason the prompt version is in the key.
- **Fail loudly:** a bad config should stop the service with a clear message, not quietly run with a different value.

## How it works
- `rag/llm.py`: reads `LLM_TEMPERATURE` into `LLMConfig`. Empty gives 0.0. Non-numeric, NaN, infinity, or outside [0, 2] raises a config error that names the variable but never prints its value. The check is `not (0 <= v <= 2)`. This rejects NaN for free, because every comparison with NaN is false.
- The value goes to Gemini through `types.GenerateContentConfig(temperature=...)`. It lives in `LLMConfig`, not in `generate(prompt)`, so the provider-agnostic interface does not change.
- `rag/answer_cache.py`: the key includes `repr(float(t))`. An answer cached at another temperature is never replayed. Old rows just stop matching.
- `.env.example` has an empty `LLM_TEMPERATURE=`. A structure test forbids real values there.
- A bad value makes every `/ask` return 503, rather than silently answering at the wrong temperature.

## Measured result
Answer prompt v1, alias retrieval, 21 smoke questions, run twice live at temperature 0 (42 calls, 0 failures). Index: 8,374 docs / 29,786 chunks.

| Identical between run 1 and run 2 | Count |
|---|---|
| status (answered or abstained) | 21/21 |
| claims | 19/21 |
| problem codes | 18/21 |
| abstain-reason wording | 9/21 |
| everything | 5/21 |

- The claims number flatters us: 19 questions abstained with no claims, so only q10 and q13 really test it. q10 gave 8 claims both times but with different wording. q13 gave 2 claims, then 4.
- Meaning: temperature 0 makes **whether** a question is answered repeatable, which is exactly what a prompt comparison counts. It does not make the wording identical. "0" means nearly the same, not correct.
- **Answered fell to 2/21** (q10, q13), from 6 in the earlier run. This is not noise. Two concrete causes:
  - q01 (national ID documents) writes the same good 5-claim answer both times, but one quoted span (claim 2) is not exact, and one failed claim rejects the whole answer.
  - q09 in run 1 left out the `abstain_reason` JSON key. That format slip rejects everything.
  At the default temperature some samples happened to get every span exact. So the **all-or-nothing rejection policy is now the biggest cost.** That is a decision for the developer, not part of this step.
- One glitch: q02's abstain reason contains a Cyrillic fragment. Citizens never see model abstain reasons (the API serves a fixed per-language message since 018b), so it stays in the eval report only.

## Alternatives we didn't choose
- **Hardcode temperature 0.** Breaks the "config in `.env`" rule and hides the knob we need for experiments.
- **Silently fall back to a default on a bad value.** The service would run at a temperature nobody chose.
- **Leave temperature out of the cache key.** Cached answers from another setting would pollute every comparison.
- **Loosen the all-or-nothing rule now.** It weakens the accuracy guard; it must be the developer's call.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_temperature.py
```
Expect all tests to pass. They cover empty, valid, NaN, infinity, out-of-range, and the cache key.

## Problems we hit
Mostly good news hiding a hard one: with the noise removed, the real bottleneck (one bad span rejects a whole answer) became visible. Reviewer's teaching point: every input that changes the output must be in the cache key.

## What's next
017k-2: rerun v1 and v2 at temperature 0 and judge them. Open developer decisions: the all-or-nothing rejection, and whether "under 10 years" counts as a qualifier under rule 7b.

## Check your understanding
1. Why does `not (0 <= v <= 2)` reject NaN?
2. Why is temperature in the cache key?
3. Temperature 0 gave identical status 21/21 but "everything" identical only 5/21. What does that tell us?

<details>
<summary>Answers</summary>

1. Every comparison with NaN is false, so `0 <= NaN <= 2` is false and the `not` turns it into a rejection.
2. Otherwise an answer cached at one temperature would be replayed at another, so a run would silently reuse results from different settings.
3. Temperature 0 makes the answer-or-abstain decision repeatable, which is what prompt comparisons count, but wording still varies slightly. It reduces noise; it does not remove it, and it does not make answers correct.
</details>
