# 017h – Dropping a superseded document

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We added a small, dated list of human rulings, `rag/superseded_reviewed.toml`, and a new selection rule that removes the chunks of any document the developer marked `drop`. One document is on the list: the MRP-era "Passport Brochure" (`...bf018aaf5a.pdf`, 15 chunks), reviewed 2026-10-30. The local database was reloaded (29,827 to 29,812 chunks, 8,375 documents, all load checks pass, 349.7 MB). Hosted Neon is **not** reloaded yet; that is a follow-up before step 023.

## Why we did it
The previous note ([017b-7b](017b7b-judging-alias-answers.md)) showed "passport kasari banaune" being answered from this old brochure: "15-45 days", an old fee schedule, rules from 2067. Those claims quote the source faithfully, yet they are outdated. A wrong answer costs a real person time and money, so the source had to go.

## New concepts
- **Staleness has no textual signal:** an outdated brochure reads exactly like a current one. No script can detect it from the text. So it is a *dated human ruling*, not a detector. (This was the reviewer's teaching point.) Each entry records the date, the verdict and a reason, so later readers know who decided what and when.
- **`drop` vs `keep`:** `drop` changes the index. `keep` changes nothing; it only documents "we looked at this and it stays", so nobody re-reviews it.
- **Audit before you drop:** removing a document can silently remove the only source for some topic. Before dropping, the planner listed all 15 chunks and searched the 93 other passport documents for each topic (lost passport, army-pension date of birth, married woman's surname, child born abroad, missions abroad, diplomatic passports). Current documents (Passport Rules 2077/2081, Act 2076, Procedure 2078, the 2083 citizen charter) cover all of them. The only unique bit was a note about visa use after renewal, which the brochure itself says depends on the destination country.
- **One drop reason per chunk:** the selection rules run in order, and a chunk dropped by an earlier rule keeps that reason. That way each dropped chunk has exactly one reason and the per-rule counts add up to the total.
- **Duplicated stale content:** the same old text can live in several documents. Removing one copy does not remove the problem (see Results).

## How it works
- `rag/superseded_reviewed.toml`: the verdict entries. `chunks = 15` is documentation only; nothing checks it against the real count (a known gap).
- `rag/selection.py`, rule 6 `superseded`: after rule 5, every still-kept chunk whose URL has a `drop` verdict is removed. A strict parser (like the personal-data one from [017g-2](017g2-personal-data-verdicts.md)) rejects unknown keys, bad dates or missing reasons, so a typo cannot quietly do nothing.
- `rag/embed_run.py`: prints the new `superseded` subtotal. `tests/test_embed_run.py` already compares subtotals with every `RULE_*` constant, so a rule without a count would fail the suite.
- `tests/test_selection.py`: tests for the rule and the parser. Suite: 2075 passed, 2 skipped. Review: APPROVE.

## Results
URL eval, alias mode, k=5:

| | before | after |
|---|---|---|
| hit@5 | 30 / 47 | 31 / 47 |
| MRR | 0.494 | 0.505 |
| Romanized hits | 8 | 9 |

Only five passport questions changed (q03, q07, q29, q30, q64), each simply because the brochure left and the next result moved up. Two Gemini answer calls:
- **q07** ("passport kasari banaune") now **abstains** instead of serving three outdated MRP claims. Its retrieved chunks are Rules 2077 sections and the charter's edge cases, with no basic procedure, so refusing is honest. A refusal beats a confident outdated answer.
- **q03** (passport fee) still abstains. **Our hypothesis was falsified.** We predicted that removing the contradicting brochure would let it answer. The 2083 charter is now rank 1, but rank 2 is the "Proactive Disclosure" document `_64d2d4ca93.pdf`, which carries a *copy* of the same old fee schedule. The conflict remains. Recording this matters as much as a win: it shows the stale content is duplicated, and that one more drop would not be a safe quick fix.

## Alternatives we didn't choose
- **Automatic staleness detection** (look for old years in the text): old rules and fees are mentioned legitimately in current documents, so it would both miss and over-remove.
- **Hand-delete the chunks in the database:** not repeatable. A reload would bring them back. A reviewed file in git survives reloads.
- **Drop the Proactive Disclosure document too:** it has 26 chunks of mixed content, so that is a separate developer decision.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m rag.embed_run --dry-run
python -m eval.score_urls --mode alias --k 5 --out-dir $env:TEMP\017h-eval
```
Expect the dry run to show `superseded 15` and `kept 29812`, and the eval to report hit@5 31.

## Problems we hit
The q03 hypothesis failed (above). Carried forward: reload hosted Neon before 023; the stale fee chunks in Proactive Disclosure (developer decision); a check that `chunks = 15` matches reality; the prompt's behaviour on multi-case fees.

## What's next
The planner proposes the next step. Likely candidates are the Proactive Disclosure decision and the hosted reload.

## Check your understanding
1. Why is a superseded-document list a human ruling instead of an automatic check?
2. Why did we search the other passport documents before dropping the brochure?
3. Dropping the brochure did not fix q03. Why not?

<details>
<summary>Answers</summary>

1. Outdated text looks identical to current text; nothing in the words says "replaced". Only a person who knows the history can tell, so the verdict is dated and carries a reason.
2. To make sure the drop would not delete the only source for a topic. Every topic was covered by current documents.
3. The Proactive Disclosure document holds a copy of the same old fee schedule, so a conflict with the 2083 charter remains.
</details>
