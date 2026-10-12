# processing

Turns raw crawled files into clean, tagged text: extraction, Preeti conversion, OCR, cleaning, dedup, chunking, metadata tagging.

Belongs here: anything that reads `data/raw/` and writes `data/processed/`.
Does not belong here: crawling, embeddings, or retrieval.

Step 008c (`routing.py`, `routing_run.py`): decides, per extracted document, whether it needs OCR, Preeti conversion, or neither, and writes `quality/routes.json`; it only decides and never repairs text.

Step 009 (`ocr.py`, `ocr_run.py`): OCRs the documents routed `ocr` (Tesseract, nep+eng) into `ocr/<sha>.json` records flagged `text_source: "ocr"`; it does not recover tables, and its text must replace the damaged text layer when chunking. Configured by `TESSDATA_PREFIX` and `OCR_DPI` (both optional).
