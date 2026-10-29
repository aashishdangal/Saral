# 017g-2 – Human verdicts on personal data, and a `keep` that cannot override

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29 · Committed straight to `main`

## What we did
The developer approved the planner's rulings on the candidates from [017g-1](017g1-personal-data-audit.md). They are recorded in `rag/personal_data_reviewed.toml`: **50 `drop` documents (624 chunks)** and **8 `keep` entries**. Rule 5 in `rag/selection.py` now removes the union of four things, and the local database was reloaded without it re-embedding anything.

## Why we did it
017g-1 only *listed* suspicious documents. Two real retrievals (q65 and q09 in the eval) had shown lists of people reaching the answer path, and CLAUDE.md says personal data must never go to the LLM. Now the listed documents have to actually leave the index.

Pipeline position: crawl -> process -> **what reaches the index** -> embed -> retrieve -> answer.

## New concepts
- **Verdicts as data.** A human decision stored in a small file with a date and a reason, not buried in code. This is the pattern from [017a-2](017a2-damage-verdicts.md); here it is reused for privacy.
- **Union of detectors.** Rule 5 drops a document if *any* of several independent checks fires. Adding a check can only remove more, never less.
- **Strict loading.** The loader accepts only the exact set of keys it expects and raises on anything else. Example: a typo `urll = "..."` is an error at startup, not an entry that is quietly skipped.
- **Approximate vs exact search.** HNSW (the pgvector index) trades a little accuracy for speed. Exact search compares against every vector. Rebuilding the index can change which neighbours it finds.

## How it works
- `rag/personal_data_reviewed.toml`: one `[[document]]` per entry with `url`, `verdict`, `reviewed`, `reason`, plus optional `title` and `chunks`. Titles and URLs are public; no document text is ever stored.
- `rag/selection.py` -> `_parse_personal_data_verdicts()`: exact key sets, and it raises on an unknown verdict, an empty reason, a duplicate URL, or an unexpected top-level key. `load_personal_data_verdicts()` returns an empty mapping if the file is missing (same as the damage loader).
- `select()` rule 5: `roster | sanctions (DOB:+POB:) | document_sanctions_labelled (DOB: with PP. No / NIC: / Place of Birth:) | every reviewed drop URL`. The labelled-sanctions detector was written in 017g-1 and is *enforced* from this step.
- A data-gated test checks that every `drop` URL exists in the processed corpus. Why: `select()` matches by exact URL string, so a mistyped URL would match nothing and the document would stay in the index with no error.

### Central lesson: `keep` is documentation, never an override
Look at the line `personal_data |= {u for u, v in ... if v.verdict == VERDICT_DROP}`. Only `drop` is read. A `keep` never subtracts anything. So if a detector flags a document a human marked `keep`, it is still dropped. Both directions are tested.

Why: a privacy filter is detectors plus human `drop` verdicts. If `keep` could override, one wrong review (a tired click, a mislabelled row) would re-publish personal data, and nobody would notice. Making the override impossible, and testing that it is impossible, is safer than trusting every reviewer to be right. The cost is small: a real false positive just gets dropped, and we can fix the detector.

The same idea applies to strict loading. A typo'd key that silently skips a `drop` is the same failure in a different place, so it becomes a loud error.

### Why detectors AND a reviewed list
- Detectors catch layouts nobody has reviewed yet (a new sanctions notice next crawl).
- The list catches documents no pattern recognises, such as OCR scans whose names did not OCR, or a police seizure log with no labels.

### Why the `reason` names a category, never content
Reasons are like "sanctions list (domestic layout)" or "candidate list". They are pasted into git, chat and docs. A reason that quoted a name would spread the data this file exists to contain.

The 87 documents flagged only by a title keyword are deliberately *not* recorded as `keep`. Recording a false positive only matters when it is structural (a regulation whose form fields trip the audit), so a future reader does not re-review it.

## Results
- Kept chunks 30,451 -> **29,827**; `personal_data` drops 443 -> **1,067** chunks (119 documents).
- Local DB: 29,827 chunks / 8,376 documents / 350.0 MB; `db.check_db` all PASS. Vectors came from the cache, nothing was re-embedded. 0 chunks remain on drop URLs and all 8 keeps are present. No eval expected source was a drop URL.
- The two documents that started 017g appear 0 times in the new eval reports.
- Eval on the frozen 017-2 labels: vector hit@5 22/47 -> 23/47, MRR 0.334 -> 0.355; alias hit@5 27/47 unchanged, MRR 0.436 -> 0.425.

### The score moved, but not because of this change
The planner checked every per-question change (alias q49; vector q10, q49, q56). None involves a dropped document. Exact search returns q10 and q56 correctly, and q49's source is rank 1 exactly but missed by HNSW. So the movement is index-rebuild noise from approximate search, and it is now up to about 2 questions. A tester re-run reproduced the vector report byte for byte, so the pipeline is deterministic; the noise comes from the rebuilt index. This matters for 017b: ask whether `hnsw.ef_search` or an exact re-rank is needed *before* sweeping any constants, or tuning will chase noise.

## Alternatives we didn't choose
- **Let `keep` override a detector.** Faster to fix false positives, but one wrong review re-publishes personal data.
- **Hard-code the 50 URLs in Python.** No dates, no reasons, hard to review.
- **Only widen the detectors.** Cannot see OCR scans with unrecognised names.
- **Silently ignore bad entries.** A skipped drop looks identical to success.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -m pytest tests/test_selection.py -q -k "personal"
python -c "from rag.selection import load_personal_data_verdicts as l; v=l(); print(len(v), sum(x.verdict=='drop' for x in v.values()))"
```
Expect `58 50`. To see strict loading, copy the TOML, rename `reason` to `reaso` in one entry, and load it with `_parse_personal_data_verdicts`: it raises `ValueError` naming the entry's URL.

## Problems we hit
- `tests/test_api.py::test_ask_cache_works_from_two_threads` failed in one full run (2016 passed / 1 skipped / 1 failed). It is a known flaky test, failing about 1 in 4 runs before and after this change; its log shows the answer cache hitting a SQLite `OperationalError`. Unrelated.

## Still open
- The **hosted Neon DB** still holds all 50 documents and needs the same reload before step 023 (deploy).
- `scripts/redact_reports.py` still needs widening before it is trusted again.
- The audit only sees what its detectors flag; this list is "reviewed so far", not "all there is".

## What's next
017b retrieval tuning on the frozen labels, starting with the HNSW question above, or the hosted reload first (developer's choice).

## Check your understanding
1. A reviewer marks a document `keep`, but the labelled-sanctions detector matches it. What happens, and why is that intended?
2. Why does a data-gated test check that each drop URL exists in the corpus?
3. Why did hit@5 move by one question if no dropped document was involved?

<details>
<summary>Answers</summary>

1. It is dropped anyway. `keep` is documentation only; allowing it to override would make one wrong review able to re-publish personal data.
2. `select()` compares URLs exactly, so a mistyped URL matches nothing and the document silently stays indexed. The test turns that into a visible failure.
3. Rebuilding the HNSW index changes which approximate neighbours are found. Exact search showed the expected sources were there; the movement is index noise, not this change.

**Reviewer's teaching point:** a privacy filter is a union of detectors plus human `drop` verdicts, and a human `keep` is documentation only. Make the override impossible and test the impossibility, rather than trusting reviewers; strict loading turns a typo into a loud error instead of a silently skipped drop.
</details>
