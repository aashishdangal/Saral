# 015b-1 – Ranking cost: store the tsvector instead of rebuilding it

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
Keyword search is about 9.5x faster and returns exactly the same answers. Migration `db/migrations/004_text_search_tsv.sql` adds a column `text_search_tsv` that holds the pre-parsed words of every chunk. The keyword query in `rag/search.py` now reads that column instead of re-parsing text on every search. We also renamed `Hit.similarity` to `Hit.score`, because the next step is the first to handle cosine similarity and `ts_rank` side by side. Nothing about fusion is built yet.

## Why we did it
[015a](015a-keyword-search.md) ended with a measured but unfixed gap: finding matching rows was fast, but ranking them cost up to 0.6 s per question. The next step (015b-2) fuses the keyword list with the vector list, and 015b-3 uses that fused list to measure retrieval against the 014b baseline. A slow keyword leg would dominate the hosted path, which already pays about 78 ms per round trip to Neon. So the ranking cost is fixed first, and fixed *without changing a single result*, because the list is about to become the thing later steps are compared against.

## New concepts
- **Lookup cost vs ranking cost.** Lookup is "which rows contain the word `passport`?". Ranking is "which of those rows is best?". These are separate bills. The GIN index (see 015a) makes lookup cheap. Ranking needs a score per matching row, and the score needs that row's parsed words.
- **Why common words cost the most.** `ts_rank` needs a `tsvector` (the sorted token list, e.g. `'500' 'fee' 'passport'`) for each match. If the query builds it inline with `to_tsvector(...)`, Postgres re-parses the full text of every matching row. A common term matches more rows, so it costs more. That is the opposite of the intuition that a popular word is easy. The broadest smoke question matches 10,481 rows.
- **Stored generated column.** A column whose value Postgres computes from other columns and saves on disk. Think of a spreadsheet cell with a formula whose result is also written into the file. Declared as `GENERATED ALWAYS AS (expression) STORED`. The parsing happens once, when a row is written, not on every search. Postgres keeps it in step automatically, so it cannot go stale.
- **IMMUTABLE vs STABLE.** Postgres labels each function by how predictable it is. IMMUTABLE means the same inputs always give the same output, forever (`lower('A')`). STABLE means the same inputs give the same output within one statement but could change between statements, for example because a setting changed. A generated column is saved on disk, so only IMMUTABLE expressions are allowed: a stored value that could silently differ from a fresh calculation would be a lie.
- **Why the one-argument `to_tsvector` is rejected.** `to_tsvector(text)` uses the session setting `default_text_search_config`, so its answer depends on a setting that can change. It is only STABLE. The two-argument form `to_tsvector('simple'::regconfig, text)` names the config explicitly and is IMMUTABLE. The `::regconfig` is a type cast meaning "this word is a text-search configuration"; it makes the pinned config visible in the DDL.
- **Why generated columns are left out of INSERT/COPY.** Postgres rejects any attempt to write to one, because it owns the value. So `db/load_chunks.py` fills `text_search` as before and never mentions `text_search_tsv`. Its schema check only verifies that the column exists.
- **Neutral score name.** Cosine similarity means "how close in meaning". `ts_rank` is a term-count-based number with no shared meaning or scale. Calling both `similarity` is a lie about one of them, so the field is now `Hit.score`, documented as ordering its own list only, not comparable across lists. This is why 015b-2 fuses by rank position.
- **Migration checksum.** `db/migrate.py` records, for each applied migration, a hash of the file's contents in the `schema_migrations` table (`file_checksum()`). On later runs, a file whose hash differs from the recorded one is reported as `MODIFIED`. It is an alarm for "someone edited a migration that already ran somewhere", which means databases built from the old and new text could differ.

## How it works
- `db/migrations/004_text_search_tsv.sql`: adds `text_search_tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, text_search)) STORED`, creates `idx_chunks_text_search_tsv` (GIN) on the plain column, and drops 003's `idx_chunks_text_search_fts`, which indexed an expression and would be a duplicate. Adding the column rewrites the table, so it takes a minute or two.
- `rag/search.py` keyword SQL: `ts_rank(text_search_tsv, query)` and `WHERE text_search_tsv @@ query`. Both read the stored column. `KEYWORD_INDEX` is now `idx_chunks_text_search_tsv`, so the plan guard in `explain_keyword()` and `eval/run_retrieval.py` -> `check_keyword_plan()` checks for the new index.
- `Hit.similarity` became `Hit.score` in `rag/search.py`, with call sites updated in `eval/run_retrieval.py` and the tests.
- `db/check_db.py` expects the new index name. `db/load_chunks.py` requires `text_search_tsv` to exist but never writes it.

## Results (21 smoke questions, same questions, same connection, before and after)
| | Before | After |
|---|---|---|
| Total keyword time | 5.492 s | 0.579 s (9.5x) |
| Worst question, q05 (10,481 rows) | 0.593 s | 0.098 s |
| q03 (3,532 rows) | 0.493 s | 0.034 s |
| q06 (2,714 rows) | 0.420 s | 0.024 s |
| q01 (7,267 rows) | 0.380 s | 0.098 s |

After: median 21 ms, p90 70 ms, max 98 ms, and 10 of 21 questions under 20 ms.

**Correctness is the real result.** All 21 questions returned an identical top-5: the same `(source_url, chunk_index)` in the same order, with the same `ts_rank` to six decimal places, and identical matching-row counts. A speed fix is only a fix if the output does not change, and we proved both.

**Disk cost.** Predicted before writing the migration: about 2.25 KB per tsvector from a 3,000-row sample, so about +79 MB over 36,644 chunks. Measured: database 341 MB to 423.8 MB (about +83 MB); `chunks` table 326 to 409.18 MB; the new index 35.62 MB (a bit smaller than the 38 MB one it replaced); the HNSW vector index unchanged at 94.41 MB. That is far under CLAUDE.md's 800 MB alert, but the Neon cap is 1 GB, so every added megabyte is now a deliberate choice.

## Alternatives we didn't choose
- **Rank only a capped candidate set** (for example `LIMIT 2000` before ranking). Free on disk, but the cap picks arbitrary rows, so the top-k stops being reproducible. This list becomes the regression gate for the next step, so trading reproducibility for roughly 70 ms was not worth it.
- **A plain `tsvector` column filled by the loader.** Works, but drifts from `text_search` whenever someone forgets the UPDATE. A generated column cannot drift.
- **Keep the expression index and live with the cost.** The keyword leg is about to be fused with the vector leg; a 0.6 s leg would dominate the hosted path.
- **Drop `text_search` now that the tsvector exists** (about 30 MB saved). Kept: 015c's trilingual alias work and any later fuzzy or trigram matching want a normalised copy of the text. `chunks.text` stays byte-identical, because a citizen is shown the government's own bytes.

## Try it yourself
These need a local database with migration 004 applied.
```powershell
.venv\Scripts\Activate.ps1
python -m db.migrate --status
python -m db.check_db --target local
python -m eval.run_retrieval --mode keyword --k 5 --out "$env:TEMP\015b1-keyword-check.md"
b1-keyword-check.md"
python -m pytest tests/test_search.py tests/test_db_schema.py -q
```
Expected: 004 shown as applied, no check_db failures, and a plan line mentioning `Bitmap Index Scan on idx_chunks_text_search_tsv`. Timings will differ on your machine.

The `--out` matters. The runner's default report path, `eval/reports/014b-baseline.md`, holds the hand-written retrieval verdicts that 015b-3 measures against. The runner refuses to overwrite it on purpose, and its error message suggests `--force`, which is not the way around that: it would destroy the baseline. Always send practice runs to a throwaway path.

To see the IMMUTABLE rule yourself, in `psql` (a temp table disappears with the session):
```sql
CREATE TEMP TABLE t (s text, a tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig, s)) STORED);  -- accepted
CREATE TEMP TABLE u (s text, a tsvector GENERATED ALWAYS AS (to_tsvector(s)) STORED);  -- ERROR: generation expression is not immutable
```
We tested three forms on PostgreSQL 17.11: `to_tsvector('simple', s)` is accepted (the unknown literal resolves to the two-argument form), the `::regconfig` form is accepted and is what we use, and `to_tsvector(s)` is rejected.

## Problems we hit
- **A target was missed.** The plan said worst case under 20 ms; the broadest query takes 98 ms. What remains is no longer parsing: it is reading roughly 23 MB of stored tsvectors for 10,481 candidate rows. The only real lever left is capping candidates, which we rejected above. This is accepted, not solved.
- **Migration 004's comments were edited after it was applied.** That changed the file's checksum, so `db.migrate --status` printed `MODIFIED`, and we updated the recorded checksum by hand. That was safe only because the DDL was identical and nothing needed re-applying. Normally a mismatch is exactly the alarm you want. It is the exception, not the rule: if the SQL itself had changed, the right move is a new migration (005), never editing or re-stamping an old one.

## Known gap (deliberate)
The hosted database is still on migration 003 in this step, so it has no `text_search_tsv`, and `db.check_db --target hosted` will fail on the renamed index until 003 + 004 and a reload land there. That is intentional sequencing, not breakage.

## What's next
015b-2: reciprocal rank fusion in a new `rag/fuse.py`. It merges the vector and keyword lists by rank position, never by score, since cosine and `ts_rank` share no scale. It keys results on `(source_url, chunk_index)` rather than `chunks.id`, which renumbers on every reload. Then 015b-3 measures hit@5 for vector alone, keyword alone and fused, against the 014b baseline of 9 of 20 questions with a relevant hit and precision@1 of 25%.

## Check your understanding
1. The GIN index already finds matching rows in milliseconds. Why was the query still slow?
2. Why would `GENERATED ALWAYS AS (to_tsvector(text_search)) STORED` be rejected, and what is the fix?
3. How do we know the 9.5x speed-up did not quietly change the search results?

<details>
<summary>Answers</summary>

1. The index only handles lookup. `ts_rank` still needed a tsvector for every matching row and rebuilt it by re-parsing the full text, so the most common terms (most matches) cost the most.
2. The one-argument `to_tsvector` depends on the `default_text_search_config` setting, so it is STABLE, and generated columns require IMMUTABLE. Name the config: `to_tsvector('simple'::regconfig, text_search)`.
3. We compared the 21 smoke questions before and after: identical top-5 (same `(source_url, chunk_index)`, same order, same `ts_rank` to six decimals) and identical matching-row counts.
</details>
