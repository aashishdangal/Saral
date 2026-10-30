# 017b-7a – Re-running the answer smoke test under alias retrieval

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We made the answer-run report remember *how* each answer was produced (retrieval `mode` and `k`), made the judging script replay that same retrieval, and then re-ran the 21 smoke questions with alias retrieval (the new API default from 017b-5). The new report is `eval/reports/017b7-answers.jsonl`. It is **not** a quality result yet: nothing in it has been judged.

## Why we did it
[016b](016b2-the-ask-cli.md) ran the 21 questions with vector retrieval, and 016c judged those answers by hand. Since then the API default changed to alias retrieval (017b-5). Before we trust the new default, we need to see what it does to answers. Two plumbing problems had to be fixed first, or the comparison would be unfair.

## New concepts
- **Change one variable at a time:** the prompt (`answer_v1`) is identical in both runs; only retrieval changed. So any difference in answers is attributable to retrieval, not to a prompt tweak.
- **A report row records its own settings:** each row now stores `mode` and `k`. Later, an audit re-fetches the sources the model saw. If the audit guessed the settings (say, a hardcoded default), it could check a *different* pipeline than the one that answered, and its verdict would be meaningless.
- **Explicit fallback for old data:** the old 016b report has no `mode` field. The judge treats a missing `mode` as `vector` and `k` as `REFUSAL_K=5`, which is exactly what the old code did. A test pins this, so old reports keep their old meaning.
- **"More answered" is not "better":** a system that answers more questions is only better if the answers are right. A wrong confident answer is worse than a refusal in this project.

## How it works
- `eval/run_answers.py`: every row (answered, error, skipped) now includes `mode` and `k`.
- `eval/judge_answers.py`: when building the worksheet, it re-retrieves with each row's own `mode`/`k`; rows without `mode` fall back as above.
- `--run-counts DOCS,CHUNKS`: replaces the index sizes that were hardcoded to the 016b run (8495 / 30894). A malformed value is rejected by argparse with exit code 2 and a usage message, not a traceback. This run's index was 8376 docs / 29827 chunks.
- `.gitignore`: `eval/reports/016c-worksheet.md` became `eval/reports/*-worksheet.md`. Worksheets contain full chunk text, which can include personal data, so no worksheet should ever be committed.
- 9 new offline tests; suite 2062 passed, 2 skipped. The 016c `--score` output is byte-identical before and after, proving the old report means the same thing.

## Results (unjudged)
| | 016b (vector) | 017b-7a (alias) |
|---|---|---|
| Answered | 4 | 6 |
| Served claims | 11 | 28 |
| Abstentions | 16 | 15 (13 clean, 2 rejected) |

- The gains are all Romanized Nepali: q07, q09, q10 abstained before and now answer. q10 gives 10 claims, all from one `ird.gov.np/faq` chunk (PAN online registration).
- q14 (English) lost its answer: the validator rejected it (`too_many_numbers`, `ambiguous_number_reuse`). The safety net worked, but we should examine why.
- q06 is rejected in both runs. High abstention is not new; 016b abstained on 16 of 21 too.
- 18 questions called Gemini live; 3 came from the answer cache. The cache key includes the retrieved hits, so a cached answer is reused only when the sources are identical.
- A privacy check of the JSONL found no passport numbers, birth dates, or standalone phone numbers, so it is safe to commit.

## Alternatives we didn't choose
- **Hardcode alias in the judge:** simple, but then re-judging old reports would silently use the wrong retrieval.
- **Change the prompt too while we are here:** would make it impossible to say what caused a change.
- **Report "answered count" as the headline:** misleading, as explained above.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
# New report: expect 44 entries "not yet judged"
python -m eval.judge_answers --score --report eval/reports/017b7-answers.jsonl --verdicts eval/verdicts/017b7-claims.json
# Old 016c result must be unchanged
python -m eval.judge_answers --score
# Bad value should print a usage error and exit 2, no traceback
python -m eval.judge_answers --run-counts abc
```

## Problems we hit
Nothing broke. Review noted two nice-to-haves, carried to 7b: reject zero/negative `--run-counts`, and worksheet headings still say "Top-{REFUSAL_K}" and "016c".

## What's next
017b-7b: judge all 44 entries (28 served claims, 3 rejected claims, 13 refusals) from the full chunks. The planner drafts verdicts, the developer approves them, and the totals are compared with 016c (g7 p2 x2 u0 w0). Only then do we know whether alias retrieval improved answers.

## Check your understanding
1. Why does each report row store `mode` and `k`?
2. Why is going from 4 to 6 answered questions not proof that alias is better?
3. Why does the old report need a tested fallback instead of just being regenerated?

<details>
<summary>Answers</summary>

1. So an audit replays the same retrieval that produced the answer; a hardcoded default could check a different pipeline.
2. Answers could be wrong or unsupported. Quality needs the judging in 7b; counts only show volume.
3. The old report's rows lack `mode`. The fallback (`vector`, k=5) equals the old behaviour, and a test plus the identical 016c score output prove old results keep their meaning. Regenerating would cost live LLM calls and change the data being compared.
</details>
