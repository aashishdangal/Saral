# 015c-1 – A verified alias table and a careful query expander

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

> **Scope, up front: nothing calls `expand_query()` yet.** This step built a verified vocabulary table and an expansion function. It did **not** show that retrieval improves; that is still an open question. Wiring the function into search, judging the new hits and measuring is 015c-2.

## What we did
We added `rag/aliases.toml`, a hand-written table of 21 service concepts and 147 spellings across Devanagari, English and Romanized Nepali, and `rag/aliases.py`, which loads it, checks it hard, and turns one query into up to three variants. The one change to older code is a rename in `rag/normalise.py`: `_is_word_char` became `is_word_char`, because the new code needs the same definition of a "word".

## Why we did it
[015b-3](015b3-measuring-fusion.md) ended by pointing at q08 ("nagarikta pramanpatra kasari banaune"), whose keyword leg is empty. The vector side is fine: `bge-m3` already matches across scripts, and "passport kasari banaune" does reach राहदानी विभाग documents. The keyword side is dead for Romanized Nepali. These counts come from the local database:

- `nagarikta` matches **0** chunks; `नागरिकता` matches **712**.
- `pramanpatra` matches **0**; `प्रमाणपत्र` matches **970**.
- `राहदानी` matches **1,338**.

Note what q08 shows. Term selection works perfectly: it picks `['nagarikta','pramanpatra','kasari','banaune']`. The keyword leg is still empty because **no chunk contains those Latin spellings.** The corpus simply does not hold the string, and no ranking change can find text that is not there. 5 of the 21 smoke questions are Romanized, 6 are English, and CLAUDE.md makes Romanized Nepali a first-class query type, so this gap matters.

Pipeline position: crawl -> process -> embed -> **retrieve (vocabulary built, not yet used)** -> answer -> website.

## New concepts
- **Alias table.** A lookup that says "these different spellings mean the same thing". Example: the concept `passport` lists `राहदानी`, `passport` and `rahadani`.
- **Why not a transliterator.** A transliterator converts Latin letters to Devanagari by rules. Romanized Nepali has no standard spelling (`rahadani`, `rahdani`, `rahadaani` are all things a real person types), and rule-based conversion fails exactly on those messy queries. Existing Python libraries target names and addresses. CLAUDE.md (decision of 2026-10-10) chose a hand-curated table for a few hundred service terms instead.
- **Query variant.** A rewritten copy of the user's query. "nagarikta pramanpatra kasari banaune" becomes "नागरिकता प्रमाणपत्र kasari banaune". The keyword leg can match the variant.
- **Longest-match selection.** If both "labour" and "labour permit" are aliases, the longer phrase wins, so you get one match, not two overlapping ones.
- **Fail-loud validation.** Checking the table when it loads and raising an error on any problem, instead of quietly working around it.
- **Silent rot.** A vocabulary table is the kind of file that decays without noise: a wrong entry crashes nothing, it just never fires.

## How it works
- `rag/aliases.toml`: one `[concepts.<name>]` table per concept with `ne`, `en` and `rn` lists. TOML is read with the standard-library `tomllib`, like `crawler/sites.toml` and `processing/site_rules.toml`, so there is no new dependency. Concepts cover the eval's services (national ID, citizenship, certificate, passport, foreign employment, labour permit, social security, PAN, visa, driving licence, citizen charter, customs, company registration, birth registration) plus seven everyday words (office, fee, documents, application, renewal, registration, online).
- `rag/aliases.py` -> `AliasTable.from_dict()`: validates and builds an index from each spelling (as `extract_terms()` tokens) to its concept.
- `AliasTable._matches()`: lists every alias occurrence, sorts by longest first, and keeps non-overlapping ones.
- `AliasTable.expand()`: normalises the query, splits the **whole** text into word and non-word runs with `is_word_char`, and replaces only matched spans.
- `load_aliases()`, `default_table()` (cached) and `expand_query(query, *, max_variants=3)`: the public entry points.

### Rules baked into `expand_query`
- **The original query is always element 0, byte-identical.** It is the baseline leg. If expansion ever dropped or reordered it, 015c-2's comparison against vector-only's 9/20 would stop being a comparison.
- **Variants keep the whole sentence.** This was a bug caught in review. The first version rebuilt variants from `extract_terms()` output, so q09 came out as a term bag, `राष्ट्रिय परिचयपत्र कार्यालय parchha`, with "ko lagi kun ... jane" gone. That is harmless for the keyword leg (it ORs terms) but wrong for the vector leg, which embeds the variant text as given. **The alias substitution must be the only difference between a query and its variant**, or 015c-2 would measure how `bge-m3` handles term bags instead of whether aliases help. Now the real code gives, for "rastriya parichaypatra ko lagi kun office jane parchha":
  - Devanagari: `राष्ट्रिय परिचयपत्र ko lagi kun कार्यालय jane parchha`
  - English: `national id card ko lagi kun office jane parchha`
- **Already-Devanagari queries yield exactly one element**, so the 9 Devanagari eval questions cannot regress. (Across all 21 smoke questions the 10 `ne` ones get 1 element; the 6 `en` and 5 `rn` ones get 2 or 3.)
- **`max_variants=3` is a cost decision.** Each variant is one more query embedding. On the hosted path that is a separate call to the embedding service, so three variants means three calls and about three times the latency on the leg that is already slowest.
- **No Devanagari-to-English expansion, on purpose.** The corpus does hold English documents, but 015b-3 found English report and consular-handbook chunks to be a large share of the keyword leg's noise. Expanding the questions whose keyword leg already works risks importing that noise. This is recorded as a question for after the corpus cleanup, not built on a guess.
- **One shared definition of a word.** 015a's lesson was one normalisation everywhere. The alias index is built with `extract_terms()` and the query is split with `is_word_char`, the same character rule, which is why it had to be made public.

### The verification rule
**Every Devanagari spelling must occur in the corpus.** All 29 were checked with `SELECT count(*) FROM chunks WHERE text_search_tsv @@ plainto_tsquery('simple', %s)`, and a database-gated test (`test_every_shipped_ne_spelling_occurs_in_the_corpus`, which skips without a database like the DB tests in `tests/test_search.py`) keeps it true. Counts run from `कार्यालय` at **4,268** down to `प्यान` at **21**; `नागरिक बडापत्र` has 23 and `बडापत्र` 49.

It caught two mistakes immediately: `नवीकरन` returned 0 and `ऑनलाइन` returned 0, so the file uses `अनलाइन` (555). Both looked plausible and would have sat in the table doing nothing.

There is an asymmetry to be plain about: `en` and `rn` spellings are what users *type*, so they need no corpus backing, and we cannot verify them the same way. We know the Devanagari side is real; for the other two we only know it is a reasonable guess at user behaviour.

### Fail-loud loading
Loading raises if: a concept lacks a non-empty `ne` or lacks both `en` and `rn`; one spelling maps to two concepts (the error names both); a spelling has a NUL character (008b's rule); a key is unknown; or a spelling is only stop words (it could never match). A non-table concept raises `TypeError`, everything else `ValueError`; the `from_dict` docstring says so, since a caller catching only `ValueError` would otherwise miss one case.

**A silent failure found in review.** The loader used `data.get("concepts", {})`, so a typo'd section such as `[concept.passport]` instead of `[concepts.passport]` loaded as an empty table and raised nothing. The shipped-table test still passed because it only asserted that loading did not raise. Now zero concepts raises, and so does any unexpected top-level key (`unexpected top-level keys in alias file: ['concept']`), verified on files written to trip it. This is 015b-2's lesson again: a check that cannot fail is not a check.

## Documented limitations (each pinned by a test, so none can change silently)
1. **Phrases match adjacent words only.** "labour ko permit" does not match "labour permit". The alias index drops stop words (`extract_terms`) while the query split keeps them. A deliberate trade.
2. **"citizen's charter" can never match.** The apostrophe splits it and the possessive `s` becomes its own token. That spelling was *removed* from `en`, with a comment saying why: a spelling that can never fire is worse than an absent one, because it reads as coverage.
3. **Normalisation happens before splitting** (NFC, ZWNJ/ZWJ stripped, Devanagari digits folded), so unmatched text in a variant carries those changes. Fine: a variant is a search string never shown to a citizen. Splitting raw text would cut Devanagari words at joiners and break matching.
4. **Mixed-script variants occur.** "birth certificate" becomes "birth प्रमाणपत्र", because only `certificate` matches. Harmless for search.

## An open question, flagged not resolved
The reviewer argued for cutting `office` and `online`: `कार्यालय` matches 4,268 chunks (about 12% of the index) and the keyword leg has no IDF (see [015b-3](015b3-measuring-fusion.md)), so a ubiquitous term can swamp a precise one. The planner kept them: q09's whole point is *which office to go to*, the vector leg needs `कार्यालय` to say that, and cutting blind is worse than measuring. 015c-2 will report per-concept firing counts so this is settled on evidence.

## Alternatives we didn't choose
- **A transliterator or translator subsystem:** rejected above; no standard spelling.
- **YAML:** `requirements.txt` does not pin PyYAML; `tomllib` is standard library.
- **Left-to-right matching:** a short alias could steal part of a longer phrase. Global longest-first avoids that.
- **Term-bag variants:** simpler, but wrong for the vector leg (the review bug).

## Try it yourself
The console needs UTF-8 to print Devanagari; without it Windows can crash with a cp1252 encoding error.
```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -m pytest -q tests/test_aliases.py
python -c "from rag.aliases import expand_query; print(expand_query('nagarikta pramanpatra kasari banaune'))"
```
Expected: the tests pass (the DB-gated one skips if no database is reachable), then a list of three strings: the original, `नागरिकता प्रमाणपत्र kasari banaune`, and `citizenship certificate kasari banaune`. Try a Devanagari query such as `राहदानी कसरी बनाउने`: you get a one-element list.

Checks recorded: full suite **1592 passed, 1 skipped** (up from 1565; `tests/test_aliases.py` is 27 of them). `ruff check .` has exactly one finding, the long-standing `BLE001` in `processing/extract_docs_run.py`, untouched here. `expand_query` is deterministic on all 21 smoke questions and element 0 is byte-identical in every case. The mechanical proof the table works: `keyword_search` on q08's original query returns **0** hits, and on its Devanagari variant **30**, the k=30 cap. That shows the keyword leg can now find something, not that the hits are good.

## Problems we hit
- The term-bag variant bug (q09), above.
- The empty-table-on-typo bug, above.
- Two Devanagari spellings (`नवीकरन`, `ऑनलाइन`) that matched nothing.
- A cp1252 crash when the tester printed Devanagari to the console.

## What's next
**015c-2**: feed the variants through 015b-2's `fuse()` as extra legs and measure against vector-only's **9/20** hit@5. Results will be reported for variant-vector fusion *separately* from the keyword-inclusive version, because 015b-3 showed the keyword leg can poison a fused list; separating them is the only way to see which half did what. The planner judges the newly surfaced hits in between, as in 015b-3. After that, the corpus cleanup.

## Check your understanding
1. q08 picks four good terms yet its keyword leg is empty. Why can no ranking change fix that?
2. Why must the Devanagari variant keep words like "ko lagi kun" instead of only the key terms?
3. Why do `en`/`rn` spellings need no corpus check, and what does that mean for how much we know about them?

<details>
<summary>Answers</summary>

1. The leg returns only chunks containing the query's strings, and no chunk contains `nagarikta` or `pramanpatra`. Ranking reorders matches; with zero matches there is nothing to reorder.
2. The vector leg embeds the variant text as given. A term bag changes the question's meaning, so 015c-2 would measure how `bge-m3` handles term bags instead of whether aliases help. The alias must be the only difference.
3. They are what users type, not what the corpus contains, so the corpus cannot confirm them. We only know the Devanagari side is real; the rest is a reasonable guess at user behaviour.
</details>
