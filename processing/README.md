# processing

Turns raw crawled files into clean, tagged text: extraction, Preeti conversion, OCR, cleaning, dedup, chunking, metadata tagging.

Belongs here: anything that reads `data/raw/` and writes `data/processed/`.
Does not belong here: crawling, embeddings, or retrieval.

Step 008c (`routing.py`, `routing_run.py`): decides, per extracted document, whether it needs OCR, Preeti conversion, or neither, and writes `quality/routes.json`; it only decides and never repairs text.

Step 009 (`ocr.py`, `ocr_run.py`): OCRs the documents routed `ocr` (Tesseract, nep+eng) into `ocr/<sha>.json` records flagged `text_source: "ocr"`; it does not recover tables, and its text must replace the damaged text layer when chunking. Configured by `TESSDATA_PREFIX` and `OCR_DPI` (both optional).

Step 008d (`preeti_apply.py`, `preeti_run.py`): converts the documents routed `preeti_convert` to Unicode, page by page, into `preeti/<sha>.json` records flagged `text_source: "preeti_conversion"`; the text is converted, not verified, and the record is `safe_to_chunk: false` while 008b's detector or the misplaced-matra check finds damage.

Step 008e (`legacy_text.repair_transposed_signs`, used by `preeti_apply.py`): the PDF extraction sometimes emits the Preeti `]` (े) one position too far right ("gk] fn" for "g]kfn"); this repairs it in the Preeti source, only where the converted result is provably illegal Devanagari and a one-glyph move removes it, and reports per page what it repaired and what illegal signs remain (the mapping tables were correct all along).

Step 009b (`tables.py`, `tables_run.py`): for the OCR-routed documents that have tables, reads every table cell twice (the 007b text layer, and Tesseract on the cropped cell) into `tables/<sha>.json` and flags every cell where the digits disagree; it never picks a winner (OCR misreads 5 as 2), and every record is `verified: false` until a human checks the PDF.

Step 010a (`dedup.py`, `dedup_run.py`): plans the dedup of a run into `dedup/plan.json` (decide only; no text is rewritten, step 012 reads the plan). Exact duplicates are grouped by `body_sha256`; the 549 shared FAQ blocks 007a found are kept once, on the one carrier with the most text of its own (ties go to the lowest hash), and every other carrier strips them and appears in the owner's `shared_body_carrier_urls` (a chosen rule, not a measured one); each document's authoritative text is decided from its 008c route in `quality/routes.json`: OCR if it has a complete OCR record, else a Preeti conversion only if it is `safe_to_chunk`, else the text layer. It fails closed: a document that 008c routed to `ocr` or `preeti_convert` but has no such record is excluded (`ocr_missing` / `preeti_missing`), a document with no route at all is excluded (`route_unknown`, printed loudly in the CLI summary), an incomplete OCR is `ocr_incomplete`, and an unsafe Preeti conversion is `quarantined`. A missing `routes.json` or a missing 007a/007b index stops the run, and so does an HTML page that 008c routed for repair (008c does not route HTML today; an HTML page with no route entry is `usable`, but an explicit non-`usable` route cannot be honoured here, so the step refuses rather than override it). Near-duplicates (word-shingle Jaccard on each record's own text) are only reported, never merged, because differently-dated charters must not be silently collapsed into one. The run refuses if `shared_blocks.json` is not the set the `[dedup]` table in `site_rules.toml` expects. Records excluded from chunking are also left out of the near-duplicate comparison, so their damaged text cannot show up in a reported pair.

**Exit codes** of `python -m processing.dedup_run`: `0` = clean; `1` = could not run (missing input, failed guard, bad config; no plan written); `2` = plan written but has gaps (some document is excluded as `ocr_missing`, `preeti_missing` or `route_unknown`, so an upstream step did not finish). With `2`, `plan.json` is still written so a person can see what was excluded, but a script must not treat it as complete.

### `dedup/plan.json` schema (step 010a)

Top level: `record_version` (1), `counts`, `settings`, `shared_body`, `near_duplicate_pairs`, `records`.

- `counts`: totals for the whole run. `records`, `exact_duplicate_groups`, `shared_blocks`, `shared_block_chars`, `shared_body_carriers` (the owner plus the pages that strip it), `authoritative_ocr`, `authoritative_preeti`, `included_in_chunking`, `excluded_from_chunking`, `near_duplicate_pairs`, `records_compared_for_near_duplicates`, and the character accounts `chars_before = chars_after + chars_stripped + chars_excluded`. `reasons` maps each `reason` code to how many records ended on it (today: 78 `shared_body_stripped`, 27 `unique_text`, 12 `ocr_supersedes_text_layer`, 1 `canonical_shared_body`, 1 `quarantined`).
- `settings`: the thresholds the plan was made with (`shingle_words`, `near_duplicate_jaccard`, `min_shingles`).
- `shared_body`: `canonical_sha256` and `canonical_url` of the single record that keeps the shared FAQ body (null if no page carries it).
- `near_duplicate_pairs`: pairs at or above the Jaccard threshold, highest first: `a_sha256`, `b_sha256`, `a_url`, `b_url`, `jaccard`. REPORTED only; nothing is merged.
- `records`: keyed by `body_sha256`, one entry each:
  - `url`: the lowest URL that served this body; use it as the citation URL.
  - `title_hint`: the page or document title 007a/007b recorded.
  - `authoritative_text`: which text 012 must chunk: `text` (the 007a/007b text layer), `ocr` (the OCR sidecar), or `preeti` (the Preeti sidecar). **Meaningless when `include_in_chunking` is false: 012 must check `include_in_chunking` first and never read this field for an excluded record.** (An excluded-as-missing record reports `text`, the only text there is, while a `quarantined` one reports `preeti`/`ocr`; the value is only the source it was judged on, not a text to chunk.)
  - `include_in_chunking`: false means do not chunk this record at all.
  - `reason`: why: `unique_text`, `canonical_shared_body`, `shared_body_stripped`, `exact_duplicate_collapsed`, `ocr_supersedes_text_layer`, `preeti_converted`, or an exclusion: `quarantined`, `ocr_incomplete`, `ocr_missing`, `preeti_missing`, `route_unknown`.
  - `holds_shared_body`: true only for the one record (`/process/-12`) that keeps the shared FAQ body for everybody. It does NOT mean "authoritative copy of this document".
  - `strip_block_shas`: the shared-block sha256s 012 must remove (whole lines) from this record's text before chunking; empty for the owner and for pages without the body.
  - `duplicate_urls`: other URLs that served byte-identical content (same `body_sha256`). Currently 0 because 007a refuses such pages. These really are the same page.
  - `shared_body_carrier_urls`: filled only on the owner (78 URLs today). These are DIFFERENT pages that embed the same shared body and have been stripped of it. They are real pages with their own text; do not treat them as "same content".

**012 must copy the owner's `shared_body_carrier_urls` into the metadata of every chunk made from the shared body**, so each shared-FAQ chunk carries every URL it appears on and not just `/process/-12`. The citation list for those chunks is the owner's own `url`, plus its `duplicate_urls`, plus the `shared_body_carrier_urls`. What dropping the carrier list costs: the 78 carriers keep no FAQ text of their own (they strip it), so without `shared_body_carrier_urls` the FAQ chunks would cite only `/process/-12` and the other 78 URLs would vanish from citations. 012 must also drop `strip_block_shas` lines from each record, skip `include_in_chunking: false` records, and take the text from `authoritative_text`.

### Known limits of dedup (step 010a)

- Only **41 of 119** records are comparable for near-duplicates; 78 are left out, either because they have fewer than `min_shingles` (20) three-word shingles of their own text or because they are excluded from chunking. **"No near-duplicate pairs" does not mean "no near-duplicates"**: a short duplicate such as a one-page fee notice is never reported.
- Near-duplicates for OCR'd documents are measured on OCR text, and OCR noise weakens the comparison. Measured: the two `नागरिक बडापत्र` (citizen charter) PDFs, `aca3d4e472...` (`_2b55d5bdcb.pdf`) and `2167b70c69...` (`2083_5_17_1f414175c3.pdf`), score **Jaccard 0.278** on their OCR text, far below the 0.5 threshold, with 1,283 and 1,388 shingles, so `min_shingles` is not the cause. They are not reported as near-duplicates. Whether they are genuinely different charters or one charter whose two OCR renderings diverged **needs a human to compare the PDFs**.
- The pair the plan does report at 0.5548 is `राहदानी नियमावली, २०७७-१` vs `राहदानी नियमावली, २०७७` (the Passport Regulations), not the charters.
- Dedup cannot detect a changed fee inside two otherwise-similar documents. That stays a human check, and 009b's worksheet is where it happens.
