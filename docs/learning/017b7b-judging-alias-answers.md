# 017b-7b – Judging the alias answers

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We judged all 44 entries of the alias answer run ([017b-7a](017b7a-answer-run-under-alias.md)) by reading the **full chunk text** each answer was built from, and saved the verdicts in `eval/verdicts/017b7-claims.json`. We also made small polish fixes to `eval/judge_answers.py` and its tests. This is the first real quality result for alias retrieval.

## Why we did it
7a only counted answers; counts say nothing about whether answers are right. A wrong confident answer costs a citizen time and money, so we had to read the sources and judge each claim, the same way [016c](016c-answer-quality.md) did for vector retrieval, so the two runs can be compared.

## New concepts
- **Faithful is not the same as correct:** a claim can quote its source perfectly and still mislead. The verdict letters (from 016c) are: `g` grounded and correct, `p` partly (true but narrowed or missing scope), `x` faithful but misleading (outdated, wrong audience), `u` ungrounded (not in the source), `w` wrongly recombined from several sources.
- **The gate vs. what a citizen needs:** the release gate only requires zero `u` and `w` (the model never invents). But `x` and `p` still hurt people. Example: "apply in 15-45 days" copied exactly from an old passport FAQ is faithful, yet outdated.
- **Carrying a verdict forward:** q01 and q04 (8 claims) reused their 016c verdicts. This is honest only because the answer-cache key includes a hash of the retrieved text, so the chunks were byte-identical. If the inputs could differ, you must re-judge.
- **Source date vs. crawl date:** answers show when we *crawled* a page, not when the document was *written*. A 2078 notice looked current.
- **Human review of drafted verdicts:** the planner judged served and rejected claims; a read-only subagent drafted the 13 refusal verdicts; the planner re-checked the one consequential one (q03); the reviewer independently spot-checked q09 and q03's fee table; the developer approved and changed one verdict. `human_verified` stays `false` because the developer reviewed the summary, not every chunk. Say exactly what review covered.

## Results
| | 016c (vector) | 017b-7 (alias) |
|---|---|---|
| Served claims | 11 | 28 |
| g / p / x | 7 / 2 / 2 | 17 / 5 / 6 |
| u / w | 0 / 0 | 0 / 0 |
| Refusals | 16 | 13 (12 correct, 1 missed) |

The gate passes, so answer quality does not block deploy (023). But 6 `x` claims is a real problem, not a rounding error.

Findings:
- **q07** ("passport kasari banaune", Romanized): answered from the OCR'd MRP-era passport FAQ that 017-2 refused to label outdated. Claim 1 (apply in person at the issuing DAO) is `p`: the developer confirmed in-person is right, but valley residents may use a valley DAO. Claims 2 (15-45 days) and 3 are `x`.
- **q09:** three district-to-office pairings are correct, but came from a 2078 notice about Kathmandu-valley collection stations and were served as general routing with the date dropped: `p`.
- **q10** (PAN online): 10 verbatim steps from the IRD FAQ, all `g`.
- **q13:** employer-facing SSF portal steps given to a citizen: `x`, same failure as 016c.
- **q14:** lost its answer to rule 7b (`too_many_numbers`), which 016c itself added after 016b. Not an alias regression.
- **q06:** rejected. IRD FAQ chunk 246 still contains legacy-font English shown as Devanagari junk. The model decoded it correctly, but the validator was right to reject a span it cannot verify. The 017c audit missed this.
- **q03 (missed refusal):** a clean 2083 Passport Dept fee table was retrieved, yet the model refused because fees vary by type and older schedules disagree. Our rule is to *state* a conflict, not refuse. Arguable, but the developer agreed it could have been answered.
- **Refusal pattern:** 11 of 13 had the right office but the wrong section, document type or unusable text; only q21 (water tap connection) was a full retrieval miss. The gaps are corpus coverage and extraction, not the answer step.

## How it works
- `eval/verdicts/017b7-claims.json`: one verdict per claim or refusal.
- `eval/judge_answers.py`: `--run-counts` must now be positive; the worksheet title names the report file instead of "016c"; "Top-N" headings use each row's own `k`.
- `tests/test_judge_answers.py`: one assertion changed from `A or not B` to `A and not B`. With `or`, the test passes vacuously when nothing is rendered at all (the `not B` half is true on empty output). Suite: 2064 passed, 3 skipped.

## Alternatives we didn't choose
- **Let a model judge its own answers:** it would share the blind spots that made the errors. We read the chunks.
- **Re-judge q01/q04 from scratch:** wasteful when the inputs are provably identical.
- **Fix the prompt for q03 now:** a prompt change must be measured on its own, so it gets its own step.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m eval.judge_answers --score --report eval/reports/017b7-answers.jsonl --verdicts eval/verdicts/017b7-claims.json
# Regenerate the gitignored worksheet (contains full chunk text, never commit)
python -m eval.judge_answers --worksheet --report eval/reports/017b7-answers.jsonl --out eval/reports/017b7-worksheet.md --run-counts 8376,29827
```
Expect served claims 28 with u 0 and w 0.

## Problems we hit
The legacy-font text in IRD FAQ chunk 246 slipped past an earlier audit. Carried forward, not fixed here: a drop/superseded verdict for the MRP-era FAQ (`...bf018aaf5a.pdf`); showing a document's own date in answers; q03's multi-case fee behaviour; the chunk 246 legacy-font text; the IRD Bhairahawa charter page extracted as navigation only.

## What's next
017b is effectively closed. The planner will propose the next step, likely the MRP FAQ verdict plus the IRD legacy-font fix as one corpus step, or 017d/017e repair, before the 023 deploy.

## Check your understanding
1. Why can a claim that quotes its source word for word still be wrong?
2. Why was it honest to reuse the 016c verdicts for q01 and q04?
3. Why did `A or not B` make a test useless?

<details>
<summary>Answers</summary>

1. The source itself may be outdated (MRP-era 15-45 days), for a different audience (employer SSF steps), or narrower than stated (valley-only notice from 2078). Faithful is not correct.
2. They were answer-cache hits and the cache key includes a hash of the hit text, so the chunks were byte-identical to what 016c judged.
3. If nothing is rendered, `not B` is true, so the assertion passes even though the thing it should check never appeared. `A and not B` requires A to be present.
</details>
