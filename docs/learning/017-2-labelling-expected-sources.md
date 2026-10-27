# 017-2 – Labelling the expected sources (and the first real baseline)

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-27 · Committed straight to `main`

> **Scope, up front:** this step still does not change retrieval. It fills in the answer key for the ruler built in [017-1](017-1-url-scored-eval.md), then measures today's retrieval for the first time. 017b changes retrieval.

## What we did
We gave 47 questions in `eval/questions/eval.jsonl` an `expected_url_substrings` list. Each entry is a full stored source URL that resolves to exactly one document in the database. We moved 9 questions to `not-in-corpus` because the corpus has no page that answers them. We updated `tests/test_eval_questions.py`, added a provenance paragraph to `eval/README.md`, and committed the baseline reports `eval/reports/017-{vector,alias}.{json,md}`.

## Why we did it
017-1 printed `0 scored` because no question had a label. Without labels we cannot say whether retrieval is good, or whether a change in 017b helped. This step produces the first honest numbers. They show that the developer's bad experience with "Passport Kasari Banaune?" was not a one-off.

## New concepts
- **Pooled labelling.** To find the right documents for a question, we first collect ("pool") the top 10 retrieval results from *every phrasing* of the same question (Nepali, Romanized, English) in the same service. A good hit for the Nepali phrasing can then count as the right source for the Romanized phrasing. Example: the Nepali passport question finds `nepalpassport.gov.np/process/-12`, so the Romanized one is also expected to find it.
- **Direct DB search.** Pooling only shows what retrieval already finds. So the planner also searched the database by document title and by a text regex, to find pages retrieval misses.
- **Resolving a fragment to a full URL.** URLs are stored percent-encoded. A short fragment like `process/-12` would also match `process/-120`. The resolver therefore required *exactly one* match, and the label stores the full URL. This links to the substring idea from 017-1: a substring is only safe if it cannot match a neighbour.
- **Reclassifying to `not-in-corpus`.** Nine questions had no answering page after a title and text search: q02 (lost citizenship certificate), q15, q43 and q57 (driving licence), q47 and q59 (NID online appointment and online form), q50 (foreign degree equivalence), q52 (bluebook renewal) and q61 (company registration fees). The corpus has driving-licence exam question banks and lists of printed licences, but no process page.

## How it works
- `eval/questions/eval.jsonl`: now 40 answerable, 7 thin and 19 not-in-corpus (was 44 / 12 / 10). The labels came from checking the facts each question needs. For example, `nepalpassport.gov.np/process/-12` carries the current fees (Rs 12,000 for a new or renewed 34-page passport), the processing time, the documents and the lost-passport process. `immigration.gov.np/online-visa-application-process` lists the USD 30/50/125 tourist visas and the USD 3 a day extension fee.
- **A deliberate non-label.** The OCR'd passport FAQ `...bf018aaf5a.pdf` is *not* labelled. It describes the older Machine Readable Passport process (apply at the district office). It is the document behind the poor answer to "Passport Kasari Banaune?", so counting it as correct would hide the problem we are trying to measure.
- `tests/test_eval_questions.py`
  - labels must agree with `expect` (labelled iff answerable or thin);
  - every label is a full `https://` URL, with no duplicates inside one question;
  - the counts are pinned at 47 labelled and 19 not-in-corpus;
  - the frozen smoke-snapshot test now tolerates only this kind of reclassification, and nothing else.
- `eval/README.md`: a paragraph on where the labels came from.
- The developer approved the labels and the reclassifications on 2026-10-27.

## The baseline

| mode | hit@5 | p@1 | MRR@5 |
|---|---|---|---|
| vector (current default) | 22/47 | 11/47 | 0.334 |
| alias | 27/47 | 16/47 | 0.436 |

Vector mode by language:

| lang | hit@5 | p@1 |
|---|---|---|
| ne (Nepali) | 12/15 | 8/15 |
| en (English) | 8/16 | 3/16 |
| rn (Romanized Nepali) | **2/16** | **0/16** |

Alias mode (query rewriting with known aliases) helps Romanized Nepali: 5/16 hit@5 and 3/16 p@1. English is 10/16 and Nepali stays at 12/15. Still, Romanized Nepali is the weakest by far, and it is how many real users type. **That makes it the main target of 017b.**

Diversity is unchanged from 017-1: one document takes at least 3 of the 5 slots in 21/66 questions (vector) and 23/66 (alias).

## Reviewer teaching point: a label is only as honest as its source
URL-substring scoring is only as honest as its labels, and these labels came partly from the retriever's own output. Pooled labelling therefore biases the baseline toward what retrieval already surfaces. A document that is not labelled is *unknown*, not *irrelevant*. Two habits follow:
- **Freeze the labels before 017b.** If we edit labels while changing the retriever, we cannot tell whether a better score came from better retrieval or from friendlier labels.
- **Read an empty list carefully.** For a reclassified question, an empty label list means "we searched and found nothing", not "proof the answer does not exist".

## Privacy finding
Labelling means opening what retrieval returns, and that exposed two problems:
- The one-word question "nagarikta" (q65) retrieves the `moha.gov.np` UN sanctions "Designated Persons" list. That list holds individuals' ID numbers, dates of birth and addresses. Step 017f's roster detector missed its format.
- q09 retrieves a donidcr candidate shortlist PDF (`shortlistfinal_compressed_vzyckkw.pdf`, 61 chunks), which likely names applicants.

The committed reports hold only URLs, chunk indices and scores, never text, so they leak nothing themselves. But the documents are still in the index, so a privacy step is scheduled *before* 017b.

## Alternatives we didn't choose
- **Label only from the retriever's top results.** Fastest, but it would make the baseline look good and hide what retrieval misses. We added direct title and text search.
- **Short URL fragments.** Shorter to type, but `process/-12` also matches `process/-120`. Full URLs with a one-match check are safer.
- **Label the old FAQ PDF as correct too.** It is grounded, but it is the wrong (outdated) answer, so it stays unlabelled.
- **Keep the 9 questions as answerable with no label.** They would count as misses for a gap in the corpus, not in retrieval.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_eval_questions.py tests/test_score_urls.py -q
python -m eval.score_urls --mode vector --force
```
Expect the tests to pass. The run is slow (see the carried items). It should print 47 scored and 19 not-in-corpus, with hit@5 22/47, p@1 11/47 and MRR@5 0.334, matching the committed `eval/reports/017-vector.md`. Note that `--force` overwrites that committed file, so check the numbers and then `git diff eval/reports` to see whether anything changed. On the same database the counts should match exactly. After a reload, expect them to move by about one question even with no code change: step 017a-2 measured +/-1 question of noise from rebuilding the HNSW index alone, because the index is approximate. So a one-question change in 017b is not evidence of anything.

## Problems we hit
No failures. Carried items:
1. Quarantine the UN sanctions list and the shortlist PDF (the privacy step above).
2. Nice to have: pin the 9 reclassified ids in the smoke test.
3. From 017-1: `rag.ask.retrieve` reloads bge-m3 for each uncached question.
4. From 017-1: `--target hosted` has not been run.

## What's next
First the privacy quarantine, so retrieval cannot surface personal data. Then 017b, which changes retrieval itself, starting with Romanized Nepali, and compares against this frozen baseline.

## Check your understanding
1. Why is the old OCR'd passport FAQ deliberately left out of the passport labels?
2. Why did the resolver require exactly one URL match for each fragment?
3. Why must the labels be frozen before 017b, and what bias does pooled labelling add?

<details>
<summary>Answers</summary>

1. It describes the older Machine Readable Passport process. It is the source of the poor answer, so labelling it correct would hide the failure.
2. A short fragment such as `process/-12` could also match a longer URL like `process/-120`. Requiring one match, and storing the full URL, avoids scoring the wrong page as right.
3. If labels change along with the retriever, score movement cannot be credited to the retriever. Pooled labels come partly from retrieval's own output, so they lean toward what it already finds, and an unlabelled document is unknown, not irrelevant.
</details>
