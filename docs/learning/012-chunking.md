# 012 – Chunking: cutting text into pieces a model can embed, without losing a character

**Phase:** 1 · **Date:** 2026-10-19 · Committed straight to `main` (no issue, no PR)

## What we did
We added `processing/chunk.py` (pure logic that splits text), `processing/chunk_run.py` (the CLI) and `tests/test_chunk.py`. For each processed run, `python -m processing.chunk_run <processed run dir>` writes three files under `chunks/`: `chunks.jsonl` (one chunk per line), `skipped.json` (every record that produced no chunk, with a reason) and `index.json` (settings and size numbers). Nothing is embedded and no database is touched; that is step 013.

Measured on all 17 Phase 1 sites: **49,392 chunks** from 10,179 records, 20,574,379 bge-m3 tokens, 125.4 MB of text, and 101.2 MB of vectors if we stored them. 690 records produced no chunk: 427 below the letter floor, 240 already quarantined upstream, 22 empty after the shared-FAQ strip, 1 incomplete OCR.

## Why we did it
An embedding model turns a piece of text into one list of numbers (see [003](003-embedding-backend.md)). That one list has to stand for the whole piece. A 683-page customs tariff squeezed into one vector would be a blur of everything and match nothing well, and `bge-m3` accepts at most 8,192 tokens anyway. So before embedding, each document is cut into **chunks**: pieces small enough to be about one topic, and the unit that retrieval returns and the answer cites. Pipeline position: crawl, process (dedup 010a, tags 010b), **chunk (012)**, embed (013), retrieve, answer.

## New concepts
- **Token.** The model does not read characters; its **tokenizer** first cuts text into sub-word pieces called tokens. "passport fee" is 3 tokens. We size chunks in tokens, because tokens are what the model's limit counts. Measured here: **2.91 characters per token** across the corpus.
- **Tokenizer vs embedding model.** The tokenizer is a small lookup (a few MB) that only counts and cuts. The model (about 2.2 GB, still not downloaded on this machine) does the maths. We only need the tokenizer to size chunks. `get_tokenizer()` lives in `rag/embeddings.py` because documents and queries must be tokenized and embedded by the same model, so exactly one file may know which model that is (`MODEL_NAME`).
- **Chunk size and overlap.** Target is 512 tokens (`TARGET_TOKENS`), roughly 1,500 characters here: enough for a whole fee table, small enough to be one topic. **Overlap** repeats the tail of one chunk at the start of the next (77 tokens, 15%, `OVERLAP_TOKENS`), so a fact sitting on the boundary, such as a fee and its currency, is whole in at least one chunk. The overlap starts on a line or word boundary, never mid-word, because a half word hands the embedder a broken token.
- **The round-trip invariant (the heart of the design).** Every chunk is a plain slice of the source text, and records `overlap_chars`: how many of its leading characters are repeated from the previous chunk. So if you take each chunk, drop its first `overlap_chars` characters, and join them in order, you get the source text **exactly**. Tiny example: source `"abcdef"` becomes chunks `"abcd"` (overlap 0) and `"cdef"` (overlap 2); `"abcd" + "ef"` is `"abcdef"`. This is what lets a citation quote a chunk with certainty that the words are on the page. It is why nothing is ever "cleaned" or re-joined with a different separator inside a chunk.
- **Greedy packing over a split ladder.** *Greedy* means: add pieces to the current chunk until the next one would not fit, then start a new chunk. The pieces ("atoms") come from a ladder of boundaries, coarsest first: blocks (blank lines), lines, sentences, then a hard word window. The ladder is walked only as far as needed: a piece that already fits 512 tokens is not split further. The order follows the corpus, not theory: 9,171 of 10,628 records contain **no blank line at all**, so paragraphs are mostly unavailable; lines run a median of 39 characters, so the line is the workhorse. Sentences exist only for the 254 lines over 1,000 characters. The hard window fired on just 20 records (156 chunks).
- **The danda as a number separator.** `।` ends a sentence, but in this corpus it also separates numbers: `२०८३।०८४` is a fiscal year and `२०८२।१२।०४` a date. Splitting there would cut a date in half. `_SENTENCE_END` therefore refuses a danda with a digit on both sides.
- **`embed_prefix`.** A chunk from the middle of a long document says nothing about its subject, and step 005 found all 86 of nepalpassport's `/process/` pages share one identical `<title>`. So each chunk stores `embed_prefix` (title plus office name) as a *separate* field. `text` is never modified, so citations and full-text search see real page text. Step 013 decides whether to prepend the prefix when embedding.
- **`halfvec(1024)` arithmetic.** A vector has 1,024 numbers; `halfvec` stores each in 2 bytes, so 2,048 bytes per vector. 49,392 x 2,048 = 101.2 MB before any index.

## How it works
- `processing/chunk.py` → `_atoms()`: recursively splits a record down the ladder (`_split_after` for blocks and lines, `_split_sentences`, then `_hard_windows`), stopping as soon as a piece fits.
- `processing/chunk.py` → `chunk_text()`: the greedy packer. It tracks its character position by summing atom lengths, which is exactly why every splitter must return pieces that re-join to their input.
- `processing/chunk.py` → `_overlap_start()`: finds the last 77 tokens by binary search, then moves forward to a line start or word start.
- `processing/chunk.py` → `chunk_all()`: applies the letter floor (`MIN_LETTERS = 30`, drops "No contents found." stubs), copies tag fields onto every chunk, and builds `citation_urls`. The 46 chunks of the shared-FAQ owner page carry all 79 URLs (the owner plus the 78 pages whose copy was stripped in [010a](010a-dedup.md)); otherwise those 78 pages would vanish from citations.
- `processing/chunk.py` → `build_index()`: totals, token percentiles, and per-`document_type` and per-`language` breakdowns.
- `processing/chunk_run.py` → `run()`: reads everything first, then writes with sorted keys and no timestamps, so a second run is byte-identical (same discipline as 007 onward). `bge_m3_token_counter()` wraps `get_tokenizer()`; the tests pass a fake counter such as `len(text.split())` instead.
- **Exit codes:** 0 clean (including hard-window use); 1 could not run; 2 a chunk over 1,024 tokens, or a record above the floor that produced no chunk.

## Alternatives we didn't choose
- **Fixed-size character windows.** Simple, but cuts words, dates and table rows anywhere. We cut at boundaries the text already has.
- **Paragraph splitting only.** Most records have no blank lines, so we would get one huge chunk per record.
- **Semantic chunking** (embed sentences, cut where meaning shifts). Needs the model we have not downloaded, is slow, and its output is hard to audit. Ours is deterministic and testable.
- **Writing the title into `text`.** Breaks quoting and full-text matching; hence the separate `embed_prefix`.
- **Truncating to the model limit.** Unneeded: the 1,024 cap is far below 8,192, so nothing is truncated.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
.venv\Scripts\python.exe -m pytest tests/test_chunk.py -q        # 27 passed

# The round trip on tiny sizes: 7 chunks, True
.venv\Scripts\python.exe -c "from processing import chunk as c; c.TARGET_TOKENS=20; c.OVERLAP_TOKENS=4; c.MAX_TOKENS=40; c.ATOM_LIMIT=36; n=lambda t: len(t.split()); text='line one is here\nline two is here too\n'*10; ch=c.chunk_text(text,n); print(len(ch), ''.join(x.text[x.overlap_chars:] for x in ch)==text)"

# The danda inside a year is not a sentence end, the one after 'मा' is:
.venv\Scripts\python.exe -c "from processing import chunk as c; print(c._split_sentences('वर्ष २०८३।०८४ मा। अर्को वाक्य।'))"

# The real run (needs the cached bge-m3 tokenizer; takes a while) and its exit code:
.venv\Scripts\python.exe -m processing.chunk_run data\processed\moha.gov.np\2026-10-16T131103Z
echo $LASTEXITCODE
```
For moha.gov.np expect 4,187 chunks, p50 of 496 tokens, a max of 741, and exit code `0` even though 20 of its records used the hard window.

## Problems we hit
1. **A silent drift bug in `_hard_windows`.** It cut an over-long run into word windows with `re.findall(r"\S+\s*")`. That pattern never matches *leading* whitespace, so for a piece starting with spaces or a tab, the windows did not re-join to the input. Since `chunk_text` tracks its position by summing lengths, every later slice was misaligned: chunks could cut mid-word and quote text that is not on the page. Review found it; it reproduces with `"   " + "alpha " * 100`. The fix is `r"\s*\S+\s*"` plus an assertion inside `_hard_windows` that the windows re-join. The current corpus never triggered it (all 17 sites round-tripped), but an indented minified line in a re-crawl would. Lesson: when correctness rests on "the pieces re-join to the whole", assert it at the splitter that can break it, because the failure is silent drift, not a crash.
2. **A biased sample.** The planner estimated 3.78 characters per token from 4,000-character prefixes of records over 1,500 characters. That under-weighted digit- and table-dense PDFs. The real figure, 2.91, meant 49,392 chunks instead of about 36,500, and about 11 hours of embedding instead of 8. It is the same mistake [011g](011g-triage-before-ocr.md) records: a sample that is not the population (there, the nine sites that finished first were the nine small ones). Measure the whole corpus when it is cheap.
3. **An alarm that could never be cleared.** Exit 2 first fired on any use of the hard window. That is the designed path, so `moha.gov.np` would have exited 2 on every run forever and people would learn to ignore the signal. Exit 2 now means a real defect only; hard-window use is counts in `index.json`.
4. **Size overrun.** The change came to 887 lines (`chunk.py` 423, `chunk_run.py` 145, `tests/test_chunk.py` 319) against CLAUDE.md's stop-and-report line of about 200. The reviewer judged it mostly inherent: the core splitter, packer and overlap are about 250 lines, and the rest is the index and report the storage decision needs. We chose not to re-split working, tested code and recorded the overrun here instead.

## What's next
**Step 013: embeddings into the database.** Uploading all 49,392 chunks would cost roughly 424 MB in the hosted database (125 MB text + 101 MB vectors + about 12 MB metadata + about 142 MB HNSW index + about 44 MB full-text index), against Supabase's 500 MB cap and our own 400 MB alert, and step 015's planned trigram index would push it over. So 013 must choose what to upload, using the per-site, per-`document_type` and per-language numbers in `index.json`. `document_type` alone cannot carry that choice: it is null on 99.4% of records, because only `nepalpassport.gov.np` has `document_type` patterns in `site_rules.toml`, and titles on the other 16 sites are mostly absent or CMS menu labels.

## Check your understanding
1. What does `overlap_chars` let you prove, and why does a splitter that returns pieces that do not re-join break the guarantee without raising an error?
2. Why is a danda with digits on both sides not treated as a sentence end?
3. Why did exit code 2 stop firing on hard-window use?

<details>
<summary>Answers</summary>

1. Dropping each chunk's overlap and joining the rest reproduces the source exactly, so a quoted chunk is really on the page. `chunk_text` tracks position by summing piece lengths, so a splitter that loses or adds characters shifts every later slice. Nothing crashes; chunks quietly cut mid-word and quote wrong text. That is why `_hard_windows` asserts the re-join.
2. Because here it is also a number separator: `२०८३।०८४` is a fiscal year and `२०८२।१२।०४` a date. Splitting would cut the date in half.
3. The hard window is the designed path for oversized runs, so it fired on every run of some sites and could never be cleared. An alarm that always rings is ignored. Now it is counted in `index.json`, and exit 2 is kept for real defects (a chunk over 1,024 tokens, or a record with no chunk).
</details>
