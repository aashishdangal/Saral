# 017-1 – A retrieval eval that scores by URL

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-27 · Committed straight to `main`

> **Scope, up front:** this step builds the ruler, not the fix. No question has a label yet, so the real runs print `0 scored`. That is correct. Step 017-2 adds the labels, and 017b changes retrieval itself.

## What we did
We committed a 66-question eval set (`eval/questions/eval.jsonl`) and a test for its shape (`tests/test_eval_questions.py`). We also wrote a new scorer, `eval/score_urls.py`, with 8 offline tests in `tests/test_score_urls.py`. The scorer runs every question through retrieval and reports how often a correct source shows up in the top results, and how crowded those results are.

## Why we did it
The developer found answer quality poor. The planner traced one example, the test question "Passport Kasari Banaune?":

- The top 5 chunks were dominated by one OCR'd, apparently older FAQ PDF. It describes the Machine Readable Passport process (apply in person at the district office).
- The current e-passport page, `nepalpassport.gov.np/process/-12` (online pre-enrolment), was missing.
- The same question in Nepali found that page at rank 2.
- With alias mode on, that same PDF took all 5 slots.

So the answer was grounded in a real source, but the wrong one. Grounded is not the same as right. Before we change retrieval (017b) we need a number that says whether a change helped. Pipeline position: crawl -> process -> embed -> **retrieve (measure it here)** -> answer.

The older scorer, `eval/score.py`, stored per-chunk model judgements keyed by `(question_id, source_url, chunk_index)`. Change the chunking or the ranking and those keys no longer match, so everything had to be re-judged. The new scorer labels each question with URL pieces instead. A URL piece stays true however retrieval changes.

## New concepts
- **Expected URL substring.** A question lists text that must appear in a relevant page's URL. Example: `"nepalpassport.gov.np/process/-12"`. A returned chunk is relevant if that text is inside its `source_url` or any of its `citation_urls`. Matching is case-sensitive with no normalising, so a typo in a label shows up as a miss instead of a silent fuzzy match.
- **Top-k.** The first k results retrieval returns. We use k = 5, because the answer step sees about that many chunks.
- **hit@k.** Did at least one relevant result appear in the top k? Yes or no per question, then averaged.
- **precision@1 (p@1).** Is the very first result relevant? Stricter than hit@5.
- **MRR (mean reciprocal rank).** For each question, take 1 / (rank of the first relevant result), or 0 if none. Then average. Rank 1 gives 1, rank 2 gives 0.5, rank 3 gives 0.33. It rewards putting the right page high up.

  Tiny example, three questions: Q1 first relevant at rank 1, Q2 at rank 3, Q3 none in the top 5.
  - hit@5 = 2/3 = 0.667
  - p@1 = 1/3 = 0.333
  - MRR = (1 + 1/3 + 0) / 3 = 0.444
- **Diversity / "crowded".** Per question we count the most top-5 slots taken by one document. If that is 3 or more, the question is "crowded". Five chunks from one PDF are really one opinion, repeated.
- **Unlabelled / not-in-corpus.** Unlabelled means answerable or thin but with no expected URLs yet. Not-in-corpus means the corpus has no answer, so retrieval *should* look weak.

## How it works
- `eval/questions/eval.jsonl`: 66 questions, 22 Nepali, 22 Romanized Nepali, 22 English. By `expect`: 44 answerable, 12 thin, 10 not-in-corpus. By `split`: 34 tune and 32 holdout. Tune questions are for trying ideas. Holdout questions are for checking an idea did not just overfit the tune set.
- `eval/score_urls.py`
  - `is_relevant()`: the substring match above.
  - `status_of()`: returns `scored`, `unlabelled` or `not-in-corpus`.
  - `score()`: pure function, no database and no model, so tests run offline. It builds one record per question and a summary, split by language and by split.
  - `retrieve_all()`: imports `rag.ask.retrieve` late, so the scoring tests never load the embedding model.
  - `main()`: refuses to overwrite existing reports unless `--force`, and checks this before the slow retrieval run starts.
- Reports hold URLs, chunk indices and scores only, never chunk text. That is deliberate. In step 017f, personal data leaked through report excerpts.

## Results of the first real runs (local Postgres)
```
vector: 0 scored, 56 unlabelled, 10 not-in-corpus | mean max-per-doc 2.36, crowded 21/66
alias:  0 scored, 56 unlabelled, 10 not-in-corpus | mean max-per-doc 2.45, crowded 23/66
```
- Crowding is already measurable: for about a third of all questions, one document takes 3 or more of the 5 slots. Alias mode makes it slightly worse.
- **A finding worth remembering.** The not-in-corpus questions have top-1 cosine scores from 0.44 to 0.63. The answerable passport question has a top-1 of 0.62. These ranges overlap, so a similarity threshold alone cannot tell "found it" from "nothing here".

## Reviewer teaching point: say what your denominator is
A metric is only trustworthy if the thing you divide by is explicit. Questions with no expected sources are listed as "unlabelled" and left out of the mean. Counting them as zero would make retrieval look worse than it is. Dropping them silently would hide how little is being measured. So the report prints `0 scored, 56 unlabelled` up front.

## Alternatives we didn't choose
- **Keep per-chunk model judgements.** They expire whenever retrieval changes.
- **Count unlabelled questions as misses.** This punishes retrieval for our missing homework.
- **Fuzzy URL matching.** It hides label typos. Exact substrings fail loudly.
- **A score threshold for "not in corpus".** The overlap above shows it would not work alone.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_score_urls.py tests/test_eval_questions.py -q
python -m eval.score_urls --mode vector --force
python -m eval.score_urls --mode vector
```
Expect the tests to pass. Expect the first run to print a summary line like the one above (the first run is slow, see the carried items). Expect the last command to refuse with "already exists. Pass --force to overwrite it." The reports are written to `eval/reports/017-vector.json` and `.md`. Open the `.md` and check that no chunk text appears.

## Problems we hit
None blocking. Three carried items:
1. `rag.ask.retrieve` calls `get_backend()` for every uncached question, and `get_backend` returns a new `CpuBackend` each time. So bge-m3 reloads for every question, which makes cold runs slow. The warning "huggingface_hub was imported before HF_HOME was applied" (`rag/embeddings.py:86`) is a false positive caused by this. The fix belongs in a separate step.
2. `tests/test_eval_questions.py` asserts that every `expected_url_substrings` is empty. Step 017-2 must update that assertion.
3. `--target hosted` has not been run.

## What's next
017-2: fill in `expected_url_substrings` for the answerable and thin questions, starting with the tune split. Then the scorer produces real hit@5, p@1 and MRR numbers, and 017b can change retrieval with a baseline to compare against.

## Check your understanding
1. Three questions have their first relevant result at ranks 2, 4 and none. What are hit@5, p@1 and MRR?
2. Why are unlabelled questions listed but not counted as misses?
3. Why can't a similarity threshold alone decide "nothing here"?

<details>
<summary>Answers</summary>

1. hit@5 = 2/3. p@1 = 0/3 = 0. MRR = (1/2 + 1/4 + 0) / 3 = 0.25.
2. Counting them as misses would make retrieval look worse than it is. Leaving them out silently would hide how few questions are measured. Listing them by id keeps the denominator honest.
3. The not-in-corpus top-1 scores (0.44 to 0.63) overlap with an answerable question's top-1 (0.62), so any cut-off would either let junk through or reject real answers.
</details>
