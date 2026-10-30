# 017e-1 – Triage the damaged documents before OCR

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We listed every document the selection drops because its text is damaged, and decided for each one whether it is worth re-reading with OCR. `scripts/ocr_triage_017e.py` produced the list (read-only, the index did not change). The developer approved the decisions, recorded as data in `processing/ocr_triage_reviewed.toml`: 20 documents to OCR (526 pages, about 29 minutes) and 112 to skip, each with a reason. Tests: `tests/test_ocr_triage_017e.py`.

Two earlier plans, 017d (re-OCR documents worth recovering) and 017e (triage the damaged ones first), were merged into one run in the order the work needs: **triage (017e-1) -> OCR (017d-1) -> bring back into the index (017d-2).**

## Why we did it
Some PDFs came out of extraction as gibberish (see [017c-1](017c1-raw-preeti-audit.md) and [017c-2](017c2-raw-preeti-floor.md)), so the selection drops their chunks. OCR (reading the page image, see [009](009-ocr.md)) can recover them, but it is slow, and its digits cannot be fully trusted (a wrong fee digit hurts a real person). So we OCR only what is worth it, the same idea as [011g](011g-triage-before-ocr.md).

## New concepts
- **Triage by value before an expensive step:** like a hospital sorting patients, we spend scarce effort where it helps most. Here the "cost" is OCR time plus the risk of wrong digits.
- **A skip is a recorded decision:** every skipped document has a written reason in the TOML file. Later we can tell "chosen to skip" from "forgot".
- **Coverage hint:** for each document the script searches the index with the document's title and shows the top 3 readable documents. If a good readable copy already exists, OCR adds little.
- **Privacy as a hard skip reason:** 4 documents contained third-party personal data. They are never OCR'd, whatever their value.

## How it works
- `scripts/ocr_triage_017e.py` finds every document with a chunk dropped by rule 3 (damage share) or rule 4 (raw Preeti): 115 + 17 = **132 documents**, 0 overlap (rule 4 only sees what survives rule 3). It checks its totals against the selection's own counts (2,990 + 413 dropped chunks), so nothing is missed or double counted. Total 2,351 pages, about 129 OCR minutes at 009's measured 3.3 s/page. No OCR sidecar existed for any of them.
- Per document it prints: title, site, pages, damage share, existing verdict, the first ~300 characters of text, and the coverage hint.
- The planner read all 132 and recommended; the developer approved. Output: `processing/ocr_triage_reviewed.toml`, 132 entries keyed by `url` + `content_hash` (so a changed file needs a new decision), each with `verdict` and `reason`.

## Results
**OCR (20):** the SSF employer-and-worker registration procedure 2075 (what questions q05 and q13 have been missing), the SSF loan directive and labour rules, the National ID Rules 2077, the social security allowance rules 2076, the children's rules 2078 (raw Preeti, the law 017c wanted back), two customs procedures (one a 106-page valuation directive, kept on purpose), and small forms and how-tos (SSF forms, loan how-tos, MoEST grant forms, an immigration arrival/departure form, investor-protection claim templates, and more).

**Skip (112):** cabinet decisions 56, policies 16, internal or official-facing 9, reports/statistics/newsletters 8, earlier drop verdicts 7, third-party personal data 4, recruitment/exams 4, events/institution notices 4, health posters 2, HTML pages 2 (OCR does not apply). A 193-page report was skipped because only 2 of its 183 chunks are damaged.

## Alternatives we didn't choose
- **OCR all 132:** about 129 minutes, and it would add mostly cabinet decisions and reports no citizen asks about, plus untrusted digits.
- **Filter by metadata:** `document_type` was empty and the 006 class was `keep_service` for all 132, so neither separated anything.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_ocr_triage_017e.py
python scripts/ocr_triage_017e.py --out $env:TEMP\triage --no-search
```
The second command skips the vector searches (no coverage hint) and writes only into the folder you give it. Then open `processing/ocr_triage_reviewed.toml` and read a few `reason` lines.

## Problems we hit
Titles were often just numbers or menu labels ("2", "डाउनलोड"), so the title told us nothing. The text preview and the URL slug were what told documents apart. Lesson: when metadata does not discriminate, read the content.

## What's next
017d-1: OCR the 20 documents, with a readability gate (reject pages whose OCR output still looks like junk). Then 017d-2 brings the good results back into the index.

## Check your understanding
1. Why is each skip written down with a reason?
2. Why is the 193-page report skipped even though it has damaged chunks?
3. Why are the 4 personal-data documents never OCR'd, even if they look useful?

<details>
<summary>Answers</summary>

1. So a skip is a decision we can review later, not an oversight.
2. Only 2 of 183 chunks are damaged; the rest is already readable in the index, so OCR'ing 193 pages is not worth it.
3. Privacy: they contain other people's personal data, which we should not put in a public index or send to an LLM.
</details>
