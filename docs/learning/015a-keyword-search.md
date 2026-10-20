# 015a – Keyword search: find the exact words, with one shared normalisation

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
We added the keyword half of the planned hybrid search. There are three pieces. `rag/normalise.py` is one shared text clean-up (`normalise_for_search`) plus a term picker (`extract_terms`). Migration `db/migrations/003_text_search_column.sql` adds a `text_search` column holding the normalised copy of every chunk, with a GIN index on it. `rag/search.py` gets `keyword_search()`, and `eval/run_retrieval.py` gets `--mode keyword`. Fusing the vector and keyword lists (RRF) is 015b. The trilingual alias table is 015c. Neither is here. 30 new tests; the full suite is 1,531 passed, 1 skipped. The local reload took about 37 s.

## Why we did it
Pipeline position: crawl, process, chunk, embed and load, search ([014a](014a-vector-search.md)), measure ([014b](014b-retrieval-baseline.md)), **keyword search (015a)**, fusion, LLM, website. 014b measured what vector search misses: exact terms. q20 asked for an office's phone number and vector search returned application-form field labels. q12 asked in English for passport documents and missed a document list we hold. Embeddings capture meaning but blur exact strings; keyword search is the opposite. CLAUDE.md already decided on hybrid, so this step builds the second half.

Normalisation had to come first, because exact matching is brittle in ways vector search is not:
- 15,958 chunks (43.5%) contain both Devanagari and ASCII digits, so a query typed `2081` cannot match `२०८१`.
- 297 chunks carry ZWNJ and 1,148 carry ZWJ (invisible joiner characters), and **all of them are `is_ocr=False`**. Step 009 strips those joiners in the OCR path while the HTML path keeps them, so the two halves of the corpus disagreed on a character you cannot see.

## New concepts
- **Full-text search (FTS).** Postgres can index *words* instead of scanning strings. `to_tsvector('simple', 'Passport fee 500')` turns text into a sorted list of tokens (`'500' 'fee' 'passport'`). A `tsquery` is the question side (`passport & fee`). `tsvector @@ tsquery` asks "does it match?". `plainto_tsquery` builds a tsquery from plain words and never interprets operators in user input.
- **GIN index.** An *inverted index*: for each token it stores the list of rows containing it, like the index at the back of a book. Finding rows with `passport` is a lookup, not a scan. Ours is `idx_chunks_text_search_fts` (37.6 MB, replacing an old 40 MB one on raw `text` that nothing queried).
- **The `simple` config.** A text search config decides how to split and reduce words. English configs stem (`running` becomes `run`). Postgres has no Nepali stemmer, and pretending otherwise would corrupt words. `simple` only lowercases and splits. Consequence: no stemming, so `परिचयपत्र` and `परिचयपत्रको` (with the possessive ending) are different tokens and do not match each other.
- **Normalisation symmetry.** The same `normalise_for_search` runs on documents at load *and* on queries at search. If the two sides differ, nothing errors; results are just quietly wrong. This is the same "fail silently" shape as 014a's mismatched embedding model.
- **Why the order matters.** The function strips ZWNJ/ZWJ and folds Devanagari digits first, then applies NFC (the standard way of composing characters). NFC can neither create a joiner nor a Devanagari digit, so a second pass changes nothing: the function is *idempotent* (`f(f(x)) == f(x)`).
- **Why `\w` fails on Devanagari.** Python's `\w` splits at vowel signs (matras), which are Unicode category M (marks), not letters. `नागरिकताको` would shatter into fragments. `_is_word_char` classifies by category instead: letters, marks and numbers (L, M, N) are word characters. A test pins `नागरिकताको` staying whole.
- **Term selection and stop words.** A whole question as a query is useless. AND-matching returned 0 chunks for q01, q07, q09 and q21, 1 for q12, 3 for q06. OR-matching returned 8,650 to 13,884 chunks. `extract_terms` drops function words (`के`, `कसरी`, `how`, `the`, `kun`...) first. The `STOP_WORDS` list is **tuned by measurement, not linguistics**: a word went in only after a smoke question showed it dragging in unrelated chunks. `s` is in the list on purpose: Postgres genuinely emits `s` as a token from possessives like `department's`, so dropping it is correct, not a bug.
- **`ts_rank`.** Scores a matching chunk by how many query terms it has and how often. It is not a probability and not a cosine similarity (see Known gaps and 015b).

## How it works
- `rag/normalise.py` -> `normalise_for_search()`: `text.translate(_TABLE)` (joiners deleted, digits folded), then `unicodedata.normalize("NFC", ...)`. A NUL is deliberately left alone: 008b's rule is that a NUL proves a character was lost upstream, so the loader must keep failing loudly on one.
- `extract_terms()`: normalise, casefold, split on non-word characters, drop stop words and duplicates. An empty list means "no search", never "match everything".
- `db/migrations/003_text_search_column.sql`: adds nullable `text_search`, creates the GIN index on `to_tsvector('simple', text_search)`, drops the old index. Queries must use that exact expression or the planner ignores the index.
- `db/load_chunks.py`: fills `text_search` at load.
- `rag/search.py` -> `build_keyword_query()`: returns the SQL and its parameters *together* so they cannot drift apart. The tsquery appears twice (in `WHERE` and in `ts_rank`), so every term needs two placeholders. Each term is a bound parameter, never SQL text. `combine` is `or` (default, `||`) or `and` (`&&`).
- `keyword_search()`: extract terms, run the query, return `Hit` objects. `Hit.similarity` carries the `ts_rank` score on this path.
- `explain_keyword()`: builds its `EXPLAIN` from the same SQL the search uses. `tests/test_search.py` asserts the GIN index appears, and `eval/run_retrieval.py` -> `check_keyword_plan()` does the same on the first question that has terms. Guard the plan, not the flag (014a's lesson again): a keyword query that silently sequential-scans 36,644 rows is this step's quiet failure mode. The plan we saw: `Bitmap Index Scan on idx_chunks_text_search_fts`.
- `eval/run_retrieval.py --mode keyword`: keyword-only retrieval, no embedding model and no exact scan, writing a worksheet like 014b's.

## Why `chunks.text` stays untouched
Every answer cites its source, so a citizen must see the government's bytes, not ours. Display and citation use `text`; only matching uses `text_search`. The cost is about 39 MB (the `text` column is 39 MB; the new column is about the same). Database size went 308.6 MB to **341.1 MB**, against `db.check_db`'s 800 MB warning level. Verified: 25,571 rows still hold Devanagari digits and 1,148 still hold ZWJ in `text`, with 0 of each in `text_search`, and no NULLs.

## THE KEY LESSON: a cost that looks like the search is often the ranking
Over the 21 smoke questions:

| Mode | Questions with a hit | With five hits | Mean time |
|---|---|---|---|
| AND | 9 of 21 | 4 | 2 ms |
| OR + `ts_rank` | 20 of 21 | 20 | **0.24 s** |

It is tempting to conclude "AND is 120x cheaper". It is not. The GIN index finds matches in milliseconds either way. But `ts_rank` then recomputes `to_tsvector` over the full text of **every matching row** before sorting. Measured: 0.10 s for a query matching 547 rows, 0.30 s for one matching 2,014. AND was fast because it matched far fewer rows, not because AND is cheaper. **When timing a search, separate "find the candidates" from "score the candidates".** OR stays the default (coverage beats speed here); AND stays selectable. 015b will weigh two fixes: a stored `tsvector` generated column so ranking stops re-parsing, or ranking only a capped candidate subset.

## Alternatives we didn't choose
- **Stemming or a Nepali analyser.** None exists in Postgres; `simple` is honest about that.
- **`\w` or `str.split()` tokenising.** Breaks Devanagari words, see above.
- **Normalising `chunks.text` in place.** Saves 39 MB but destroys the original bytes we cite.
- **Whole question as the query.** Measured useless (0 hits under AND, a third of the corpus under OR).
- **`pg_trgm` (fuzzy substring matching).** Might help later with spelling variants; not needed for a first keyword baseline.
- **Stripping NUL in the normaliser.** Would hide upstream data loss.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -c "from rag.normalise import normalise_for_search as n, extract_terms as t; print(n('२०८१')); print(t('के नागरिकताको लागि कति शुल्क चाहिन्छ'))"
python -m pytest tests/test_normalise.py tests/test_search.py -q
python -m eval.run_retrieval --mode keyword
```
Expected: `2081`, then a term list in which `के`, `लागि`, `कति`, `चाहिन्छ` are gone and `नागरिकताको` is whole. The eval run prints a keyword-path plan check mentioning `idx_chunks_text_search_fts`. Timings will differ on your machine. The last command needs the local database to have migration 003 applied and be reloaded.

## Problems we hit
- **Ranking cost mistaken for search cost**, described above; found by timing queries with different match counts.
- **Stop words leaking.** q09/q11/q13/q16 pulled in unrelated chunks via Romanized function words (`ko`, `ma`, `lagi`...) and the `s` token, so they were added after measuring.

## Known gaps (honest list)
- **The 0.24 s ranking cost is measured and explained but not fixed.** 015b addresses it.
- **`ts_rank` may poison fusion rather than help.** It is not comparable with cosine similarity (different scales, no shared meaning), so the two lists can only be combined by rank *position*, which is why 015b uses reciprocal rank fusion rather than adding scores. It also applies no IDF (rare-word weighting) or length weighting, so long OCR chunks full of common words can rank high. 015b must measure keyword-alone, vector-alone and fused hit@5 on the same questions and count how many fused top-5 chunks came only from the keyword list.
- **Relevance was eyeballed from excerpts, not measured**, because `expected_url_substrings` in the smoke set is still empty. The honest signal here is coverage (how many questions return anything), not quality.
- **q08 ("nagarikta pramanpatra kasari banaune") returns 0 hits in both modes.** Romanized words match nothing in a Devanagari corpus. Only 015c's alias table can fix that.
- **The hosted database still needs migration 003 and a reload** before hosted keyword search works. Only local was done.
- `आ.व.` tokenises into single letters `आ` and `व` on both sides. Harmless because both sides agree, but they are weak terms.
- The plan guard checks one query; a cost-based planner could still choose a sequential scan for a query made only of very common terms.

## What's next
Step 015b fuses the vector and keyword lists with reciprocal rank fusion (RRF), renames `Hit.similarity` to `score` (one field currently means cosine on one path and `ts_rank` on the other), fixes the ranking cost, and measures against the 014b baseline of 9 of 20 questions with a relevant hit and precision@1 of 25%. Then 015c adds the trilingual alias table, the only thing that can rescue q08.

## Check your understanding
1. A friend proposes `UPDATE chunks SET text = text_search` to save 39 MB. What breaks?
2. AND returned results in 2 ms and OR in 0.24 s. Why is "AND is cheaper" the wrong conclusion?
3. Why can the vector and keyword scores not simply be added together?

<details>
<summary>Answers</summary>

1. Citations would show text we altered (digits and joiners changed) instead of the government's original bytes, and the original could not be recovered. Display and citation must use `text`.
2. The index lookup is fast in both. The extra time is `ts_rank` re-parsing every matching row, and OR matches thousands of rows while AND matches few. Time candidate-finding and scoring separately.
3. `ts_rank` and cosine similarity are different scales with no shared meaning. Only rank position is comparable, which is why 015b uses RRF.
</details>
