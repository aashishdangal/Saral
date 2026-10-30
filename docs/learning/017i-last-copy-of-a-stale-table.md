# 017i – Dropping the last copy of a stale fee table

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We added a second `drop` entry to `rag/superseded_reviewed.toml` for the Passport Department "Proactive Disclosure" document (`..._64d2d4ca93.pdf`, 26 chunks). No code changed, only data. The local database went from 29,812 to 29,786 chunks (8,374 documents, 349.4 MB, all checks pass). Hosted Neon is **not** reloaded yet (carried forward, before step 023). Review: APPROVE.

## Why we did it
[017h](017h-superseded-documents.md) predicted that removing the old brochure would let q03 ("राहदानी बनाउन कति शुल्क लाग्छ?", "what is the passport fee?") answer. It did not, because a second copy of the old fee table lived in this document. This step removes that copy and finishes the experiment.

The document is a Right-to-Information disclosure, "Last updated July 29, 2020". It holds staff lists, fiscal-year 2076/77 statistics, procurement and budget progress, the MRP-era document list and the pre-2077 fee schedule. Nothing in it is safe to serve as current.

## New concepts
- **Controlled experiment on the corpus:** change one thing (one document leaves the index) and hold everything else fixed (same prompt, same retrieval code). Then any change in the result has one possible cause.
- **Search for the content, not the document:** this is 017h's lesson applied. Before dropping, the planner searched the index for the old table's own wording ("तीन दिनमा राहदानी लिनका लागि", "रु. १०,०००/- ... एक दिन"). After 017h it appeared **only** in this document. The current table (34 pages Rs 12,000, 66 pages Rs 20,000) appears in 3 current documents. So this was the last copy of the stale text.
- **Audit before dropping:** every citizen-facing topic in it (Interpol for lost passports, edge-case documents, mission fees, status checks) is covered by other documents. The one unique item was a 2020 statistic, "10-20 days in the Terai, about a month in the hills". Served today it would be a stale processing-time claim, so losing it is a gain.
- **Fail-closed validator:** the answer checker rejects anything it cannot verify, so it never lets a wrong claim through. The price is a **false rejection**: a correct answer refused because the checker did not understand it.
- **One fix exposes the next bottleneck:** removing the conflict revealed a different problem behind it.

## How it works
- `rag/superseded_reviewed.toml`: the new `drop` entry, with date and reason. Rule 6 in `rag/selection.py` (from 017h) removes its chunks; no code edit was needed. Whole documents only are dropped, which is why the developer approved dropping all 26 chunks.
- `python -m rag.embed_run --dry-run` now shows superseded 41 (15 + 26) and kept 29,786.

## Results
URL eval, alias mode: hit@5 stays 31/47, MRR 0.505 to 0.509, q03's first relevant rank 3 to 2.

The answer test, one Gemini call on q03:
- **The refusal was caused by conflicting sources, not by the prompt.** q03 no longer abstains. The model gave 5 claims citing the 2083 citizen charter, and every pairing is correct against the chunk: new/renew 12,000 / 20,000; minors 9,500 / 14,500; lost or damaged 17,000 / 25,000; minors lost or damaged 14,200 / 19,500; official error free within 1 year.
- **But the grounding validator rejected it** (`span_has_unasserted_numbers` x9). The model wrote page counts as Nepali number *words* (चौतिस = 34, छैसट्टी = 66, एक वर्ष = 1 year), while the source span has Devanagari *digits* (३४, ६६, १). The validator only recognises digits, so it saw numbers in the span that the claim "did not assert". Its number rules ([016a-2](016a2-answer-contract.md)) exist to stop wrong pairings, such as a fee attached to the wrong passport type. It failed closed: the user gets a refusal, never a wrong fee. It is still a false rejection with a precise cause.

## Alternatives we didn't choose
- **Keep the document and drop only the fee chunks:** rule 6 drops whole documents only, and the rest of it is 2020 material too.
- **Tune the prompt to prefer newer sources:** the experiment shows the prompt was not the cause, and a prompt cannot reliably know which date is newer.
- **Loosen the validator now:** a separate, measured change with tests, not a side effect of a data step.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m rag.embed_run --dry-run
python -m eval.run_answers --mode alias --ids q03 --out $env:TEMP\017i-q03.json
```
Expect `superseded 41` and `kept 29786`. The second command makes 1 model call; inspect the output for the 5 claims and the rejection reason.

## Problems we hit
The answer was correct but rejected (above). Carried forward: reload hosted Neon with both drops before 023.

## What's next
Likely candidate: teach the validator Nepali number words (or require digits in claims), measured against the eval set and with unit tests, so correct fee answers stop being refused.

## Check your understanding
1. Why did we search for the old table's wording rather than just the document's name?
2. What did q03 prove about the cause of its earlier refusal?
3. Why is the validator's rejection "safe" but still a problem?

<details>
<summary>Answers</summary>

1. The same stale text can live in several documents. Searching the content shows whether this is the last copy; here it was, and the current table was present elsewhere.
2. Conflicting sources caused it. With the last old copy gone and the prompt unchanged, the model answered with correct, charter-cited claims.
3. It failed closed, so no wrong fee was served. But it refused a correct answer because it reads digits (३४) and not number words (चौतिस), so users still get no fee.
</details>
