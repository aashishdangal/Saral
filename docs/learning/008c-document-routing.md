# 008c – Routing documents: four situations that looked like one

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We wrote a **router** that decides, for each extracted document, what it needs next: `ocr`, `preeti_convert`, or `usable`. It only decides. It does not run OCR, convert, or change any text. The pure logic is in `processing/routing.py` and the CLI in `processing/routing_run.py`. The CLI writes one sidecar, `data/processed/<domain>/<run>/quality/routes.json`, keyed by `body_sha256`. 32 new tests are in `tests/test_routing.py`; the full suite is 448 passed, 1 skipped.

## Why we did it
[008b](008b-unicode-damage.md) left 5 of 17 documents as `insufficient_text`. The obvious reading of this step's one-line title is "send those five to OCR". Measuring them showed that one bucket held **four different situations**:

| Document | What it is | Route |
|---|---|---|
| राहदानी ऐन २०७६ (16 pp, images on every page) | A scan with an invisible junk Latin text layer | `ocr` |
| Sample of Application for Enlistment (1 pp, image) | Same junk-layer signature | `ocr` |
| MRP Offline Application Form (1 pp, 0 characters) | A pure scan, no text layer at all | `ocr` |
| राहदानी निर्देशिका २०७१ (4 pp, Preeti font) | Genuine legacy Preeti | `preeti_convert` |
| ISO 3166-1-alpha-3 (6 pp, English) | A real English country-code list, nothing wrong with it | `usable` |

Sending all five to OCR would have been wrong for two of them. The corpus result: **12 `ocr` (157 pages, which is the real size of step 009), 1 `preeti_convert`, 4 `usable`.**

## The teaching point: a stage that only decides is worth building
Four documents that looked identical to the previous stage needed three different next steps. A router is cheap, and it stops us paying for the wrong fix. Notice also the order of the checks. The cheapest and most certain evidence goes first: Preeti is decided by the shape of the text, damage by 008b's existing verdict, an empty text layer by a plain emptiness check. The subtle heuristic runs last, only when nothing certain applies.

## New concepts

- **A junk text layer.** A scanned page is a picture. Someone's OCR tool may have placed an invisible text layer underneath it. `pdfplumber` extracts that layer like any other text, so you get thousands of Latin characters that are not words, such as `ilqrf,ffirfirRrfr`. This is more dangerous than a page with no text at all. An empty page is obviously broken. A junk layer looks like success: the extractor returns text, the character count is high, and nothing crashes.

- **Telling junk Latin from real English.** This is the heart of the step. We reuse `english_like_share` from [008a](008a-preeti-conversion.md): the share of tokens that look like English words. The junk scans measured 0.15 and 0.21. The real English list measured 0.80. Without this signal, the ISO list and राहदानी ऐन look alike, because both are "Latin letters, no Devanagari". Only the English-likeness separates them.

- **Decision precedence.** The order of checks in `route_document()` is a design decision, and a test covers each step of it:
  1. Preeti shape first. A Preeti document is full of Latin letters, so a later check would mistake it for a junk layer.
  2. 008b's damage verdict second. Routing does not second-guess the Devanagari check.
  3. An empty text layer third.
  4. The junk-layer heuristic last.

- **A Preeti font name is not enough.** The राहदानी नियमावली PDFs carry a font named `ABCEEE+Preeti`, yet they hold real Devanagari. If the router keyed on the font name, it would convert good text into gibberish. `is_preeti` follows the text's shape, as 008a established. The test `test_a_preeti_font_name_with_real_devanagari_text_is_not_converted` is the most important test in the file.

- **`None` versus `0` in evidence.** A `.docx` has no pages, so "0% of pages have images" would claim a measurement that was never made. `scan_evidence()` records `None` ("not applicable") for every page-based field. The character counts still come from the text, so they are honest for every file type. These sidecars exist so that a later reader can trust the numbers. A false zero is a lie that survives into every downstream decision.

- **Thresholds set inside a measured gap, not guessed.** The image-share bar is 0.5. The measured values were 1.0 for the scans and at most 0.1143 for everything else, so 0.5 sits in the gap. The English-share bar is 0.5, inside the gap between 0.21 and 0.80. The honest caveat: all of this was measured on **one** site's 17 documents. Treat these numbers as a floor, and re-measure when a second site arrives.

- **A sidecar keyed by content hash.** This is the same pattern as 008b. The file lives beside 007b's records, not inside them, so re-running extraction cannot wipe it. Its keys are `body_sha256`, the hash CLAUDE.md requires on every document. Reruns are byte-identical because there are no timestamps and the file is written through a temp file and `os.replace`, as in 008b.

## How it works
- `processing/routing.py` → `scan_evidence(text, pages)`: counts pages with images, pages without text, the image-page share, Latin and Devanagari characters, and whether all fonts are standard Latin fonts. The last one is evidence only, never a condition.
- `processing/routing.py` → `looks_like_junk_text_layer(evidence, english_like_share)`: true only when **every** condition holds: enough image pages, English-like share under the bar, Devanagari at most 2% of letters, and at least 200 Latin letters.
- `processing/routing.py` → `route_document(text, pages, damage_severity)`: runs the precedence above and returns `{route, reasons, evidence}`. It never returns text. The `reasons` list is what a human reads.
- `processing/routing_run.py` → `run(run_dir)`: reads the document index from 007b, loads each record, and checks that 008b has an entry for every hash. A missing entry is a loud failure naming the step to re-run. It then writes the sidecar.
- `processing/routing_run.py` → `report()`: prints the groups and the page total for `ocr`, which is the work list for step 009.

## Alternatives we didn't choose
- **Send all of `insufficient_text` to OCR.** Simple, and wrong for the Preeti document (converting it is cheaper and more certain than OCR) and for the real English list (OCR would waste time on a document that is already fine).
- **Key on the font name.** Rejected, because of the राहदानी नियमावली case above.
- **Store the route in 007b's records.** Rejected for the same reason as in 008b: the next re-extraction would silently remove it.
- **A dictionary check instead of `english_like_share`.** A better signal, but it needs a word list, and it is deferred. The share is cheap and its limits are documented.

## Honest limits
- `usable` means "no evidence of a problem was found". It does **not** mean "verified clean". This is the same floor as 008b.
- `ocr` means "needs OCR verification". It never means "discard".
- A mostly-Latin Preeti document with a damaged Unicode heading routes to `preeti_convert`, and the heading damage goes unrouted. This is rare, and it fails safe: the severity stays in `evidence`, and 008a converts only the lines it confirms as Preeti.
- `DISTRICT VERIFICATION SAMPLE` now sits in step 009's OCR queue as `partial`, based on a single lexicon hit in 423 Devanagari characters, with no images and no Latin. This is correct under "partial means verify", but step 009 should know about it when it prioritises the 157 pages.
- सङ्गठनात्मक चित्रपट routes `usable` even though its one page is an image. It has 989 Devanagari characters and 0 Latin letters, so the junk detector correctly stays silent. A page image with real text is not a junk layer.
- 008a's converter still has **no CLI and has never been run over the corpus**. The Preeti document has a route, but still no converted text.

## Try it yourself
`PYTHONUTF8` makes Python print Nepali correctly in PowerShell (see [008a](008a-preeti-conversion.md)).

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m pytest tests/test_routing.py -q

.venv\Scripts\python.exe -m processing.routing_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z

# The sidecar hash must match on every run (the file is byte-identical).
Get-FileHash data\processed\nepalpassport.gov.np\2026-10-12T032237Z\quality\routes.json -Algorithm SHA256
```

Expect `32 passed`. The CLI prints `12 ocr` (157 pages to OCR), `1 preeti_convert`, and `4 usable`. The SHA-256 should be `466208f592794ceb0e3217595366ba1d096352ae60f5e43dc086a5d657340516`. Run the CLI a second time and the hash must not change.

## Problems we hit
The main problem was a planning assumption, not a bug: that all five `insufficient_text` documents needed OCR. Measuring each one showed otherwise. No code bug was found in this step. The Preeti font-name case is guarded by a dedicated test, so a future change cannot quietly reintroduce it.

## What's next
**Step 009, OCR.** It is a Phase 1 blocker: 12 documents and 157 pages, and not one Act, Rule, Procedure or citizen charter in the corpus currently has trustworthy text. Start with a one-page spike, not a pipeline: render page 1 of a born-digital charter and OCR it with Tesseract `nep`. Compare the output with the damaged text layer.

**Open question for the developer:** should **008d** (apply the Preeti converter to the one `preeti_convert` document) come before 009? It would establish the "repaired text record" format on one deterministic document before Tesseract's rendering, DPI and language-pack variables enter. 009 will also need that format.

**The consumer contract (from 008b, still binding):** the routes describe the *text layer* of a `body_sha256`. Once 009 writes OCR text for the same hash, the chunker must prefer the repaired record. Otherwise a fixed document stays quarantined forever.

## Check your understanding
1. The राहदानी नियमावली PDFs have a font named `Preeti`, but routing does not convert them. Why not?
2. A `.docx` has an image-page share of `None`, not `0.0`. What goes wrong if it is `0.0`?
3. The junk-layer test uses `english_like_share`. Suppose the bar were moved from 0.5 to 0.9. Which real English document would be affected, and why does that matter?

<details>
<summary>Answers</summary>

1. The font name is only a hint. The text is real Unicode Devanagari, and converting it would corrupt it. Routing follows the text's shape, not the font name.
2. A `0.0` would claim we measured the page images and found none. We never measured them, because a `.docx` has no pages. Later readers would trust a number that was never produced.
3. The ISO list has no page images, so the image gate already keeps it `usable` whatever the bar. The real risk is an English document that does have images on its pages: at a 0.9 bar, a scanned English form with a real text layer (English-like share between 0.5 and 0.9) would be sent to OCR, costing time. Moving the bar also moves it outside the measured gap, so re-measure before changing it.
</details>
