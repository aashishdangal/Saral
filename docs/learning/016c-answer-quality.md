# 016c – Answer quality: judging what the model said, and closing the holes it exposed

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** every pass in this step is **offline**. There were **zero LLM calls** and **no prompt change** (`rag/prompts/answer_v1.md` is untouched), so the [016b report](016b2-the-ask-cli.md) stays attributable to the same prompt version. We re-examined the answers the model already gave. The final suite is **1886 passed, 1 skipped**.

## What we did
We built a way to measure **answer quality separately from retrieval**, then used it on the 21-question 016b run. The developer chose to do the whole agenda as one step instead of four, so there are six passes: **F** (record every retrieved hit), **A** (the judging tool `eval/judge_answers.py`), **B** (validator rules 7a/7b/7c), **C** (delete `MIN_SPAN_CHARS`), **D** (a ब/व spelling fold), **E** (judge the model's refusals, no code). Honest note: this touched about 8 code and test files against CLAUDE.md's ~5-file guideline. That is the price of doing all six passes as one step.

## Why we did it
Pipeline position: ... -> retrieve -> **answer** -> website. Retrieval quality (did the right page come back?) was measured in 014-015. Answer quality (is what the model *said* true to the page it cited, and does it answer *this* question?) had never been measured. 016b-2 ended with three open items: the misassembled-number hole, whether prompt rule 3 was too strict, and the span floor / ब/व question. This step answers all three.

## New concepts
- **Claim vs chunk vs question.** A *claim* is one sentence the model asserts, with a `span` (a quoted piece of the source) and `source_ids`. A *chunk* is the stored piece of a page. The validator from [016a-2](016a2-answer-contract.md) compares claim against chunk. Nothing yet compared the *question* against the answer.
- **Verdict codes.** A human judge labels each claim: `g` grounded, `p` overstated (supported but says more or less than the chunk), `u` ungrounded, `w` recombined (right numbers, wrong pairing), and the new `x` off-target (explained below). Refusals get `c` (correct refusal) or `m` (missed: the chunks did answer it).
- **Stored generated column.** In PostgreSQL, a column can be defined as "always equal to f(other column)" and **stored** on disk. `chunks.text_search_tsv` is one (`db/migrations/004_text_search_tsv.sql`), computed from `chunks.text_search`. If the function that built `text_search` changes, the stored rows go stale, and fixing that needs a full reload. A function feeding a stored column is effectively frozen.
- **Rejecting by construction.** Instead of building a clever checker, define the input class you cannot verify and refuse it. Example below (rule 7c).

## The headline finding: faithful text, wrong answer (`x`)
The planner judged the 11 claims the live model served, reading the **full** cited chunks (`eval/verdicts/016c-claims.json`, with a `provenance` block saying who judged what and from which index). Result: **g=7, p=2, x=2, u=0, w=0**. The judge was the planner, not a human (`human_verified: false`).

The gate was "zero ungrounded claims". It passes, but alone it would mislead. q13's two claims quote the cited chunk exactly ("By using Employer Portal you can register the contributor" is verbatim Step 9). So they are not ungrounded. But Steps 6-11 of that chunk are a walkthrough addressed to an **employer**, while the question was a citizen asking how *they* register. Served as the answer, it sends a citizen to a portal they cannot log into. So we added a fifth code, `x`: faithful to the cited chunk, but not an answer to this question (right text, wrong actor or scope). `--score` now prints **"SHOULD NOT HAVE BEEN SERVED (u + x)"** so it cannot hide behind a clean `u` count. Also note that chunk is degraded OCR of a 2021 newsletter's screenshots, and it was our only English SSF answer.

## A hypothesis the evidence killed: judging the refusals
The model refused 16 questions. We read the full top-5 chunks for 8 of them (q02, q03, q05, q07, q10, q15, q17, q19): **all 8 were correct refusals (`c`)**. The planner had first cross-checked refusals against the retrieval verdicts, found 7 with an `r` (relevant) chunk in the top 5, and **argued for loosening prompt rule 3** (the "no partial answers" rule). Reading the chunks reversed that. q15's `r` chunk really is a section titled "Procedure of Obtaining Nepali Driving Licence", but it is for **foreign mission officials and their spouses**, requested by note verbale. Answering from it would have produced exactly the q13 defect. Rule 3 prevented an off-target answer. A planner hypothesis, killed by reading the evidence.

**Side effect, bigger than 016c:** the retrieval marks are unreliable **in both directions**. q01's rank-1 chunk is marked `p` yet produced five grounded claims that fully answer the question; q02, q10 and q15 are marked `r` yet answer nothing. Those verdict files' own provenance says they were judged from "title + office_name + up to 300 characters", and the relevant content often sits deeper. Step **017b plans to sweep `RRF_K` / `FUSE_FETCH` against hit@5 computed from these marks**, so that sweep would fit noise in both directions. That is a stronger argument than the sample-size one already recorded. It is also why the other 8 refusals are **left unjudged**: inferring `c` from "no `r` mark" would trust the very marks just shown to be unreliable.

## Pass B, the centrepiece: presence is not pairing
Recap from 016b-2: rule 4 proves a span is *present*; rule 5 asks only whether each number appears *somewhere* in a cited chunk. A fee table contains every number, so rule 5 is satisfied by **any shuffle of its own values**. Verified against the real `immigration.gov.np` chunk: the true claim, a fully swapped claim and "$30 for 90 days" were all accepted; only an invented `$47` was caught. Three new rules in `rag/answer.py` -> `validate_grounding()`:

- **7a span tightness** (`span_has_unasserted_numbers`): the span may not contain numbers the claim does not assert. Closes "$30 for 90 days". It does **not** close the swap: a swapped claim asserts the same five numbers as the true one, so the span is equally tight for both.
- **7b one pairing per claim** (`too_many_numbers`, `MAX_CLAIM_NUMBERS = 2`): three or more distinct numbers are rejected. This is what kills the swap.
- **7c ambiguous number reuse** (`ambiguous_number_reuse`): found by the reviewer *after* 7a and 7b shipped. `"30 days costs $30"` with span `"$30\nUSD\n30 Days"` passed both and is false (the table says 30 days costs $50). It passed because the claim reuses `30` as both label and value.

**The method is the real lesson.** The reviewer proposed a multiset (`Counter`) fix. The planner tested it and it **does not work**: claim and span both have the multiset `{30: 2}`, so the difference is empty. Two positional designs were tried and rejected: a character window needed a value between 27 and 35 fitted to one example, and a number-sequence window was defeated by a stray `3` and a second "15 days" elsewhere in the chunk. What worked was rejecting by construction: if a claim asserts the same number twice, the validator cannot tell label from value, so it abstains. No positional structure, no tuned constant. See `_number_list()` (keeps repeats) versus `_numbers()` (a set).

### The measured cost
Of the 11 served claims, exactly **1** is now rejected: q14's, which was **correct**. The developer accepted that explicitly: the validator cannot verify a pairing, so abstaining is the safe direction. The other 10 are unaffected. This is not free.

## Pass C: delete a constant instead of tuning it
016b-2 carried "the span floor is a GUESS" to 016c to tune. Measuring all 13 real model spans showed the shortest was **32 characters / 4 tokens** against a floor of 8. Nothing had come within 24 characters of it, so the sample near the boundary was **zero**; tuning would fit noise. `MIN_SPAN_CHARS` was replaced by a structural rule (`MIN_SPAN_TOKENS = 2`, and at least one token with a letter or digit). It keeps the purpose (a bare `।` danda proves nothing) and removes the arbitrary cliff where `रू. ५००` (7 chars) was rejected but `रु. १०००` (8 chars) passed. **Lesson: when a constant turns out never to bind, delete it rather than retune it.**

## Pass D: why the fold could not go where it was supposed to
The carried note said to fold ब/व into `_norm` "as it already folds whitespace". But `_norm` calls `normalise_for_search`, which runs at **load time** to build `chunks.text_search` (the stored generated column above). Changing it would silently desynchronise 30,894 stored rows from query-time normalisation. So the fold is local: `_norm` in `rag/answer.py` ends with `.replace("ब", "व")`. Corpus evidence the spellings vary: `ब्यक्तिगत` 67 chunks vs `व्यक्तिगत` 971; `ब्यवसाय` 51 vs `व्यवसाय` 1330; `बिदेश` 120 vs `विदेश` 1869. Trade-off: matching becomes **more permissive** (`बन` and `वन`, "forest", become identical), which moves safety in the loosening direction. Accepted, and noted in the code.

## How it works (the tooling)
- `eval/run_answers.py` (pass F): records every retrieved hit, not just cited ones. Before, a rejected answer's `sources` was empty because `Decision.answer` is None, so a rejection could not be judged without re-running the model.
- `eval/judge_answers.py` (pass A): `--worksheet` builds a Markdown sheet from the committed 016b report with the **full** text of each cited chunk; `--template` emits an all-null verdict skeleton (refuses to overwrite without `--force`); `--score` validates and tallies hand-written verdicts, and prints `INCOMPLETE` until every entry is judged. A null is "not yet judged", never a pass. Database access is injectable (`store=`, `retrieve_fn=`), so `tests/test_judge_answers.py` needs no Postgres. It never builds an LLM provider.

## Alternatives we didn't choose
- **Loosen prompt rule 3:** looked attractive, proven wrong by the refusal reading.
- **Tune `MIN_SPAN_CHARS`:** no data near the boundary.
- **Fold ब/व in the shared `normalise_for_search`:** would need a full reload of stored data.
- **Multiset or windowed pairing checks:** tested, failed (above).
- **Infer the 8 other refusals as `c`:** rests on marks we just showed are unreliable.

## Try it yourself
All offline; **none spends an LLM call**. `--worksheet` reads the local database; the others need none.

```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_answer.py tests/test_judge_answers.py -q
python -m eval.judge_answers --score
python -m eval.judge_answers --template --verdicts $env:TEMP\scratch-verdicts.json
python -m eval.judge_answers --worksheet --out $env:TEMP\scratch-worksheet.md
```

Expected: tests pass; `--score` prints the tally (served claims g=7, p=2, x=2, u=0, w=0; the `SHOULD NOT HAVE BEEN SERVED (u + x)` line; refusals 16 with 8 judged; and an `INCOMPLETE` notice for the 8 unjudged). The scratch paths keep you from overwriting the committed verdicts. The whole suite reports `1886 passed, 1 skipped`.

## Problems we hit
- The reviewer found 7c after 7a and 7b were green; the suite had no deliberately false claim that reuses a value.
- The reviewer's multiset fix did not work when tested.
- The ब/व fold's intended home was frozen by the stored column.

## Carried forward (open)
- **Privacy, scheduled as step 017f before 023 deploy.** q10's rank-1 chunk is a roster of individuals (name, gender, passport number, father's name). Across the index **277 chunks in 72 documents** carry `PA#######` tokens and **240** carry three or more (rosters, not prose). CLAUDE.md says never send personal data to the LLM (Nepal's Individual Privacy Act, 2075), and the 016b run **already sent one of these to Gemini's free tier**. A roster cannot answer a service question, so removing them costs nothing in retrieval. 017a's 14% cut did not catch them.
- **Rule 7a's false-abstain rate is unknown.** The reviewer suspects it rejects spans with list markers or section numbers (`१. आवेदन फारम`) the claim does not assert. Cost on the 11 served claims is zero, but Nepali government text is heavily numbered: watch the abstain rate in the next live run.
- **8 of 16 refusals are unjudged**, so `--score` says INCOMPLETE.
- **q03 was right for the wrong reason.** Passport fees *are* in the retrieved chunks, abundantly, but as OCR with the table structure destroyed, so prompt rule 7 independently justifies abstaining. The model cited "multiple fees" instead.

## What's next
017b (retrieval parameter sweep) is affected: its hit@5 marks need re-judging from full chunks first, or the sweep fits noise. 017f (roster removal) must land before the 023 deploy.

## Check your understanding
1. q13's claims quote the cited chunk exactly. Why are they still "should not have been served", and which check could never see it?
2. Why does rule 7a not stop a swapped fee table, and what does 7b add?
3. Why was `MIN_SPAN_CHARS` deleted instead of tuned, and why was the ब/व fold put in `_norm` rather than `normalise_for_search`?

<details>
<summary>Answers</summary>

1. The chunk is an employer walkthrough; the question was a citizen's. The text is faithful but off-target (`x`). Rules 4 and 5 and the old four-code scale compare claim against chunk; none compares question against answer.
2. A swapped claim asserts the same numbers as the true one, so its span is exactly as tight. Rule 7b rejects claims with 3 or more distinct numbers, so a whole-table recombination cannot pass. Rule 7c then covers a claim reusing one number twice.
3. No real span came near the floor (shortest 32 chars vs 8), so there was no data to tune with. `normalise_for_search` feeds the stored generated column `text_search_tsv`; changing it would desynchronise 30,894 rows and force a full reload.
</details>

**Reviewer's teaching point:** every number rule we have (4, 5, 7a, 7b) compares **sets**, and sets forget both repetition and position. Test any guard against recombination with a deliberately false claim that *reuses a value*. That is the test nobody wrote, which is why the hole survived a green suite. Real pairing needs row-level structure the validator does not have.
