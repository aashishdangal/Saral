# 008d – Applying the Preeti converter, and quarantining what it produced

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We ran [008a](008a-preeti-conversion.md)'s Preeti converter on the one document that [008c](008c-document-routing.md) routed to `preeti_convert`: राहदानी निर्देशिका (पहिलो संशोधन) २०७१. A new CLI, `processing/preeti_run.py`, writes a repaired-text record in the same shape as the OCR record from [009](009-ocr.md), at `data/processed/<host>/<run>/preeti/<body_sha256>.json`. The conversion ran, and **the output is measurably wrong.** The record is marked `verified: false` and `safe_to_chunk: false`, so nothing downstream should embed it. The step has 36 tests in `tests/test_preeti_run.py`; the full suite is 547 passed, 1 skipped.

**The teaching point: a converter's honesty signals only cover the failures it can see.** Our converter reported exactly the keys it refused to map, and that list was short. The real defect is characters it mapped confidently into the wrong position. Only an independent detector, run on the converter's output, could see it.

## Why we did it
008a built the converter but had no CLI, so it had never run on real data. CLAUDE.md is firm that Preeti text must become Unicode before chunking and embedding, and this passport directive is the only genuinely Preeti document we have. Running it also tests the record format 009 set, with a real Preeti input rather than an OCR one.

## The finding that defines the step
We ran [008b](008b-unicode-damage.md)'s damage detector on our own output. The verdict is `partial`, for the reason `known_bad_forms_found`. The converted law contains `नपे ाल` twice. That exact string is one of 008b's `KNOWN_BAD_FORMS`, a corruption signature first seen in the PDFs. So our converter emits the damage our detector quarantines, and the word नेपाल comes out misspelled.

A scan for misplaced matras (a vowel sign at the start of a word, or two vowel signs in a row) finds **at least 19 words** on the live run, for example `सरकारले े`, `निर्देशिकाकोे`, `दहे ायका`, `रहके ा` and `निदेिर्शका`. The count is a floor. Each of these is valid Devanagari, so nothing can say how many more there are.

The record keeps two numbers. The live count is recomputed on every run. The earlier hand measurement (11 words, dated 2026-10-12) is kept as `reference_measurement`. Keeping both shows that the first estimate was also only a floor.

**Why `unmapped` could not catch this.** The converter reports 9 characters it refused to map across the four pages. Those are real and worth reading, but they are not the problem. A wrong position still produces a legal Devanagari character, so no counter fires. An empty `unmapped` list would not have proved the text right.

## New concepts

- **Valid-but-wrong Unicode.** `ननयमावली` and `नपे ाल` are both legal strings. [008b](008b-unicode-damage.md) proved this about the PDFs' own text layers. This step proves it about *our code*: the converter's output has the same property, so the same independent check is needed.
- **Quarantine as record data, not a warning.** The CLI prints `QUARANTINED`, but a chunker never reads the terminal. It reads the JSON, so `verified` and `safe_to_chunk` live inside the record. A warning that only a human sees is not a safety gate.
- **Computing a flag instead of asserting it.** `safe_to_chunk` is `complete AND severity == "clean" AND misplaced matras == 0`, recalculated on every run in `quarantine()`. If the converter is later fixed, the flag updates with it. A flag set by hand could drift out of date without anyone noticing.
- **Why `assume_preeti=True` is dangerous.** It skips the document and line gates, and it is **not idempotent**. Converting `-!_` gives `(१)`. Converting `(१)` again gives `९१०`. The protection therefore lives in the data flow: `build_record()` always reads the 007b record, never our own output. A spy test (monkeypatch replaces a function with a wrapper that records its calls) asserts that the flag is never passed. A second test shows that converting our output again changes nothing.
- **Gates that fail safe, and what that costs.** The line `;lsg ] 5 .` failed the per-line test and stayed as raw Preeti inside a converted page. Forced conversion of that line gives `सकिन े छ ।`. The intended reading is सकिने छ ।, "shall be possible", and the stray े is the same matra defect in miniature. The planner decided to keep the raw line **verbatim** rather than blank it. Deleting a clause from a law to tidy our output is worse than leaving it visibly unconverted, and `safe_to_chunk: false` already keeps it out of embeddings.
- **Ambiguity no code can resolve.** In Preeti the key `5` is छ, so a bare `5` is either a number or a letter. Only the PDF can settle it, and this document has 8 such tokens. The key `3` is घ, which matters because Nepali legal clauses are lettered (क) (ख) (ग) (घ). So a bare line `1`, `2` or `3` could be a page footer or a clause letter. The review list ignores one-character lines, so a clause letter could be silently left out of review.
- **Choosing an empty-page rule so failures are loud.** The first version used a character-count threshold of 10. But 008a's own minimum for conversion is 8 characters, so a real 8–9 character Preeti heading would have failed to convert and then been filed as "empty", silently dropping text from a law. The replacement rule is about content: a page is empty only if it has **no letters at all**. A refused heading now fails loudly. This rule is *chosen*, not measured. Its only data point is page 4, which holds a single Calibri page number, `4`.

## How it works
- `processing/preeti_run.py` → `work_list()`: reads `quality/routes.json` ([008c](008c-document-routing.md)) and keeps the documents routed `preeti_convert`.
- `processing/preeti_run.py` → `load_pages()`: reads the 007b record `text/<body_sha256>.json`. This is the original extraction, never our output.
- `processing/preeti_apply.py` → `convert_page()`: calls `preeti_to_unicode()` in default gated mode, with the page's font names. A refused page gets status `failed` and its text is blanked. Every honesty field (`skipped_lines`, `unmapped`, ambiguous digits) is kept.
- `processing/preeti_apply.py` → `is_empty_page()` and `misplaced_matras()`: the empty-page rule and the word-level matra scan.
- `processing/preeti_apply.py` → `quarantine()`: runs 008b's `detect_unicode_damage()` on the joined text and computes `safe_to_chunk`.
- `processing/preeti_apply.py` → `build_record()`: converts each page and writes the fixed fields: `supersedes_text_layer: true`, and `tables_recovered: false` with the reason `table_text_is_unconverted_preeti`. The tables were extracted, but their cells are still raw Preeti.
- `processing/preeti_run.py` → `run()`: writes each record and the index with no timestamps, so a second run is byte-identical. It refuses to delete existing records if `routes.json` has been emptied.
- `processing/preeti_run.py` → `report()`: prints one `REVIEW` line per page, which tells a reviewer which PDF page to open.
- `processing/extract_run.py`: `load_json()`, `ROUTES_NAME` and `SIDECAR_INDEX_NAME` moved here from `ocr_run.py`, so a pure text step no longer imports `pypdfium2`. A subprocess test checks that the OCR stack is not loaded.

## Alternatives we didn't choose
- **`assume_preeti=True` for every page.** Rejected: it skips the gates, and a second pass corrupts the text.
- **A character-count rule for empty pages.** Rejected for the reason above.
- **Blank the unconverted line `;lsg ] 5 .`.** Rejected: silent deletion from a law is worse than visible raw text, and the flag already protects it.
- **Fix the matra defect first, then convert.** Rejected for this step. The matra fix is its own step, with its own review. Shipping a quarantined record now gives that step a measurable target.
- **Set `verified: true` after reading the output.** Not possible: no one has compared the text with the PDF.

## Try it yourself
`PYTHONUTF8` makes Python print Nepali correctly in PowerShell (see [008a](008a-preeti-conversion.md)). Without it, the one-line check below failed with a `UnicodeEncodeError` on the Windows console.

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m pytest tests/test_preeti_run.py -q

.venv\Scripts\python.exe -m processing.preeti_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z

$env:PYTHONUTF8 = "1"
.venv\Scripts\python.exe -c "import json; r = json.load(open(r'data\processed\nepalpassport.gov.np\2026-10-12T032237Z\preeti\2582817bd6e27762df8d192873586ab70d34817d5de5c23900ba7af6976b9c2d.json', encoding='utf-8')); print(r['verified'], r['safe_to_chunk'], r['damage_check']['severity'])"
```

Expect `36 passed`. The CLI prints the status line `converted, NOT VERIFIED, QUARANTINED (safe_to_chunk=false)`, a damage check of `partial` with at least 19 misplaced-matra words, one `REVIEW p2` line that lists `(31, ';lsg ] 5 .')`, and exit code 0 because every page was accounted for. The last command prints `False False partial`. Run the CLI twice and compare the file hashes: they should match.

## Problems we hit
- **The empty-page threshold.** The first version used a magic number, 10. Its failure mode was silent: it would have filed a real short heading as an empty page. The content rule fixed it.
- **The forced conversion of one line still shows the defect.** While checking this note, we forced the skipped line and got `सकिन े छ ।`, not the intended `सकिने छ ।`. The stored record keeps that line raw, so it is not in the text. At the time we read this as evidence that 008a's matra placement was the cause. **It was not — see the correction below.**
- **The Windows console.** A one-line check without `PYTHONUTF8` crashed with `UnicodeEncodeError`, because cp1252 cannot print Devanagari. Set the variable first.

## What's next
**008e: repair the transposed glyphs in the source** (not 008a's matra placement — see the correction below). Then re-run 008d and re-check with 008b. A human must still compare the text with the PDF before this document can be chunked. **010 (dedup and metadata tagging)** can run now on the OCR'd text. **009b (fee tables)** still blocks any answer that quotes a fee.

## Check your understanding
1. `safe_to_chunk` is computed from three conditions instead of being stored as `false`. What goes wrong with a stored value once the converter is fixed?
2. Our `unmapped` list holds 9 characters, yet the text is wrong in at least 19 words. Why don't those 9 explain the errors?
3. Why must the converter read the 007b record, never its own output?

<details>
<summary>Answers</summary>

1. A stored value stays `false` even after the converter is fixed and the damage check is clean. The computed value updates with every run, so the record cannot disagree with the evidence behind it.
2. The 9 characters are keys the converter refused, so they are visible gaps. The 19+ errors are characters mapped confidently into the wrong position. They produce valid Devanagari, so no counter fires on them.
3. The converter is not idempotent. Converting `-!_` gives `(१)`, and converting that again gives `९१०`. Reading our own output would silently corrupt it.
</details>

## Correction, 2026-10-12 (added after step 008e)

**The diagnosis in this note was wrong, and it was the planner's, not the coder's.** This note said
008a's matra placement was the cause of `नपे ाल`. Step 008e tested the converter directly and it maps
correctly: `g]kfn` -> नेपाल, and six other words besides. All right.

**The real cause is in the source.** The PDF's text extraction emits some Preeti glyphs *transposed*,
with the `]` glyph (े) one position too far right. The same document contains both `g]kfn`
(well-formed) and `gk]` (scrambled), so it is extraction noise, not a spelling. Likewise `bx]` for
`b]x`, `/xs]` for `/x]s`, and a `{` transposition in `lgb]l{zsf`.

008e repairs it conservatively: it fires only where the converted result is **provably illegal**
Devanagari, and leaves every ambiguous case alone. That fixed 8 words and `नपे ाल` is gone; misplaced
matras fell from 19 to 11, and 008b now reports `clean`. **The document is still quarantined**, because
`clean` means "no evidence found" and 11 mangled words remain.

**Why the wrong diagnosis was tempting, which is the lesson.** `नपे ाल` really is a misplaced matra, so
"the matra placement is broken" explains the symptom perfectly. It was still wrong about *where* the
break was. 008b's own note warns about exactly this: a hypothesis that explains one vivid example is
not thereby the general cause. Testing the converter on seven known words cost about a minute and
settled it.

**And a second hypothesis is still open, deliberately unverified.** The output reads `प्रमाणापत्र`,
`विशेषा` and `कारणावश` — a spurious ा after ण and ष — which suggests `0f` should map to ण and `if` to
ष as *pairs*, exactly as `If` -> क्ष already does in `preeti_map.py`. The public Preeti charts
**conflict** on where ष sits (variously `i`, `s` and `k`), so this was NOT acted on. It needs checking
against the font's own glyphs first. The note is recorded in `processing/preeti_map.py` beside the two
entries. These errors are legal Devanagari, so neither the repair nor 008b can see them — which is
probably why this document is still untrustworthy despite a `clean` verdict.
