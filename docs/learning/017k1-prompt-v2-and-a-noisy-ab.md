# 017k-1 – Prompt v2, and an A/B test that turned out to be noisy

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We wrote a second answer prompt, `rag/prompts/answer_v2.md`, and added a way to choose the prompt version (`PROMPT_VERSIONS` in `rag/answer.py`, plus `--prompt-version` in `eval/run_answers.py`). Then we ran the 21 smoke questions once with each prompt and compared. The comparison could not be trusted, because we found that the model's output is random from run to run. Fixing that is the next step. Suite: 2094 passed, 2 skipped. ruff is clean. Review: APPROVE. The default prompt is still `answer_v1`, so the API behaves exactly as before.

## Why we did it
[017j](017j-numbers-written-in-words.md) closed a validator blind spot: claims that state numbers as words. It also showed why q03 (the passport fee) was still refused. Where did the number words come from? Rule 5 of `answer_v1.md` said, roughly: "do not write any digit that is not in a cited source... one that is missing there makes the whole answer be rejected". We told the model digits are dangerous, so it wrote चौतिस ("thirty-four") instead of 34. That walked straight into the blind spot. The prompt and the validator are **one system**: a scary sentence in the prompt changed the model's behaviour into something the validator could not see.

## New concepts
- **Prompt version:** the prompt is a file (`answer_v1.md`, `answer_v2.md`). A new version never overwrites the old one, so we can compare them and go back.
- **Allow-list:** a fixed list of accepted values. `PROMPT_VERSIONS` holds the legal version names. If the version were used directly in a file path, a string like `..\..\.env` could read the wrong file. With an allow-list, anything not on the list is an error.
- **Fair A/B test:** change exactly one variable (here the prompt), and keep everything else the same (same index, same retrieval mode, same questions).
- **Sampling temperature:** an LLM picks each next word at random from its likely choices. Temperature sets how random. At 0 it nearly always takes the top choice, so the same input gives (nearly) the same output. At the default setting it does not.
- **A sample is not a measurement:** one run of each arm is one coin flip each. If the coin is noisy, a difference between two flips tells you nothing.

## How it works
- `rag/prompts/answer_v2.md`: v1 with only rule 5 rewritten (write numbers as digits copied exactly from the source, never in words unless the source spells them in words), plus a new rule 5a. Rule 5a says: one label-value pairing per claim, the quoted span holds exactly that claim's numbers, a table becomes one claim per pair, and more than two numbers is rejected. It includes a made-up, clearly labelled format example ("क सेवा ३ दिन रु. १००/-"), so no real government fee is ever in the prompt.
- `rag/answer.py` → `build_prompt` / `answer_question`: take a version, checked against `PROMPT_VERSIONS`.
- The answer cache key includes the version, and a cache built for one version refuses another. Without this, a v2 run would silently replay v1 answers. Each saved record stores the version actually used.

## Measured result
Same index (8,374 docs, 29,786 chunks), alias retrieval, 21 questions.

| | v1 | v2 |
|---|---|---|
| answered | 6 (5 replayed from cache) | 4 (all live) |
| abstained | 15 | 17 |
| `too_many_numbers` rejections | 6 | 2 |
| `span_not_in_cited` rejections | 2 | 4 |

- **q03:** v2 split the fee table into 8 tidy claims with tight spans such as "३४ रु. १२,०००/-". Only the two claims about minors fail rule 7b: "१० वर्ष भन्दा कम उमेरका" + 34 + 9,500 is 3 numbers. "Under 10" is a qualifier, not a pairing, but the validator cannot tell. **Open decision for the developer.**
- **q14** (visa fee) was answered for the first time since 016c, as three one-pairing claims.
- **q09:** v2 joined table columns with " | ", so its spans were not verbatim and were correctly rejected.
- **q04, q07:** v2 chose to abstain.

## The finding: we cannot read this result
`rag/llm.py` sets no temperature, so Gemini samples at its default. Evidence: q07 under v1 used the same index and chunks, yet abstained in 017h and answered in this run. And 5 of v1's 6 answers were cache replays, i.e. one frozen sample each. "v2 answered fewer" cannot be told apart from noise. Judging these answers now would grade a coin toss. The reports are committed, labelled "default temperature, single sample".

## Alternatives we didn't choose
- **Judge the two runs anyway.** That would have felt like progress, and would likely have led us to keep or drop v2 for the wrong reason.
- **Make v2 the default now.** It breaks the rule "don't merge what you haven't measured".
- **Loosen rule 7b for qualifiers like "under 10".** Tempting, but it weakens the guard that stops wrong pairings. Left as a decision, not slipped in.

## Try it yourself
No model call is made with `--dry-run`. Use a scratch output path outside the repo.
```powershell
.venv\Scripts\Activate.ps1
python -m eval.run_answers --dry-run --mode alias --prompt-version answer_v2 --ids q03 --out $env:TEMP\dry.jsonl
python -m pytest -q tests/test_answer.py
```
Expect the dry run to show the v2 prompt being built for q03. Try `--prompt-version nonsense` to see the allow-list refuse it.

## Problems we hit
The noise itself. The reviewer's teaching point: a control is only as good as its noisiest part. We cleaned up the prompt, index and questions, and forgot that the model is the noisiest part.

## What's next
017k-2 (decided): make temperature configurable with `LLM_TEMPERATURE` in `.env` (set to 0, provider-agnostic, in `rag/llm.py`). Then measure the run-to-run noise, rerun v1 and v2 deterministically, and judge them.

## Check your understanding
1. Why did a rule meant to prevent wrong digits end up causing number words?
2. Why does the cache key include the prompt version?
3. Why can't we conclude "v2 is worse" from 4 answered versus 6?

<details>
<summary>Answers</summary>

1. The prompt warned that a missing digit rejects the whole answer, so the model avoided digits and wrote words, which the validator (before 017j) could not read. Prompt and validator act as one system.
2. Otherwise a v2 run would find v1's cached answers and replay them, so the "comparison" would be partly v1 against v1.
3. No temperature is set, so each run is a random sample. 5 of v1's 6 answers were frozen cache replays, and q07 flipped between abstaining and answering with identical input. The gap may be noise.
</details>
