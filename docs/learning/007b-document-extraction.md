# 007b – Extracting text from the PDFs and the .docx

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We extracted the 17 kept documents of run `2026-10-12T032237Z` (16 PDFs and 1 `.docx`) into the same `data/processed/<domain>/<run>/text/` folder that [007a](007a-html-extraction.md) writes to. For each document we record the text per page, the **font names** used, the structural tables, and counts of how many characters are Devanagari, Latin and so on. The point of this step is **evidence, not repair**: we do not fix any encoding here. Step 008 fixes encodings, step 009 does OCR. Final state: 332 tests passed, 1 skipped, `ruff` clean.

## Why we did it
These 16 PDFs are the only place the law, the fees and the citizen charter actually exist. The HTML pages that point at them hold only 48 to 364 characters each. If this text is wrong, every later step (chunking, embedding, answers) is built on sand. So before repairing anything we needed to measure what state the text is really in. The answer was a surprise.

## The headline: three different encoding problems, not one
Step 008 was planned as "Preeti detection and conversion". **Preeti** is an old font family in which the keys of a normal Latin keyboard are drawn as Devanagari glyphs, so the file stores the letters `g]kfn` but the screen shows नेपाल. The documents turn out to be in **three** states, and only one is Preeti.

1. **Genuine Preeti.** `राहदानी निर्देशिका (पहिलो संशोधन), २०७१` extracts as `/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!`. Its font is `EYMCQG+Preeti`, 1,714 characters. This is the case step 008 was designed for. It looks obviously broken, which makes it the *easy* case.
2. **Plausible-looking but wrong Unicode.** The citizen charter `2083_5_17_1f414175c3.pdf` extracts as `नपे ाल सरकार / परराष्ट्र मन्त्रालय, / राहदानी विभाग / नागररक बडापर`. This is real Devanagari with wrong characters: `नागररक` for नागरिक, `सेिाहरू` for सेवाहरू, `अधधकारी` for अधिकारी, `नपे ाल` for नेपाल. Here `ि` stands in for `व`, and `ध` for `नि`. It has 7,633 Devanagari characters in fonts `ABCDEE+Kalimati` and `ABCDEE+Nirmala UI`. **This is the dangerous case**, because every automated check passes: the script is right, the text is Devanagari, nothing looks broken. A RAG system would quote it confidently to a citizen.
3. **A scan with a junk OCR layer.** `राहदानी ऐन, २०७६`, the Passport Act, the law itself, is 16 pages of images (2 to 4 per page). Its only font is Helvetica, it contains **zero Devanagari characters**, and its text layer reads `ilqrf,ffirfirRrfr`. We rendered page 1 during verification: it is a scanned Nepal Rajpatra title page with perfectly clear Nepali that no text extractor can read. A Preeti converter would do nothing for it. `Sample of Application for Enlistment` has the same signature.

The consequence, plainly: **step 008 is three problems, and step 009 (OCR) is mandatory rather than "high-value documents only", because the Act is a scan.**

## The subtlety that matters most: a correct-looking font map can still be wrong
First, some background.

- **Glyph:** the drawn shape of a character. A PDF does not store "text" the way a `.txt` file does. It stores instructions like "draw glyph number 57 at position (100, 200) using font X".
- **`/ToUnicode` map:** a table inside the PDF that says "glyph 57 means the Unicode character `न`". Without it, an extractor has to guess what the glyph codes mean. With a wrong one, it confidently reports the wrong letters.
- **`ABCDEE+Kalimati`:** the `ABCDEE+` prefix means the font is a **subset embedded** font: only the glyphs this document uses were copied in, under a random six-letter tag.

Our first explanation of the charter was "100% of its Devanagari sits in fonts lacking a `/ToUnicode` map". That is true only **by font name**. Independent verification showed that each font name in that PDF covers **two objects**, one with a map and one without. And **page 1 uses a Kalimati object that HAS a map and still extracts `नपे ाल`**. So a *wrong or mis-ordered* map does the same damage as a missing one.

The general lesson: **font metadata is evidence, not proof.** The only reliable test of whether extracted Nepali is correct is comparing it with expected Nepali (a dictionary or word-form check), not inspecting the PDF's internals. To help step 008 know where to look, each record has a new `font_resources.mixed_map_font_names` field listing exactly the names that are double-mapped (for example `ABCDEE+Kalimati`, `ABCDEE+Mangal` and `ABCEEE+Preeti` in the 2077-1 regulations).

## Being honest about a flag's floor
`suspect_encoding` fired on 7 documents: Proactive Disclosure, नियमावली २०७७-१, राहदानी ऐन, charter 2083_5_17, नियमावली २०८१, निर्देशिका २०७१ and संगठन चित्रपट. The thresholds live in config with the measurements beside them (the same habit as 007a's threshold gap). But the flag has **known misses**, now recorded in the code and config too:

1. The Passport Brochure is damaged (`ऄन्तरावविय` for अन्तर्राष्ट्रिय) at **7.8%** of its Devanagari characters, which is below the roughly 8% floor, so it is unflagged. The CLI prints `partial map loss 7.8% (1184/15102 Devanagari chars), not flagged`.
2. The 6-page citizen charter reads `नागररक` but has no characters in map-less fonts *by name*, so it is invisible.
3. `राहदानी नियमावली २०७७` reads `ननयमावली` from an apparently wrong map, and is unflagged.
4. `Sample of Application for Enlistment` is a scan, but the title signal needs a Devanagari title and its title is Latin.
5. Wrong text from a font that *has* a map is invisible by construction.

So the CLI prints a closing note: **no `suspect_encoding` flag means "no evidence found", NOT "verified clean".** The general principle: a heuristic's output must say what it cannot see, because the next person will read an absent flag as a guarantee.

## Other measured results
Characters / pages / tables per document:

| Document | Chars | Pages | Tables |
|---|---|---|---|
| Passport Brochure | 21,167 | 11 | 17 |
| Proactive Disclosure | 37,412 | 25 | 35 |
| नियमावली २०७७-१ | 43,359 | 35 | 2 |
| नियमावली २०७७ | 42,038 | 36 | 2 |
| कार्यविधि २०७८ | 25,789 | 14 | 0 |
| राहदानी ऐन | 13,777 | 16 | 0 |
| Charter 2083 | 11,087 | 7 | 6 |
| 6-page charter | 10,060 | 6 | 6 |
| ePassports | 10,660 | 5 | 22 |
| नियमावली २०८१ | 5,788 | 4 | 0 |
| ISO 3166 | 4,721 | 6 | 6 |
| निर्देशिका २०७१ | 4,502 | 4 | 0 |
| संगठन चित्रपट | 1,311 | 1 | 0 |
| Enlistment sample | 1,041 | 1 | 0 |
| District verification | 546 | 1 | 0 |
| MRP form | 0 | 1 | 3 |
| `.docx` | 3,369 | n/a | n/a |

- Note that राहदानी ऐन has 13,777 characters yet is a scan: those are the junk `ilqrf,ffirfirRrfr` characters. A character count says nothing about quality.
- **99 tables across 9 documents.** Not all are real tables. The MRP form's 3 sit on a page with **no text layer at all** (ruled boxes), and the Brochure's first "table" is a page-layout box with prose spread across cells. So each table now carries `n_rows`, `n_cols`, `non_empty_share` and `bbox` (its position box on the page), so step 012 need not re-derive them.
- Exactly **1 page of the 16 PDFs has no text layer**: the MRP offline application form. It is a step 009 OCR candidate.
- Every record carries `tables_included_in_text: true`, because `extract_text()` already contains the table cells. Step 012 must embed the text **or** the table rows, never both, or the same fee schedule lands in two chunks.
- `राहदानी नियमावली २०८१` mixes ASCII and Devanagari digits in one string (`208१`), so digit normalisation has real work to do later.

## How it works
- `processing/extract_docs.py`: the readers. A PDF reader built on `pdfplumber` (text per page, fonts, tables, script counts) and a `.docx` reader built on `python-docx`. `python-docx` reaches `lxml` through `document.element.body.iterchildren()`, which walks paragraphs and tables in their real document order.
- `processing/extract_docs_run.py`: the CLI and `run()`. Reads step 006's `classification.jsonl`, extracts the kept documents, writes records and `index_documents.jsonl`.
- `processing/extract_run.py` and `site_rules.py` / `site_rules.toml`: touched so the two extractors coexist (below), and for the new thresholds.
- `tests/test_doc_extraction.py`: the tests. The test PDFs are **built byte by byte inside the test** (objects plus an xref table, no library, no government file committed). One quirk worth recording: without a `/FontDescriptor`, pdfminer names the font "unknown".

### No prose filter, only NFC
We apply **only NFC normalisation** to document text. Remember 007a, where a prose filter silently deleted the fees because `str.isalpha()` is `False` for Devanagari digits and combining marks. Here we keep everything and let later steps judge.

### Dependencies: only direct imports are pinned
`requirements.txt` gained `pdfplumber==0.11.10`, `pdfminer.six==20260107` and `python-docx==1.2.0`. We pin only what our code imports directly. This follows the `certifi` precedent: it is pinned because the crawler imports it directly. The transitive set (what those libraries themselves need) is deliberately left to the resolver, so pip can pick compatible versions instead of us fighting a hand-written lock list.

### Two extractors, one output directory
007a and 007b both write to `text/`. Each keeps its own index (`index.jsonl` and `index_documents.jsonl`) and each deletes only hashes listed in **its own** previous index. This prevents a real bug: 007a used to delete any `[0-9a-f]{64}.json` file it did not recognise, which would have silently wiped all 17 document records. A collision guard also raises if a hash about to be written is listed in another extractor's index. And a kept document whose type has no reader raises `ExtractionError` instead of being skipped silently.

### Crash-safe ordering
The order is: **write records, then delete stale files, then replace the index** via a temp file and `os.replace` (an atomic swap). A crash at any point leaves a consistent state: before the swap, the old index still points to files that all still exist; after it, the new index points to files that were already written. The old order (index first) would have lost data: a crash right after writing a new index would describe records that were not written yet, or after deleting, files the old index still promised.

## Alternatives we didn't choose
- **Repairing encodings now:** mixes evidence-gathering with fixes, and we did not yet know there were three problems.
- **PyMuPDF:** rejected in 007a (AGPL licence).
- **Trusting the font list as a verdict:** the double-mapped fonts prove it can be wrong.
- **Pinning the full transitive set:** brittle for little gain here.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m processing.extract_docs_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z --show
pytest
```
`--show` prints each document's first 300 characters and its fonts. Look for the three states above: `/fxbfgL ...`, `नागररक`, and `ilqrf,ffirfirRrfr`. Check the closing note about what an absent flag means. If you then run the HTML step (`processing.extract_run`), the document records stay byte-identical; a test pins this in both directions (HTML after documents, and documents after HTML).

## Problems we hit
The explanation "missing `/ToUnicode` map" was accepted at first and then overturned by independent verification (page 1 of the charter). The reviewer's teaching point: a PDF that extracts as Devanagari-looking text is not necessarily correct. When a font has no usable `/ToUnicode` map the extractor guesses from glyph codes, giving `नागररक` for नागरिक, which no script-ratio check can catch. The font list is the evidence, and an unflagged document still needs a human look.

## What's next
**Step 008**, now **three** jobs: a Preeti converter for the one genuinely-Preeti document; a per-font remap (or a word-form check) for the plausible-but-wrong group; and routing the scans to step 009's OCR, which is no longer optional because the Act is one of them. Carry forward: dedup (010) before chunking (012); tables must not be double-embedded; and a pipeline-only versus API-only `requirements.txt` split before the step 023 deploy, since this step added `pillow`, `cryptography` and `pypdfium2` to a file the free-tier API also installs.

## Check your understanding
1. Why is the charter (`नागररक`) more dangerous than the Preeti document (`/fxbfgL`)?
2. Why is OCR now mandatory rather than optional?
3. A document has no `suspect_encoding` flag. What can you conclude?

<details>
<summary>Answers</summary>

1. The Preeti text looks obviously broken, so anyone notices. The charter is real Devanagari with wrong letters, so script checks pass and the wrong text would be quoted confidently.
2. The Passport Act, the law itself, is a scan with a junk text layer and zero Devanagari characters. Only OCR can read it.
3. Only that no evidence was found. The flag has known misses (for example a 7.8% damaged brochure and wrong text from fonts that do have a map), so it is not a guarantee of clean text.
</details>
