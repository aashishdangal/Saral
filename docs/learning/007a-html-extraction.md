# 007a – Extracting text from the HTML pages

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We pulled the text out of the 102 kept HTML pages of run `2026-10-12T032237Z`. Every piece of text is tagged with where it came from (`dom` or `payload`), and the menu, footer and "useful links" that repeat on every page are removed. Output goes to `data/processed/<domain>/<run>/text/<sha>.json`, plus an `index.jsonl` (one summary line per page) and `shared_blocks.json` (explained below). The 17 kept documents (PDFs and .docx) are step 007b. Final state: 304 tests passed, 1 skipped (an opt-in real-model test), `ruff` clean, and no new dependency (`parsel` and `lxml` come with Scrapy).

## Why we did it
Step 006 produced a work list. Step 007a turns the HTML half of that list into clean text that chunking (012) and embedding can use. The quality of everything downstream, retrieval and answers and citations, is capped by the quality of this text. Two things went wrong or nearly went wrong here, and both are worth more than the happy path.

## The headline: a text filter was silently deleting the passport fees

Content on this site lives in two places: the visible HTML (the DOM) and the **Next.js flight payload** (data the page ships to its own JavaScript, see [005b](005b-crawler-discovery.md)). The payload is full of junk next to the real prose: CSS class names, SVG path data, JSON keys. So the first implementation had an `is_human_text` gate to separate prose from junk. It looked at the **letter ratio**: if less than 0.5 of the characters were letters, the string was thrown away.

The reviewer did not test it with made-up sentences. They tested it with the most valuable strings in the corpus, and **every one was rejected**:

`रु १०००`, `रु. ५,०००`, `शुल्क रु ५००० मात्र`, `३५ दिन`, `कार्यालय समय: १०:०० - ५:००`, `२०८१/०५/१२`, `Rs 100`, `NPR 5000`, `Rs. 5,000`, `Fee: 1,000`, `10:00 AM`, `Kathmandu`.

That is fees, durations, office hours, dates and a place name. Nothing crashed, no test failed, and the number of extracted pages was exactly right.

### Root cause 1: `isalpha()` and Devanagari
A **combining mark** is a character that does not stand alone but attaches to the letter before it. In Devanagari, vowel signs are combining marks. Try it:

```python
"क".isalpha()    # True   - a base consonant (category Lo)
"कि".isalpha()   # False  - "कि" is two characters: क + ि (the vowel sign, category Mc)
"१०००".isalpha()  # False  - Devanagari digits are category Nd, not a letter
"नेपाल".isalpha() # False  - the word "Nepal", in Nepali, is not alphabetic to Python
```

Every line above was run to check it, not reasoned about: `'नेपाल'` is `['Lo', 'Mn', 'Lo', 'Mc', 'Lo']`, so the country's own name fails Python's letter test. `str.isalpha()` is true only for Unicode letter categories (L\*). Combining vowel signs are in categories **Mn/Mc**, and Devanagari digits are in **Nd**. A Nepali sentence is full of vowel signs, so counting `isalpha()` characters undercounts its letters badly, and the "letter ratio" fell below 0.5 on perfectly good Nepali. This is the kind of Unicode fact that silently breaks Nepali text processing, and it will come back in later steps (Preeti conversion, 008, and chunk-size counting, 012). It is also why we normalise to NFC (the standard composed form, so the same word is always the same sequence of characters) before comparing anything.

### Root cause 2: a fee is mostly not letters
`Rs. 5,000` is mostly digits and punctuation, so it fails a letter ratio even in plain ASCII. The filter produced an absurd inconsistency: bare `1130` was kept while `१०००` was not.

### Measured damage
We re-ran the old gate against the new output to count what it would have lost: **39 distinct lines, 509 characters, across 80 pages** (11,425 characters counted per page, since a line on many pages counts each time). The lost lines included:
- The real passport fee text `पृष्ठको लागि रु. १२,००० ।- तथा` and `पृष्ठको लागि रु. २०,०००।-) तिर्नु पर्ने हुन्छ ।`, on 79 pages.
- The `३४` and `६६` passport page-count values.
- On `/concurrent-locations`: `Tel: +968 24696177; +968 24696883`, `Fax: +96824696772`, `Phone : +977-01-6614437 (C.D.O.)`, `P.O.Box 517, PC 116`, and district names such as Morang and Dhankuta. That page grew from 11,877 to 12,276 characters after the fix.

### The fix
- Treat Unicode categories **L\* and M\*** as letters.
- Keep a string when a digit appears together with a currency, time or duration token (`Rs`, `NPR`, `रु`, `दिन`, `मिनेट`, `घण्टा`, AM/PM), including glued forms like `Rs.1000`.
- Keep dates, `www.` hosts, emails, URLs, single Devanagari words, and capitalised ASCII words.
- Decide by **positive rejection signals** instead of a ratio as the final gate: React refs, JSON, inline CSS, ISO timestamps, SVG paths, class lists, lowercase identifiers, and digit-only strings that are not phone numbers. A string is dropped only if it looks like a known kind of junk, not because it fails to look like prose.

### The lesson (the reviewer's teaching point)
Any filter that decides "is this prose?" must have its tests built from the **most valuable strings in the corpus**: fees, dates, phone numbers, office hours. A filter that drops them never shows up as an error. Only reading the output caught it. Tests that use typical sentences will pass a filter that deletes exactly the strings a citizen came for. Compare step 006's lesson: a rule that looks fine on average can be wrong on the rows that matter.

## New concepts
- **Document frequency (DF):** for a block of text, the share of pages it appears on. A menu item appearing on 102 of 102 pages has DF 1.0.
- **Boilerplate removal as a frequency decision.** We do not list CSS selectors for the menu. We split every page into blocks, count the pages each block appears on, and drop blocks that appear on most pages. This generalises to the other 14 sites, where we will not know the selectors in advance.
- **The flight stream, in more detail.** Next.js sends the page's data as a stream of *rows* in many `self.__next_f.push(...)` calls. A row starting `T<hex length>` carries raw HTML whose size is given in *bytes* (so Nepali text needs byte counting, not character counting). Strings under `dangerouslySetInnerHTML.__html` carry rich text. And **chunks are split mid-string across `push()` calls**, so all chunks must be joined before parsing. Parsing them one at a time loses the text that straddles a boundary.
- **Provenance per segment.** Each piece of text records its source, `dom` or `payload`, so we can later say where an answer's words came from.

## How it works
- `processing/extract_html.py`: parses a page with `parsel`, reads the DOM text, decodes the payload (reusing `payload_chunks()` from `crawler/discovery.py` so there is still one decoder), applies the text gate, splits into blocks, and builds segments with `to_segments`.
- `processing/extract_run.py`: the CLI and `run()`. Reads step 006's `classification.jsonl`, extracts every kept HTML item, counts block document frequency across the run, removes chrome, writes output.
- `processing/site_rules.py` + `site_rules.toml`: the per-site settings (threshold, gap margin, expected chrome count).
- `tests/test_extraction.py`: includes the fee/date/phone/hours strings from the headline as test cases.

### Choosing the threshold from a gap
We measured the document frequency of every block in the run:
- about **1,514 blocks** appear on 0 to 10% of pages (page-specific text);
- **549 blocks on about 64%** of pages (this turned out to be the entire FAQ);
- **1 block at 88%** ("Department of Passports");
- about **114 blocks** on 90 to 100% (the real chrome).

Nothing sits between 0.65 and 0.88. A threshold of **0.5** would have deleted the whole FAQ: the surviving text collapsed to a median of 105 characters, with two pages at zero. So `chrome_df_share = 0.75` sits in the empty gap. The general move: **pick a threshold from a gap in a measured distribution, and record the measurement beside it** (it is in the config comment).

### Shared content is not chrome
Blocks between 0.5 and 0.75 are kept, but flagged `shared_content`. The set is saved to `shared_blocks.json` (549 blocks, 69,999 characters, each with its hash, page share and text), so step 010 can collapse duplicates without redoing this step's logic.

### The guard
Following step 006's rule that a calibrated threshold needs a loud failure, `run()` raises `ExtractionError` if any block's document frequency comes within `df_gap_margin = 0.05` of the threshold. The FAQ is at 0.64 and the next block at 0.88, so the guard fires if the FAQ drifts to about 0.70, warning *before* anything is deleted. A second check pins the expected chrome-block count (114, within 10%).

### Provenance: its honest limit
`to_segments` merges consecutive blocks from the same source and emits DOM before payload, so a page has **at most two segments**. "Per segment" really means "per source". The original interleaving of DOM and payload text is not preserved, and citations must never claim a finer position than that.

### Safe writing
Output is idempotent (identical hashes over two runs). `run()` reconciles 102 records against the 102 kept HTML items with an explicit `raise`. It writes the new files **before** deleting stale ones: if it deleted first and then crashed mid-run, we would have destroyed good data and have nothing to replace it. It only deletes names matching `[0-9a-f]{64}\.json`, and refuses to run if the output directory resolves inside the raw run directory (raw data is never touched).

## Results
- Chrome: 114 distinct blocks on 75% or more of pages; 11,616 block removals across the kept items.
- Surviving characters per page: min 18, median 70,638, max 72,535. Page-specific only (shared excluded): min 18, median 650, max 12,276.
- `/concurrent-locations`: 12,276 characters, **every one from the payload, zero DOM segments**. It is the one page whose office contacts exist only there, which is why payload extraction exists.
- **8 shell pages**, not the 7 expected: the seven legal pages plus `/ne/pages/Organizational-structure`. Each records a `document_url` on `verification1.nepalpassport.gov.np` and is flagged `text_in_document`. They legitimately have no text of their own.
- **7 pages flagged `short_text`**, all exactly 18 characters: "No contents found." We checked the stored bytes; these are genuinely empty pages on the government site, not an extraction failure.
- No Preeti-looking text was seen in the HTML, but that was a grep, not a detector. Step 008 does the real work.

## The most consequential number: 98.4% is duplicated
Of 5,607,784 extracted characters, **5,519,177 (98.4%) are shared** between pages. Every one of the 79 `/process/` pages embeds the entire FAQ verbatim (69,863 characters), so each page's own unique contribution is a median of just **650 characters**.

Consequence: a chunker run on this would embed the same FAQ 79 times, and retrieval would return the same answer from 79 different URLs, leaving step 016 (citations) to cite an arbitrary one. So **dedup (step 010) is now a prerequisite for chunking (step 012), not an optimisation.**

## Alternatives we didn't choose
- **A selector list per site** to strip menus: precise, but needs hand work on every site and breaks when the site's layout changes. Document frequency needs neither.
- **A letter-ratio prose filter:** the headline of this note.
- **A lower threshold (0.5):** deletes the FAQ.
- **Deleting first, then writing:** loses good data if the run fails midway.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m processing.extract_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z
.venv\Scripts\python.exe -m processing.extract_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z --show concurrent-locations
pytest
```
The first command extracts the run and prints a summary. `--show concurrent-locations` prints that one page's text so you can see the phone numbers. If the drift guard fails the CLI exits non-zero (check `$LASTEXITCODE`). If `classification.jsonl` is missing it prints "Run step 006 first". Run the first command twice and compare `Get-FileHash` of `index.jsonl` to see idempotence.

## Problems we hit
The silent fee-deleting filter (above), caught in review by testing with real fee, date and phone strings. The 8th shell page (`/ne/pages/Organizational-structure`) was a surprise but correct.

## What's next
**Step 007b: PDF and .docx extraction** for the 17 documents, using `pdfplumber`. It was chosen because it exposes per-character font names (step 008 needs these to detect Preeti) and tables (for fee schedules). PyMuPDF was rejected: it is AGPL, which is a poor fit for a public-facing product. Then **008, Preeti conversion**, where the citizen charter PDF is the test case. Carry forward: dedup before chunking, and the `district_list` / `mission_list` data API is still an open TODO.

## Check your understanding
1. Why does `"कि".isalpha()` return `False`, and why did that make a fee line disappear?
2. Why is `chrome_df_share = 0.75` safe but 0.5 destructive on this run?
3. A page has one `dom` segment and one `payload` segment. Can a citation say the fee appears "after the second paragraph"? Why or why not?

<details>
<summary>Answers</summary>

1. `कि` is a consonant plus a vowel sign, and the sign is a combining mark (category Mc), not a letter, so `isalpha()` fails on the whole string. Devanagari digits (Nd) fail too. A letter ratio then dropped below 0.5 and the line was discarded, with no error.
2. The FAQ block sits at about 0.64 and the next block at 0.88, with nothing between 0.65 and 0.88. 0.75 is in that empty gap. 0.5 is below the FAQ's 0.64, so the whole FAQ was treated as chrome and deleted.
3. No. A page has at most two segments, one per source, and the original interleaving is not preserved. A citation can say which source the text came from, not its position within the page.
</details>
