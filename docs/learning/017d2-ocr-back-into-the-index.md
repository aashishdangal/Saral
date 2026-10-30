# 017d-2 – Bring the OCR text back into the index

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We added a fourth gate measure (Tesseract's confidence), re-judged the 20 stored OCR records without redoing OCR, and made chunking use the reviewed OCR text instead of the damaged text layer, but only for pages that pass the gate. Kept chunks went from 29,785 to 30,174 (+389). Code: `processing/ocr_gate.py`, `processing/ocr_run.py` (new `--regate`), `processing/chunk.py`, `processing/chunk_run.py`, `rag/selection.py`; tests in `tests/test_ocr_use_017d2.py`. Suite: 2212 passed, 2 skipped. Reviews: APPROVE.

## Why we did it
[017d-1](017d1-ocr-with-a-readability-gate.md) produced OCR text but kept it out of the index, and it admitted a blind spot: Latin-letter garbage looks like "100% letters" and passes. This step closes that gap, then lets the good pages in.

## New concepts
- **Mean confidence:** Tesseract scores each word it reads (0-100). The page's average is a second, independent signal. Garbage like "FI We adel BT" is all letters but Tesseract is unsure about it, so confidence is low.
- **Re-judging stored output:** text and confidence were saved, so a new rule can be applied to old results in seconds. No 15-minute OCR rerun.
- **Evidence-based lifting:** an earlier "this document is bad" verdict (`reocr`) is cancelled only when proof sits next to the chunk: it is OCR and at least one page was used.
- **Hard boundary vs greedy packing:** the chunker packs paragraphs into a chunk until it is full. A "hard boundary" is a place it must never pack across.

## How it works
- `processing/ocr_gate.py`: new measure, `mean_confidence` below 70 fails. Calibrated like the letter share, on 009's 157 known-good pages: min 69.37, 1st percentile 71.26, median 92.23. One good page (69.37, a dense table) is an accepted false alarm.
- `processing/ocr_run.py --regate`: rewrites the gate verdicts of the 20 records from stored data, atomically (temp file, then rename) and idempotently. Result: 512/0/14 became 504 pass / 8 fail / 14 empty. The 8 new failures are garbled form schedules (a National ID form page scored 58.6). A second run changes 0 of 1,438 OCR files.
- `processing/chunk.py`: for the 20 documents the OCR text replaces the text layer through 009's existing supersede mechanism, pages with gate `pass` only. Records without a gate (009, Preeti) are unchanged. Chunks carry `is_ocr` and an `ocr_gate` key (pages used / skipped).
- `rag/selection.py`: a `reocr` verdict is lifted only if `is_ocr` and `ocr_gate.pages_used >= 1`. Damaged OCR still drops; `drop` verdicts never lift. A completeness check warns if a `reocr` document is neither recovered nor still queued.
- **Review finding, fixed:** skipping page 29 used to glue page 28 to page 30, so one chunk could join a fee row to an unrelated label. Now each skipped run leaves a marker `[पृष्ठ 28–31 हटाइयो / pages 28–31 omitted: unreadable OCR]`, and the chunker treats it as a hard boundary with no overlap. 11 chunks in 4 documents end at a marker.

## Results (local only)
Every other kept chunk is byte-identical before and after. All 6 `reocr` documents recovered; 7 `drop` verdicts still dropped. DB 353.9 MB. Recurring misreads ("We" 9, "F" 5, "FI" 3; 14 chunks) are counted but not rewritten: the same junk stands for different words, so a fix would guess.

**The honest part.** Re-asking q01, q05, q09, q13 under answer_v2 gave the SAME outcomes. The new documents are indexed but rank just outside the top 5 (SSF procedure: rank 7 for q05, 0.707 vs 0.712 needed; rank 11 for q13; National ID Rules rank 9 for q01; outside the top 50 for Romanized q09). URL eval: hit@5 31/47 unchanged, MRR 0.509 to 0.504. Having the content is necessary, not sufficient. Changing k (now 5) affects every answer, so it is a separate, measured decision.

## Alternatives we didn't choose
- **Re-run OCR to re-judge:** slow and pointless, the inputs are stored.
- **Drop failed pages silently:** invisible splices (see the marker fix).
- **Lift all `reocr` verdicts automatically:** no proof the text is good.
- **Rewrite "We"/"F" to "छ।":** guessing; wrong text in a legal document is worse than odd text.
- **Raise k now:** untested side effects on every answer.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_ocr_use_017d2.py tests/test_ocr_reviewed.py
python scripts/ocr_gate_baseline.py
```
`ocr_run.py --regate` is safe to repeat; it should report 0 changes the second time.

## Problems we hit
The marker bug above: found in review, not by tests. Teaching point: dropping data can silently join text that was never adjacent, and an earlier negative verdict should be lifted only on recorded evidence.

## What's next
Retrieval, not content, is the bottleneck: investigate why the recovered documents rank 7-11 and decide, with measurement, whether k or ranking should change.

## Check your understanding
1. Why does Latin-letter garbage pass the letter-share test but fail the confidence test?
2. Why can `--regate` skip OCR entirely?
3. The documents are now indexed, yet answers did not change. Why?

<details>
<summary>Answers</summary>

1. It is almost all letters, so letter share is high; but Tesseract is unsure of each word, so mean confidence is low.
2. OCR text and confidence are stored; the gate is just a function of them.
3. They rank just outside the top 5, so the model never sees them. Presence in the index is not the same as being retrieved.
</details>
