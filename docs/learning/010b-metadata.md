# 010b – Metadata tagging: measure the language, don't copy the label

**Phase:** 1 · **Date:** 2026-10-13 · Committed straight to `main` (no issue, no PR)

## What we did
We added `processing/metadata.py`, which holds pure functions that *decide* each record's metadata, and `processing/metadata_run.py`, the CLI that reads one crawl run and writes one file: `data/processed/nepalpassport.gov.np/2026-10-12T032237Z/metadata/tags.json`. It tags the 118 records that 010a's plan allows into chunking. The one quarantined Preeti PDF is excluded, so it gets no tags. No text is rewritten and the database is not touched. The tests are in `tests/test_metadata.py`.

## Why we did it
The `documents` and `chunks` tables from [004](004-db-schema.md) have columns that every row must fill: `language`, `document_type`, `office_name`, `crawl_date`, and the location fields. Step 012 copies these tags onto every chunk, and step 013 uploads them. A wrong tag here makes every chunk and citation built from it wrong too. This is the last point where a bad label can be stopped before it reaches a user.

## New concepts
- **The declared-language trap.** This is the spine of the step. The crawler's manifest has a `language` field, and it reads `ne` for **150 of 151 records**. That field is the language the *site declares*, not a reading of the text. English PDFs are marked `ne`. The manifest also has `discovered_language` (108 ne, 41 en), which is only the menu path a URL was found through. Using either would mislabel the English documents and every mixed one. Retrieval filters on this column, so a wrong label means a Nepali reader gets an English page, or the reverse. A field that already exists is not the same as a field that is true. So the step *measures* the language from the text, and a comment in `processing/metadata.py` says not to simplify this back to a lookup.

- **Script share as a language signal.** The share is Devanagari characters divided by (Devanagari + ASCII letters). Example: `Passport सेवा` has 8 Latin letters and 4 Devanagari characters, so the share is 4/12 = 0.33, which is `mixed`. Two choices matter. Digits and punctuation are not counted on the Latin side, because `2025` or `(` say nothing about the language. The Devanagari block includes vowel signs (ा, े), digits and the danda (।), because they are Nepali-script evidence too. Both cut-offs are inclusive, and a body with fewer than 50 letters is "too short to judge". The cut-offs are chosen, not measured. The TOML records what was measured around them.

- **A fallback chain that records which link fired.** The rule is body, then title, then the site default. Each record stores `language_source`: `"body"`, `"title"` or `"site_default"`. The column is `NOT NULL CHECK (language IN ('ne','en','mixed'))` with no `unknown` value, on purpose. So *something* must be written, and the honest move is to record *how* it was chosen, so a guess cannot pass as a measurement. On this run, 92 records were measured on the body, 26 on the title, and **0 reached the site default**. The CLI exits **2** if any did.

- **Nullable `document_type` as a review queue.** Step 004's schema says NULL means "not yet classified". So `नियोगमा सम्पर्क` (embassy contact details) stays NULL instead of being guessed into `other`. The rules are regex patterns in `processing/site_rules.toml`, and the first match wins. A new site needs no code change. Order is load-bearing: title rules come before path rules, and `fees` comes before the `service_page` rules, or the payment page would be filed as a service.

- **Two office names, and a deferred choice.** `office_name` is a single `NOT NULL` column, but the site is bilingual. So 010b carries `office_name_ne` and `office_name_en`, and step 013 decides which one fills the column (developer decision, 2026-10-13). Both strings were checked against the crawled text: `राहदानी विभाग` appears in 94 of 132 records and `Department of Passports` in 6. Note the near-miss: `परराष्ट्र मन्त्रालय` (Ministry of Foreign Affairs) appears in 13 records, but that is the *parent* ministry, so it is not used.

- **Fail loudly instead of inventing a date.** `crawl_date` is shown in every citation. A record with no manifest row, or with a `fetched_at` that is empty, not ISO 8601, or has no timezone, stops the run. The step never substitutes a date.

- **Compare timestamps as datetimes, not strings.** String order is only right while every row has the same offset and format. For example, `2026-10-12T03:22:37+05:45` and `2026-10-12T09:00:00Z` describe the same instant in different offsets, and they do not sort correctly as text. The code parses both before comparing, then keeps the original string, so the value copied into the database is unchanged.

## How it works
- `processing/metadata_run.py` → `run()`: refuses a run directory that is not the processed folder it would work on. Then it loads the plan, the manifest's dates and the authoritative texts. It builds the tags, and only then creates `metadata/`, so a failed run leaves no half-written folder.
- `processing/metadata_run.py` → `authoritative_texts()`: takes each included record's text and removes the shared FAQ lines that the plan strips from it, using `remove_lines()` from `processing/dedup.py`. Language is measured on *this* text, the text 012 will chunk, so the labels match what gets indexed.
- `processing/metadata_run.py` → `load_fetched_at()`: maps (hash, URL) to `fetched_at`. If the same pair appears twice, it keeps the latest fetch (see Problems).
- `processing/metadata.py` → `decide_language()`: the body → title → site default chain. `devanagari_share()` and `count_scripts()` do the measuring.
- `processing/metadata.py` → `match_document_type()`: walks the `document_types` rules in order and returns the first match, or None.
- `processing/metadata.py` → `check_plan()`: refuses a plan with `ocr_missing`, `preeti_missing` or `route_unknown`, because tagging records whose repair never arrived would be wrong.
- `processing/metadata.py` → `build_tags()`: builds the record for each included hash. Excluded records are listed with their reason, but get no tags.
- `processing/site_rules.toml` → `[sites."nepalpassport.gov.np".metadata]`: the office names, the cut-offs, the 50-letter floor and the `document_types` rules, each commented as measured or chosen.

## Alternatives we didn't choose
- **Trust the manifest's `language`.** Rejected. It is the declared language, and it is wrong for the English documents (see above).
- **A language-identification library** such as `langdetect`. Not tried. A script count needs no dependency, and a person can check any number by hand. It may be worth comparing later.
- **An `unknown` language value.** Rejected, because the column is `NOT NULL` with only the three values above. A recorded `site_default` is honest in a way a silent default is not.
- **Pick one office name now.** Deferred to step 013, which knows what the UI shows.
- **A `contact` document type** for `नियोगमा सम्पर्क`. Considered and deliberately not added (developer decision, 2026-10-13). A new category for one page is not worth it.
- **Guess the type into `other`.** Rejected, because `other` would hide the review queue.

## Try it yourself
`PYTHONUTF8` makes Python print Nepali correctly in PowerShell (see [008a](008a-preeti-conversion.md)).

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m pytest tests/test_metadata.py -q

$env:PYTHONUTF8 = "1"
.venv\Scripts\python.exe -m processing.metadata_run data\processed\nepalpassport.gov.np\2026-10-12T032237Z
echo $LASTEXITCODE

# The counts that matter, read from tags.json (no re-measuring).
.venv\Scripts\python.exe -c "import json; c = json.load(open(r'data\processed\nepalpassport.gov.np\2026-10-12T032237Z\metadata\tags.json', encoding='utf-8'))['counts']; print(c['language']['ne'], c['language']['en'], c['language']['mixed']); print(c['language_source']['body'], c['language_source']['title'], c['language_source']['site_default']); print(c['document_type_null'])"

# The guard: pass a RAW run folder. It must be refused, naming both paths.
.venv\Scripts\python.exe -m processing.metadata_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z
echo $LASTEXITCODE
```

Expect pytest to report no failures. Then the CLI prints `118 records tagged, 1 excluded (not chunked, so not tagged)`, then `language: 106 ne, 11 en, 1 mixed`, then `decided by: 92 body, 26 title, 0 site_default`. Next is `0 records within 0.02 of a cut-off`, then the document types, sorted by name: `2 act, 2 brochure, 4 citizen_charter, 5 department_background, 1 directive, 1 disclosure, 1 fees, 3 form, 2 org_chart, 2 procedure, 2 reference, 1 requirements, 5 rules, 86 service_page, 1 null (not yet classified)`. The line `NULL type: नियोगमा सम्पर्क` follows. `$LASTEXITCODE` is `0`.

The one-liner prints three lines: `106 11 1`, then `92 26 0`, then `1`.

The raw-folder run prints `ERROR: the run directory you gave is ...\data\raw\nepalpassport.gov.np\2026-10-12T032237Z, but this step works on ...\data\processed\nepalpassport.gov.np\2026-10-12T032237Z`, followed by the reason. `$LASTEXITCODE` is `1`, and nothing is written.

The step recorded SHA-256 `6b6d7007f88a3af5ad8c0cdabefb95a9953ebf576d3b620120278907617ccfad` for `tags.json`. Running the CLI again should give the same bytes, since there are no timestamps and the keys are sorted. Check with `Get-FileHash data\processed\nepalpassport.gov.np\2026-10-12T032237Z\metadata\tags.json -Algorithm SHA256`.

## Problems we hit
The step passed its tests and all 17 independent checks. Review still found real problems. Two of them were false statements in the documentation, and that is the lesson worth keeping.

1. **Language was measured on the wrong text.** The first version measured the *unstripped* text. But 010a removes the shared FAQ from 78 `/process/` pages before chunking. Those pages were being labelled from a FAQ they no longer hold, while `language_source: "body"` claimed the evidence was their own body. The README said the labels were the same either way. **That was false.** Re-measuring on the stripped text changes 18 of the 78: 6 flip `ne` to `mixed`, and 12 drop under the 50-letter floor and fall through to their title. The fix measures the stripped text, and imports `remove_lines` from `dedup.py` instead of copying it, because a copy could drift silently.
2. **The threshold sat on top of the data, and the config said it sat in a gap.** The `ne` cut-off was 0.9. That is 0.002 from the highest `mixed` record (0.898) and 0.008 from the lowest `ne` (0.906), so trivial edits flipped labels. The TOML claimed these were "real gaps". Developer decision (2026-10-13): move it to **0.6**. The 7 records between 0.863 and 0.898 are Nepali pages with English terms ("ePassport", "NIN", "Submit"), and `ne` is the more useful label for them. Be honest: **0.6 is not mid-gap either.** The widest real gap is 0.297 to 0.629, so 0.6 is 0.029 from the nearest value. That is better than 0.002, but not comfortable. 0.5 would sit well inside the gap (its midpoint is about 0.463) and give identical labels today. It was not chosen. The `en` cut-off of 0.1 is 0.049 from the nearest value (0.051).
3. **`crawl_date` took the earliest fetch, but the schema says the latest.** The comment on `crawl_date` in `db/migrations/001_initial_schema.sql` says "when we last fetched it", and citations say "last crawled". If two fetches of one body share a hash, the content was identical both times, so the **later** fetch is the confirmation that the page was live. "First seen" and "last confirmed" are different facts, and the schema decides which one the column holds.
4. **A foot-gun found by testing.** The CLI ignored the path it was given and always used `processed_root()/<domain>/<run>`. So a test run silently read and rewrote the real data. It now refuses, and names both paths. Refusing beats honouring the path here, because the raw manifest location is also derived from domain and run. Honouring one path would read text from one place and dates from another. The same pattern exists in nine other CLIs. That is a recorded follow-up for one shared helper, not nine piecemeal edits.
5. **Two claims in the planning notes were wrong, and the coder did not tune the code to match them.** The planner's language split (94/5/4/15) came from a throwaway script that read only `segments` and `pages`, so it silently read empty text for the one record stored flat (the `.docx`). The correct split is 94/6/4/14. The planner also wrote "6 records between 0.863 and 0.898"; there are 7.
6. **Tests that could not fail.** Each guard was broken on purpose to see its test turn red. Two tests stayed green when they should not have: the null-date skip, and the wording of one error message. Both were strengthened. This is the same lesson as [010a](010a-dedup.md) and [008e](008e-transposed-glyphs.md): a test is only evidence once you have seen it fail.

## Honest limits
- **26 records are labelled from their title**, not their body. They have **no `language_share`**, so the "within 0.02 of a cut-off" count cannot see them. A mixed title such as "ePassport सम्बन्धी" could sit near a cut-off with no warning.
- **`language_share` is stored to 3 decimal places, but the label is decided on the unrounded value.** A share of 0.5996 would be stored as `0.600` next to a `mixed` label. No record is within 0.02 of a cut-off today, so this does not happen yet.
- **`fees` is not a fee source.** `अनलाइन भुक्तानी` is the online-payment terms and conditions, not a fee schedule. Step 016 must not quote an amount from a `fees` chunk. No fee is publishable without the human check in [009b](009b-fee-tables.md).
- **`नियोगमा सम्पर्क` stays NULL.** It is still chunked and retrievable, but it is not classified.
- **`document_type` depends on the title.** A record with a missing or noisy title gets a different type. Testing confirmed that blanking one title moved a record from `reference` to `service_page`.
- **The cut-offs, the 50-letter floor, `language_title_min_letters = 5` and the site default are chosen**, not measured. The TOML records what was measured around each.

## What's next
**011 (spiders for the remaining federal sites)**, then **012 (chunking)**, the first consumer of both `dedup/plan.json` and `metadata/tags.json`. 012 must:
- call the same `remove_lines()` rather than writing its own line filter;
- skip `include_in_chunking: false`;
- refuse to run if the plan reports a gap reason;
- copy the owner's URL, plus `duplicate_urls` and `shared_body_carrier_urls`, into each chunk's metadata.

## Check your understanding
1. The manifest says `language: ne` for an English PDF. Why is that field not used, and what does the step do instead?
2. A record's body has only 12 letters, and its title is `नागरिक बडापत्र`. Which `language_source` does it get, and why does the CLI exit 0 rather than 2?
3. Two fetches of the same page have the same hash, on 2026-10-01 and 2026-10-12. Which `crawl_date` is stored, and why?

<details>
<summary>Answers</summary>

1. The manifest's `language` is the language the site *declares*. It reads `ne` for 150 of 151 records, including English PDFs. Using it would mislabel the English and mixed documents, and retrieval filters on this column. The step measures the Devanagari share of the text that 012 will chunk, after the shared FAQ is stripped.
2. `language_source` is `"title"`. The body is below the 50-letter floor, so it cannot be judged. The title has 13 letters, which clears the title floor of 5, and its share is measured as `ne`. The CLI exits 0 because only `site_default`, a pure guess, makes it exit 2. A title-based label is a measurement, and it is recorded as one.
3. `2026-10-12`. Both fetches had the same content, and the later one is the most recent confirmation that the page was live. The schema comment says `crawl_date` means "when we last fetched it", and citations show "last crawled".
</details>
