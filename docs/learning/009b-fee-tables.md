# 009b – Fee tables: a cross-check, not an extractor

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We built a **cross-check worksheet** for the tables in the 12 documents that 008c routed to OCR. Every table cell gets two independent readings: the text layer that 007b extracted, and a fresh OCR of just that cell. The code is in `processing/tables.py`, and the CLI that writes one record per document is `processing/tables_run.py`. The tests are in `tests/test_tables.py`. The run covered 7 documents with about 4,260 cells in total. The other 5 routed documents have no tables and are skipped.

**The teaching point: two imperfect readers do not make one reliable reader.** The cross-check works only because the two readers fail *independently*. A disagreement tells you where to look. An agreement is still not proof. Nothing this step produces is publishable: every document is `safe_to_publish: false`, and every record is `verified: false`. Fees reach an answer only through the hand-curated `content/` path that CLAUDE.md requires.

## Why we did it
[009](009-ocr.md) found that OCR turns tables into prose, so no fee table could be read from the 157 pages. Fees are the highest-stakes content in the project: a wrong fee costs a real person money. The obvious fix is to crop each table cell and OCR it on its own. The planner spiked that idea and rejected it, because cell OCR gets the money wrong. On the digital charter's page-5 fee table, against the text layer:

| Row | Text layer | Cell OCR |
| --- | --- | --- |
| new/renewal (minor) | रु.९,**५**००/- | रु.९,**२**००/- |
| lost/damaged | रु.**२५**,०००/- | रु.**२२५**,०००/- |
| lost (minor) | रु.१४,**५**००/- | रु.१४,**२**००/- |

OCR reads ५ as २, and it once invented a digit. The text layer's **digits are intact**, because [008b](008b-unicode-damage.md)'s damage overwrites ि in *letters* and leaves numerals alone. So neither source can be trusted alone. Which reading is right is a question for a human with the PDF open. This note does not answer it.

## New concepts
- **Independent readers.** Two methods are independent when their errors do not share a cause. The text layer damages letters (the ि problem from 008b). OCR misreads some digits and invents others. Where they disagree, a human looks. Where they agree, the agreement only means both readers gave the same answer, which can still be wrong.
- **Comparison-only normalisation.** `digit_string()` strips a reading down to its numbers, so `रु.९,५००/-` and `Rs. 9,500` compare equal. The result is stored as `digits_compared`, a comparison aid. It is never a value. The docstring says so, and the record keeps the original text. Rule: a normalised form may decide *whether* two readings differ, but it must never be what a reader sees as the answer.
- **Keep the characters that change magnitude.** The first version removed every non-digit. That made `१.५%` (1.5%) equal `१५%` (15%), a rate ten times too big, and merged the range `१०-१५` into `१०१५`. The comparison now keeps `.`, `-` and `/` between digit runs, and still ignores thousands separators and script.
- **Points and pixels.** pdfplumber measures a page in **points**, 72 to the inch, with the origin at the top-left. The renderer works in pixels. At `dpi` DPI, one point is `dpi / 72` pixels, so a 10-point-wide cell at 300 DPI is about 42 pixels. `_check_scale()` refuses to run if the rendered size does not match pdfplumber's measurement within 3 pixels.
- **CropBox and MediaBox.** A PDF page has a MediaBox (the full sheet) and a CropBox (the visible area). pdfplumber measures against the MediaBox, and pdfium renders the CropBox. If the two boxes differ in origin, every crop lands on a neighbouring cell. A same-size page can still be shifted. `_check_page_frame()` refuses such pages, and it refuses rotated pages outright, because we have not verified that both libraries rotate coordinates the same way.
- **Why a wrong-row fee is the worst failure.** A table that fails loudly (an exception, a missing cell) gets noticed. A fee that is read correctly but attributed to the wrong row is silent: it looks right and sits in the wrong place. That is why coordinates are checked as carefully as digits.
- **Structure reliability.** When pdfplumber over-segments a table into many columns, many grid positions have no cell (`no_cell`). Then "row 3, column 4" may not match the printed table. `structure_reliable` is false when more than `NO_CELL_SHARE_LIMIT = 0.25` of the grid is empty. **This bound is chosen, not measured.** The observed spread: 0.0 for the page-5 fee table, 0.50 to 0.60 for the six tables of charter `2167b70c`, and 0.70 for one table in the digital charter. A curator who cannot locate a cell cannot check it, so an unreliable structure blocks the gate.
- **Exact key sets beat deny-lists.** A test that lists forbidden names (`value`, `best`) would still pass if someone added `resolved`. The test `test_a_cell_exposes_both_readings_and_nothing_that_could_be_the_answer` asserts the exact set of keys instead, so any new field must be argued about.

## How it works
- `processing/tables_run.py` → `run()`: reads the work list (the 008c routes with `route == "ocr"`), and loads each document's 007b record. It refuses to delete existing records if the routes file has come back empty, the same guard as [009](009-ocr.md). It then cross-checks each document that has tables and writes `tables/<sha>.json` atomically.
- `processing/tables_run.py` → `check_against_007b()`: the tables pdfplumber finds *now* must match the tables 007b recorded, page by page and cell by cell. If they differ, the run stops. Otherwise the text-layer side could silently pair with the wrong cells.
- `processing/tables.py` → `read_geometry()`: returns each table's page, box and cells (box and text), using the same pdfplumber calls as 007b. It runs the frame check first.
- `processing/tables.py` → `ocr_tables()`: renders one page at a time, crops each cell with `crop_cell()` (inset 1 point to avoid the ruling lines, plus a 12-pixel white border), and OCRs it with page segmentation mode 6, meaning "one block of text". A failed cell is recorded as failed, not guessed.
- `processing/tables.py` → `compare_readings()`: classifies a cell as `agree`, `letters_differ`, `digits_disagree`, `one_side_empty`, `both_empty`, `no_cell` or `ocr_failed`.
- `processing/tables.py` → `is_safe_to_publish()`: the gate. It is true only when the structure is reliable, at least one cell is filled, and no cell is a digit or letter disagreement, a one-sided empty or a failed OCR. Any letter difference blocks it too: `१५ दिन` (15 days) vs `१५ महिना` (15 months), and `निःशुल्क` (free) vs `शुल्क` (chargeable), have identical digits.
- `processing/tables.py` → `check_shapes()` and `check_failure_rate()`: refuse any mismatch in shape, and abort a run where more than half the cells failed. All the `zip` calls are `strict=True`, so a short OCR list cannot drop a cell silently.
- `processing/tables_run.py` → `report()`: prints every digit disagreement in full, with both readings. It prints a warning for any unreliable table. Letter-only differences are counted, not listed, because there are hundreds.

## Alternatives we didn't choose
- **Use cell OCR as the extractor.** Rejected: it gets the money wrong, as the table above shows.
- **Merge the two readings automatically** (digits from the text layer, letters from OCR). Rejected: it would hide exactly the disagreements a curator must see, and the text layer's letters are the damaged part.
- **Let the gate check digits only.** This was the first version, on the premise that letters cannot change what a citizen does. It was wrong (see below).
- **Trust the agreements.** Rejected: two readers can make the same mistake.

## Problems we hit
**The planner's own design error.** The brief said digits are what matter for fees. Probes showed otherwise: `१५ दिन` vs `१५ महिना`, `निःशुल्क` vs `शुल्क`, and `पाँच सय` vs `सात सय` all differ only in letters, and the first version passed all three as safe. Now any disagreement blocks the gate.

**Normalising hid magnitude errors.** Stripping every non-digit made `१.५%` equal `१५%`. The fix keeps `.`, `-` and `/` between digit runs. It caught one more real disagreement in the charter (56 agreeing cells became 55).

**Silent truncation.** A non-strict `zip` dropped cells when the OCR list was shorter than the geometry. A probe watched a `९५००` cell vanish while `safe_to_publish` still returned `true`. Now a shape check raises, and the `zip` calls are strict. That check then found a bug in this step's own tests, where a mis-nested OCR list had been silently losing a cell.

**Known gap: the script of the digits is mixed.** On the page-5 table, one serial number is ASCII `5.` in the text layer where the printed page shows ५. The comparison compares numeric value, so it hides this on purpose. The `digits_compared` field is therefore not evidence of which script the text layer uses.

## Honest limits (do not soften)
- **Nothing here is publishable without a human.** Every document is `safe_to_publish: false`, and every table is `verified: false`.
- **An agreement is not proof.** Both readers can be wrong in the same way.
- **Only 2 of 71 tables pass the gate**, and even those are unverified: `d60f6327` page 11 table 7 and page 12 table 9, where every cell's readings agree.
- **The structure of `2167b70c` is not trustworthy.** Its 556 `no_cell` cells mean its row and column numbers are probably artefacts. Its 21 digit disagreements are probably mostly grid problems.
- **The comparison cannot see** currency marks, units, brackets, punctuation that is not between two digits, spaces inside a word, line breaks, or word order. The docstring of `digit_string()` lists these.
- **Letter-only differences** are in the JSON with both readings, but not printed one by one.

## Try it yourself
`$env:PYTHONUTF8 = "1"` makes Python print Nepali correctly in PowerShell (see [008a](008a-preeti-conversion.md)). The CLI always re-runs the OCR of every routed document with tables, so expect about 4 to 5 minutes and no resume.

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = "1"
.venv\Scripts\python.exe -m pytest tests/test_tables.py -q

.venv\Scripts\python.exe -m processing.tables_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z

# Open the page-5 fee table of the digital charter (aca3d4e4) and list its digit disagreements.
.venv\Scripts\python.exe -c "import json,glob; p=glob.glob('data/processed/nepalpassport.gov.np/2026-10-12T032237Z/tables/aca3d4e4*.json')[0]; r=json.load(open(p,encoding='utf-8')); [print(c['row'], c['col'], c['text_layer'], c['ocr'], c['status']) for t in r['tables'] if t['page']==5 for c in t['cells'] if c['status']=='digits_disagree']"
```

Expect `pytest` to pass. The CLI prints one block per document, with the gate label `NO DISAGREEMENTS FOUND (unverified)` or `NOT SAFE TO PUBLISH`. The page-5 fee table should show `structure_reliable` as true (0.0 `no_cell`) and six digit disagreements in the fee columns, each with both readings. Those readings are **the question for a human**, not answers.

## What's next
A human opens the PDF at page 5, compares each row with the two readings, and settles the fee figures. Only the confirmed figures go into the hand-curated `content/` pages. After that comes **010, dedup and metadata tagging**, the next pipeline step.

## Check your understanding
1. A cell shows the same two readings, `रु.९,५००/-` in both. Why is that still not a verified fee, and which field says so?
2. Why does the comparison keep the `.` in `१.५%` but ignore the comma in `२०,०००`?
3. A table's grid is 4 positions wide and only one position holds a cell. Its one cell agrees. Why must the gate still refuse it?

<details>
<summary>Answers</summary>

1. Both readers could be wrong in the same way, so an agreement only means they gave the same answer. The record says `verified: false`, and the gate's label is "no disagreements found (unverified)", not "correct".
2. The `.` changes magnitude (1.5 versus 15 is a factor of ten), so dropping it would hide a real error. The comma is a thousands separator in `20,000`, which is the same number as `20000`, so it can be ignored safely.
3. Three of the four positions have no cell, so the row and column numbers may not match the printed table. A curator could not find the cell the record describes. `structure_reliable` is false, and that alone fails the gate.
</details>
