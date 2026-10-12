# 010a – Dedup: one copy of each text, and a human for the rest

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We added `processing/dedup.py`, which holds pure functions that *decide*, and `processing/dedup_run.py`, the CLI that reads one crawl run and writes one file: `data/processed/nepalpassport.gov.np/2026-10-12T032237Z/dedup/plan.json`. For each of the 119 records (102 HTML pages and 17 documents), the plan says whether step 012 may chunk it, which text to chunk, which shared lines to strip, and which other URLs point at the same content. **No text is rewritten.** The tests are in `tests/test_dedup.py`. The full suite is 709 passed, 1 skipped.

## Why we did it
[007a](007a-html-extraction.md) found that the passport site is a Next.js app, and that about 79 `/process/` pages each embed the **entire site FAQ** in their page data. A typical page is about 70,000 characters, and only about 658 of them are its own. If we chunked as-is, the same FAQ would be embedded 79 times. Retrieval would return the same answer from 79 different URLs, and step 016 would cite an arbitrary one. So dedup is a prerequisite for chunking, not an optimisation.

The measured results:
- Exact duplicates by whole-body hash: **0**. The duplication is at *block* level. Each page's 658 unique characters make its whole body unique.
- **549 shared blocks / 69,999 characters**, kept once on `https://nepalpassport.gov.np/process/-12`. The other **78** carriers strip all of them.
- Characters: **5,878,631 before, 371,312 after**. 5,502,741 were stripped as shared body, and 4,578 belong to the one excluded record.
- Authoritative text: 106 text layer, 12 OCR, 1 Preeti (excluded).

## New concepts

- **Exact vs near duplicates, and why they are treated differently.** This is the spine of the step. A sha256 match is *proof*: two texts with the same hash are byte-identical, so collapsing them automatically is safe. A similarity score is only *evidence*: it says two texts look alike, and it can mislead in either direction. So exact matches may be collapsed by code, while similar pairs are listed for a person. A hash can decide; a score can only prompt a look.

- **Word shingles and Jaccard similarity.** A *shingle* is an overlapping window of words. With three-word shingles, `a b c d` gives `(a b c)` and `(b c d)`. **Jaccard similarity** compares two sets of shingles: the size of their intersection divided by the size of their union, so it is the share they have in common. Example: `a b c d` gives {abc, bcd} and `a b c e` gives {abc, bce}. They share one shingle out of three distinct ones, so the score is 1/3 = 0.33. Identical texts score 1.0, and texts with nothing in common score 0.0.

- **Why we split on whitespace, not `\w`.** Python's regex `\w` means "letter or digit", and Devanagari vowel signs are not letters to it. Checked on this machine: `re.findall(r'\w+', 'राहदानी')` returns `['र', 'हद', 'न']`, while `'राहदानी'.split()` keeps the word whole. So `shingles()` splits on whitespace and trims punctuation from each end, including the danda `।` (the Devanagari full stop). Without that trim, `सेवा` and `सेवा।` would count as two different words.

- **A similarity score needs enough text to mean something.** On the first real run, 77 of the 119 records had fewer than 20 shingles. They were a title, "No contents found.", or an "अद्यावधि गरिएको: <date>" line. Without a floor, **39 pairs scored a perfect 1.00**. A Jaccard of 1.0 between two three-word stubs is the identity of a stub, not duplication of content. So `min_shingles = 20` keeps such records out of the comparison. The value is chosen; any value from 20 to 50 gives the same four pairs.

- **All-pairs vs MinHash / SimHash.** Comparing every pair is quadratic: n records give n(n−1)/2 pairs. With 119 records that is 7,021 pairs, which takes no noticeable time. MinHash and SimHash are *approximate* methods that find similar items without comparing every pair. They pay off at millions of documents. They trade exactness for speed, and an approximation could hide the one pair we need to see. We do not need them yet. The point to revisit is the scale-up to Phase 3's 753 local levels.

- **Canonical copy and alias URLs.** A citation must point to one URL, so each piece of shared text gets one *canonical* record. Every other URL that carries the same content is recorded as an *alias*, so that no URL is lost. The plan keeps two alias fields, and they mean different things:
  - `duplicate_urls`: byte-identical copies. These really are the same page. It is currently empty, because 007a refuses to save such pages.
  - `shared_body_carrier_urls`: different pages that *embed* the same shared body. Each has its own text, and its FAQ copy has been stripped. They are not interchangeable with the owner. This field is filled only on the owner, and it lists 78 URLs.

  Why the aliases are mandatory, not nice to have: 012 will chunk the FAQ once, on `/process/-12`. If 012 does not copy `shared_body_carrier_urls` into that chunk's metadata, a user who gets a FAQ answer sees one citation, and 78 pages vanish from the citations.

- **Superseding text layers.** One document can have up to three texts: the text layer from the PDF, the OCR from [009](009-ocr.md), and a Preeti conversion from [008d](008d-preeti-applied.md). The sidecar records and 008c's route decide which one counts. A complete OCR record supersedes a damaged text layer. A Preeti conversion is used only if it is marked `safe_to_chunk`. Otherwise the record is excluded.

- **"Decide, don't rewrite."** The plan records *what* to do (strip these lines, chunk this text, skip that record) instead of producing clean text. Two consequences. Reprocessing is cheap, because the plan is a small file and the raw and processed texts are untouched. And a person can audit each decision by reading `plan.json`. This is the same contract as [008c](008c-document-routing.md)'s router, and it is why the output is called a plan.

- **Fail closed.** A record is chunked only if it has *positive evidence* that its text is usable: an explicit `usable` route from 008c, or a verified repair. The absence of a problem flag is not evidence. If 008c says a document needs OCR and the OCR record is missing, the document is excluded. It is not allowed to fall through to its damaged text layer. The review found two places where the code did exactly that, described below.

## How it works
- `processing/dedup.py` → `choose_authoritative()`: returns which text to use for one record, with `include_in_chunking` and a `reason`. Every failure path returns `include_in_chunking: false`.
- `processing/dedup.py` → `check_blocks()`: every shared block's sha256 must match its text, and no block may contain a newline. Only then is "identical" a proof.
- `processing/dedup.py` → `plan_shared_collapse()`: picks the canonical carrier (the page with the most unique text, ties broken by lowest sha256, so the result is deterministic). It lists which blocks each other carrier strips. A block is stripped only if the canonical record also carries it, so a changed site cannot delete the only copy.
- `processing/dedup.py` → `shingles()`, `jaccard()`, `near_duplicate_pairs()`: the near-duplicate report. Records below `min_shingles` are not compared, and no pair is ever merged.
- `processing/dedup.py` → `build_plan()`: combines the four decisions into one plan keyed by `body_sha256`. Excluded records are left out of the near-duplicate comparison, so damaged text cannot appear in a reported pair.
- `processing/dedup_run.py` → `load_routes()`: reads 008c's `quality/routes.json`. An HTML page with an explicit non-`usable` route stops the run. A document with no route entry is passed on, and `build_plan()` excludes it as `route_unknown`.
- `processing/dedup_run.py` → `load_shared_blocks()`: refuses to run unless `shared_blocks.json` has exactly 549 blocks and 69,999 characters, the set the `[sites."nepalpassport.gov.np".dedup]` table in `processing/site_rules.toml` was measured on.
- `processing/dedup_run.py` → `run()`: loads everything, builds the plan, checks that every input URL survives as an entry URL or an alias, and writes `dedup/plan.json` with sorted keys and no timestamps. A second run is byte-identical.
- `processing/dedup_run.py` → `main()`: the exit codes are a contract. **0** = clean. **1** = could not run (a missing input or failed guard; no plan written). **2** = plan written, but some document is excluded because an upstream step did not finish (`ocr_missing`, `preeti_missing`, `route_unknown`). A missing run-wide input stops the run. A gap for one document excludes that document loudly and still writes the plan, so a person can see what was dropped.

## Alternatives we didn't choose
- **Collapse near-duplicates automatically.** Rejected. Several citizen charters look like differently dated versions of one document. Merging them would keep one fee and silently discard the other, and a wrong fee costs a citizen a trip.
- **Attribute each FAQ answer to its own `/process/` page.** Tried. Matching answers to page titles got 12 of 20 right, so it would send users to the wrong page. The reason is recorded in the docstring of `plan_shared_collapse()`.
- **MinHash / SimHash now.** Deferred, for the reason above.
- **Strip the FAQ out of the text itself.** Rejected by "decide, don't rewrite": it would make reprocessing expensive and hide the decision from a reader.

## Try it yourself
`PYTHONUTF8` makes Python print Nepali correctly in PowerShell (see [008a](008a-preeti-conversion.md)). The CLI also accepts the raw run folder, and it uses only the last two path parts.

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m pytest tests/test_dedup.py -q

$env:PYTHONUTF8 = "1"
.venv\Scripts\python.exe -m processing.dedup_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z
echo $LASTEXITCODE

# Read the plan: the reason counts, and the canonical URL that keeps the shared FAQ.
.venv\Scripts\python.exe -c "import json; p = json.load(open(r'data\processed\nepalpassport.gov.np\2026-10-12T032237Z\dedup\plan.json', encoding='utf-8')); print(p['counts']['reasons']); print(p['shared_body']['canonical_url'])"
```

Expect the CLI to print `119 records planned (118 to chunk, 1 excluded)` and `exact-duplicate groups: 0`. Then the shared body line `shared body: 549 blocks / 69999 chars kept once on`, followed by `https://nepalpassport.gov.np/process/-12` and `78 other carriers strip it`. Next come `authoritative OCR: 12, Preeti: 1` and one `EXCLUDED (quarantined)` line. Then the character lines (5,878,631 before, 371,312 after) and four near-duplicate lines starting `0.63`, `0.62`, `0.57` and `0.55`. `$LASTEXITCODE` prints `0`, because no document is a pipeline gap. The one-liner prints `{'canonical_shared_body': 1, 'ocr_supersedes_text_layer': 12, 'quarantined': 1, 'shared_body_stripped': 78, 'unique_text': 27}`, then `https://nepalpassport.gov.np/process/-12`. The plan is deterministic, so running the CLI again rewrites the same bytes.

## Problems we hit
The step passed its tests and lint. Then the review found a **fail-open** path, and then a second one of the same shape.

1. **The first gap.** `choose_authoritative()` checked only whether an OCR or Preeti sidecar record *existed*. It never read 008c's route. So a document that 008c had declared damaged, whose repair record was missing (009 skipped it, failed on it, or the record was lost), fell straight through to `include_in_chunking: true` on its damaged text layer. Silently. The fix passes 008c's route in, and excludes with the new reasons `ocr_missing`, `preeti_missing` and `route_unknown`. The rule became: *008c said this needs repair, and the repair is not proven good, so it is not chunked.*
2. **The second gap, after that fix.** `build_plan()` still hard-coded `ROUTE_USABLE` for every HTML record, and `load_routes()` filtered HTML hashes out before `build_plan()` could see them. The premise "008c routes only PDFs" was true, but nothing enforced it. The fix checks at the lookup: one routing path for every record, and an HTML page with a non-`usable` route stops the run. Put the check where the value is read, rather than exempting a whole class of records in code.
3. **A field named after a hope.** The field was first called `canonical`. It actually meant "does not strip a shared body", which was true for every PDF and even for the excluded document. It was renamed `holds_shared_body`, which is true for exactly one record. Name a field after what it proves.
4. **Tests that could not fail.** Each guard was broken on purpose, to check that its test turned red. This caught three tests that could not fail. One passed because a PDF became canonical by accident. One used texts too small to cross the 20-shingle floor. One used only two URLs, so an unsorted set could pass by chance. This is the same lesson as [008e](008e-transposed-glyphs.md): a test is only evidence once you have seen it fail.

## Honest limits
- **Only 41 of 119 records are comparable** for near-duplicates. "No near-duplicate pairs" does **not** mean "no near-duplicates". A short duplicate, such as a one-page fee notice, is never reported.
- **The case that motivated "report, never collapse" is invisible to the report.** The two `नागरिक बडापत्र` (citizen charter) PDFs, `_2b55d5bdcb.pdf` and `2083_5_17_1f414175c3.pdf`, score Jaccard **0.278** on their OCR text. That is far below the 0.5 threshold, and each has more than 1,000 shingles, so the 20-shingle floor is not the cause. Two OCR renderings of similar documents really do diverge, so Jaccard on OCR text is a weak detector for exactly the case we care about. **A human must open both PDFs** and decide whether they are two charters or one charter whose OCR diverged. No automated step here can settle it.
- The pair the plan does report at 0.5548 is the two Passport Regulations documents (`राहदानी नियमावली, २०७७-१` and `राहदानी नियमावली, २०७७`), not the charters.
- **Dedup cannot detect a changed fee** inside two otherwise similar documents. That stays a human check; [009b](009b-fee-tables.md) is where it happens.
- The canonical pick (most unique text, ties by lowest sha) is **chosen, not measured**. So are `min_shingles = 20`, `shingle_words = 3` and the 0.5 threshold. The comments in `site_rules.toml` record what was measured around them.

## What's next
**010b: metadata tagging.** Fill `office_name`, `government_level`, `province`, `document_type` and `language` for the step 004 schema. After that come **011** (the remaining federal spiders) and **012** (chunking), which is the first consumer of `plan.json`. 012 must follow the rules in `processing/README.md`: skip `include_in_chunking: false`, take the text from `authoritative_text`, drop `strip_block_shas`, and copy the alias URLs into the metadata.

## Check your understanding
1. Two records have Jaccard 0.62, and two other records have identical sha256 hashes. Why does the code collapse the second pair automatically but only list the first for a human?
2. A FAQ chunk is cited with only `https://nepalpassport.gov.np/process/-12`. Which field did 012 fail to copy, and how many URLs disappear from the citations?
3. 008c routes a document to `ocr`, but no OCR record exists for it. What does the plan do with it, why does it not fall back to the damaged text layer, and what exit code does the run give?

<details>
<summary>Answers</summary>

1. A matching sha256 is proof that two texts are byte-identical, so collapsing them is safe. A Jaccard score of 0.62 is evidence that two texts look alike. Two similar charters can differ in a fee, so a person must decide. The hash decides; the score only prompts a look.
2. `shared_body_carrier_urls` on the owner record. Without it, 78 URLs that carry the FAQ disappear from the citations, and only `/process/-12` is cited.
3. The document is excluded with the reason `ocr_missing`, so step 012 never chunks it. It does not fall back to the text layer, because 008c said that layer needs repair, and nothing proves the repair is good. The plan is still written, and the run exits with code `2`: the plan is complete except for the gap.
</details>
