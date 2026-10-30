# 017d-1 – OCR the approved documents, with a readability gate

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We ran OCR (reading the page image, see [009](009-ocr.md)) on the 20 documents the developer approved in [017e-1](017e1-ocr-triage.md): 526 pages, about 15 minutes. Every page also got a readability gate, a check that says pass, fail or empty. Result: 512 pass, 0 fail, 14 empty. Nothing entered the index in this step. Code: `processing/ocr_run.py` (new `--reviewed` mode), `processing/ocr_gate.py`, `scripts/ocr_gate_baseline.py`; tests in `tests/test_ocr_reviewed.py`. Suite: 2194 passed (plus the known cache flake). Review: APPROVE.

## Why we did it
OCR can still produce junk, and "the program finished" does not mean "the text is good". A wrong word or digit in a fee or document list costs a real person time and money. So each page is measured before anything is allowed near the index (that is 017d-2).

## New concepts
- **Quality gate on machine output:** an automatic check after a tool runs. Like a teacher checking an exam is not blank before grading it.
- **Threshold from a known-good distribution:** do not guess a cut-off such as "0.5". Measure pages you already trust, then put the cut just below them.
- **Letter share:** the fraction of characters that are Devanagari or Latin letters, as opposed to digits and punctuation. Real prose is mostly letters; junk like `|| ;; 1 - ..` is not.
- **Verdict beside the data:** a failed page keeps its text and gets a label. Nothing is deleted, so a human can look at it.
- **Resumable job:** each document's record is written atomically (to a temp file, then renamed), so a stopped run can start again and skip finished work.

## How it works
- `processing/ocr_run.py --reviewed`: builds the work list from `processing/ocr_triage_reviewed.toml`, only verdict "ocr". Validation is strict: each entry must match exactly one extraction record and an existing raw PDF, and all of that is checked before any OCR starts, so a typo fails in seconds, not after 10 minutes. Tesseract settings are the same as 009 (nep+eng). Each record stores the sha256 of the verdict file (provenance) and `text_source: "ocr"`, so 017d-2's chunks can carry the OCR flag.
- Two modes, neither may delete the other's work: 009's 12 records stay untouched; reviewed records are kept by the old mode; reviewed mode never deletes anything.
- `processing/ocr_gate.py`: per page, three measures that already existed. (1) 008b's wrong-Unicode damage share, cut at 10% (the selection rule). (2) The raw-Preeti line detector shared with `rag/selection.py` (now public as `preeti_lines`). (3) Letter share, cut at 0.50. Each page gets pass, fail or empty, with the reasons and measured values.
- Where 0.50 comes from: `scripts/ocr_gate_baseline.py` measures 009's 157 known-good pages: 1st percentile 0.5575, median 0.937. One known-good statistics page (0.309) still fails; we accepted that false alarm (a human sees it, nothing is lost).

## What we saw
The planner read sample pages of the SSF registration procedure 2075, the National ID Rules 2077 and the children's rules 2078: readable, well-structured Nepali legal text. Two recurring Tesseract glitches: the sentence-ending "छ।" often becomes Latin ("FI", "We", "F"), and digits are sometimes misread ("दफा oy ले", "6०२"). That is why OCR'd digits are flagged and the answer prompt tells the model to abstain on doubtful OCR numbers.

## Alternatives we didn't choose
- **Trust OCR without a gate:** "0 problems" would then mean nothing.
- **Delete failing pages:** loses evidence; we label instead.
- **A new fancy quality score:** reusing measures we already understand is easier to explain and test.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_ocr_reviewed.py
python scripts/ocr_gate_baseline.py
```
The second command reprints the known-good measurement behind the 0.50 cut. Running `ocr_run.py --reviewed` again is safe: it resumes and skips the 20 finished documents in under a second. Only `--force` redoes the ~15 minutes of OCR.

## Problems we hit
- The session ended mid-run. 3 documents had finished; the resume skipped them. That is resumability doing its job.
- The reviewer's teaching point: a gate reporting 0 failures proves little until you know it CAN fail. Testing it on each kind of bad input found a real gap: a page of Latin-letter garbage ("FI We adel BT") is about 100% letters, so it PASSES. `test_latin_letter_garbage_is_not_caught_yet` documents the gap openly instead of hiding it.

## What's next
017d-2: bring the pages into the index, skipping gate fail and empty pages. It will also close the gap above, using Tesseract's per-page confidence (already recorded), calibrated on 009's good pages, and decide what to do about the "छ।" glitch.

## Check your understanding
1. Why is the letter-share cut 0.50 and not a round guess like 0.8?
2. The gate reported 0 failures. Why is that not yet proof the text is good?
3. Why does a failed page keep its text instead of being removed?

<details>
<summary>Answers</summary>

1. It was measured: 009's known-good pages have 1st percentile 0.5575 and median 0.937. 0.8 would reject many good pages; 0.50 sits just below them.
2. A check is only evidence if it can fail. Latin-letter garbage is nearly all letters and passes, so the gate has a known blind spot.
3. A human can inspect it and the decision stays reversible; deleting loses the evidence.
</details>
