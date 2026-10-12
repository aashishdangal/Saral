# processing

Turns raw crawled files into clean, tagged text: extraction, Preeti conversion, OCR, cleaning, dedup, chunking, metadata tagging.

Belongs here: anything that reads `data/raw/` and writes `data/processed/`.
Does not belong here: crawling, embeddings, or retrieval.

Step 008c (`routing.py`, `routing_run.py`): decides, per extracted document, whether it needs OCR, Preeti conversion, or neither, and writes `quality/routes.json`; it only decides and never repairs text.

Step 009 (`ocr.py`, `ocr_run.py`): OCRs the documents routed `ocr` (Tesseract, nep+eng) into `ocr/<sha>.json` records flagged `text_source: "ocr"`; it does not recover tables, and its text must replace the damaged text layer when chunking. Configured by `TESSDATA_PREFIX` and `OCR_DPI` (both optional).

Step 008d (`preeti_apply.py`, `preeti_run.py`): converts the documents routed `preeti_convert` to Unicode, page by page, into `preeti/<sha>.json` records flagged `text_source: "preeti_conversion"`; the text is converted, not verified, and the record is `safe_to_chunk: false` while 008b's detector or the misplaced-matra check finds damage.

Step 008e (`legacy_text.repair_transposed_signs`, used by `preeti_apply.py`): the PDF extraction sometimes emits the Preeti `]` (े) one position too far right ("gk] fn" for "g]kfn"); this repairs it in the Preeti source, only where the converted result is provably illegal Devanagari and a one-glyph move removes it, and reports per page what it repaired and what illegal signs remain (the mapping tables were correct all along).

Step 009b (`tables.py`, `tables_run.py`): for the OCR-routed documents that have tables, reads every table cell twice (the 007b text layer, and Tesseract on the cropped cell) into `tables/<sha>.json` and flags every cell where the digits disagree; it never picks a winner (OCR misreads 5 as 2), and every record is `verified: false` until a human checks the PDF.
