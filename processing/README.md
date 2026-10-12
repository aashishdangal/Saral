# processing

Turns raw crawled files into clean, tagged text: extraction, Preeti conversion, OCR, cleaning, dedup, chunking, metadata tagging.

Belongs here: anything that reads `data/raw/` and writes `data/processed/`.
Does not belong here: crawling, embeddings, or retrieval.

Step 008c (`routing.py`, `routing_run.py`): decides, per extracted document, whether it needs OCR, Preeti conversion, or neither, and writes `quality/routes.json`; it only decides and never repairs text.
