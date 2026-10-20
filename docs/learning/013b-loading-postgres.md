# 013b – Loading Postgres from the cache: verify first, one transaction, and name the half-finished state

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
We added `db/load_chunks.py` (the loader), `db/migrations/002_citation_urls_and_office_name_en.sql` (two new columns) and `tests/test_load_chunks.py` (21 tests), and extended `db/README.md`. One command, `python -m db.load_chunks --yes`, fills the local PostgreSQL database from the vector cache that step 013a built overnight.

Measured on the live database: **8,701 documents and 36,644 chunks**, 0 NULL embeddings, every vector 1024-dimensional. The database is **308.6 MB** (we predicted about 345 MB; CLAUDE.md alerts at 400 MB, the hosted cap is 500 MB). `chunks` with its indexes is 293.9 MB, of which the HNSW index is 94.4 MB and the full-text (GIN) index 39.8 MB; `documents` is 6.4 MB. Load about 27 s, index rebuild about 5 s, `ANALYZE` about 6 s. A top-5 cosine search uses the index and takes 59 ms (an earlier exact search without the index took 99 ms; the Gemini call after it takes 3-4 s). Full suite: 1447 passed, 1 skipped (a pre-existing gate, `SARAL_RUN_MODEL_TESTS=1`, for a test that needs the real 2 GB model).

## Why we did it
Pipeline position: crawl, process, chunk ([012](012-chunking.md)), **embed (013a, then load: 013b)**, upload to the hosted database (013c), retrieve, answer. Step 013a chose which chunks are worth keeping (`rag/selection.py`) and embedded them into a local SQLite file, `data/embeddings/cache.sqlite`. It wrote nothing to Postgres. Until the vectors are in Postgres nobody can run a similarity search, and we want to see the real size and speed locally before spending the hosted 500 MB.

The cache is **content-addressed**: each vector is stored under the sha256 of the exact string that was embedded. If two chunks have the same string, they share one cached vector, so the expensive model never runs twice for the same text.

## New concepts
- **Transactional DDL.** A *transaction* is a group of SQL statements that either all take effect or none do. *DDL* is the statements that change structure (`DROP INDEX`, `CREATE TABLE`). Many databases cannot undo DDL; **Postgres can**. Example: inside a transaction, `DROP INDEX x;` followed by a crash leaves index `x` exactly where it was. Our loader depends on this.
- **`COPY` vs `executemany`.** `executemany` sends one `INSERT` per row: 36,644 round trips. `COPY ... FROM STDIN` opens one command and streams all rows through it. Same result, far fewer conversations with the server. (We also did not add a `--batch-size` flag: `COPY` streams row by row, so the flag would have been dead code.)
- **HNSW index.** An index that makes "find the 5 nearest vectors" fast by building a graph of neighbours. Building it is the slow part. If it exists while rows are inserted, each row is added to the graph one at a time; building it **once over finished data** is faster and gives a better graph. So we drop it, load, and rebuild.
- **`halfvec` and narrowing.** Our cache holds float32 numbers (4 bytes each). The column is `halfvec(1024)`, float16 (2 bytes each), to halve vector storage against the 500 MB cap. Narrowing loses a little precision, so we check it rather than assume. **Cosine similarity** measures the angle between two vectors: 1.0 means pointing the same way, and it is what search ranks by. The loader re-reads 20 stored vectors and compares each against its cached original; below 0.9999 it fails. Measured worst case: 1.000000.
- **Fan-out.** 404 of the 36,644 chunks share their embedded string with another chunk, so they share one cached vector. Each chunk row still gets its own copy of it.
- **The `model@revision` stamp.** Every chunk row records `BAAI/bge-m3@5617a9f6...` (`EMBEDDING_MODEL` in the loader). Vectors from two different models are not comparable, so if weights ever change, Postgres can show which rows are stale, the same way the SQLite cache does.
- **NUL.** The character with code 0. `pypdfium2` emits it when a PDF font has no glyph mapping (found in step 008b), so a NUL is *proof* a character was lost. Postgres `TEXT` cannot store it. Stripping it would hide the damage, so the loader refuses.

## How it works
Three phases in `db/load_chunks.py`:
- **Phase A, `phase_a()` (writes nothing).** `verify_chunks()` and `check_cache()` fail the whole run, with a count and a few examples, if: one `content_hash` maps to more than one `source_url` (or the reverse); chunks of one document disagree on a document-level field; `chunk_index` is not exactly 0..n-1; a vector is missing from the cache or the wrong size; a `crawl_date` will not parse; an `office_name_ne` is empty; or any string field contains a NUL. About 17 s. The point: the load is a `TRUNCATE`, so a half-wrong load would replace a good database with a bad one. **Verify before you truncate.**
- **Phase B, `load_rows()`.** One transaction: `DROP INDEX`, `TRUNCATE documents CASCADE`, `COPY` documents, read back the new ids, `COPY` chunks (each vector goes in as text and Postgres parses it into a `halfvec`). Any failure or Ctrl-C rolls back to the previous rows **with their index**. Then, deliberately **outside** that transaction, `rebuild_index()` runs `CREATE INDEX` and `ANALYZE`. If the slow build were inside, one slow or failed build would hold the whole load hostage.
- **Phase C, `run_checks()`.** PASS/FAIL checks on what was actually stored: the row counts, no NULL embeddings, no wrong-dimension vectors, the 20-vector cosine check, a nearest-neighbour search that must return the chunk whose own vector was used as the query, that `idx_chunks_embedding_hnsw` exists again, and the table and index sizes against CLAUDE.md's 400 MB alert level. That last self-match is the cheap end-to-end proof that the vectors and the index really work: if a row's nearest neighbour is not itself, something is wrong with the load, the narrowing or the index.

**The half-finished state is real, so the tool names it.** Because the index build is outside the transaction, there is a moment where the data is committed but the vector index is missing. If the build fails or you press Ctrl-C there, `_write_and_report()` prints: *"Data is committed (8701 documents, 36644 chunks) but idx_chunks_embedding_hnsw is MISSING. Rerun: python -m db.load_chunks --yes"*. And `python -m db.migrate` will **never** repair it: migration 001 is already recorded in `schema_migrations`, so it never runs again. A search would still work, just with a slow exact scan, so this failure would otherwise be silent. The general lesson: put what must be all-or-nothing in one transaction, then for every step outside it ask *"what does the system look like if the process dies right here?"* and make the tool say so.

**Why a full truncate-and-reload instead of updating rows.** Chunks carry copies of their document's metadata (`source_url`, `crawl_date`, `office_name`, location fields) so a chunk row is self-sufficient in the small hosted database and every citation shows source and date without a join. The price, from step 004: change a document's metadata and you must rewrite its chunks, or they keep citing a stale `crawl_date`. A full reload at 8,701 documents costs about 40 s and removes that drift entirely. Incremental upsert is left to 013c.

**`document_type` is an annotation, not a gate.** Step 004's schema comment said "do not upload unclassified chunks", but `document_type` is NULL on all but 318 of 36,644 chunks; that rule as written would block almost everything. It is restated: `rag/selection.py` decides what is worth uploading.

**Migration 002 and `citation_urls`.** CLAUDE.md's dedup rule says keep one canonical copy and record the other URLs. `citation_urls TEXT[]` is where they live. NULL means "cite `source_url` alone", true for about 99% of rows; NULL beats storing a one-element array 36,000 times (`normalize_citation_urls()` does that mapping). `office_name_en TEXT` is added now, ahead of the bilingual UI, because adding a column after the hosted upload would mean rewriting 36,644 hosted rows. `office_name` itself holds the **Nepali** name (developer's decision, 2026-10-19).

**An honest wrinkle in `citation_urls`.** Exactly 381 chunks across 22 documents carry an extra citation URL, and every one of those extra URLs is on the *same host* as the row's own `source_url`. Yet the docstring in `rag/selection.py` says its cross-site rule found 12 content hashes on 2-3 sites covering 244 chunks, a smaller number. Two things explain the gap. First, `selection.py` compares the `site` folder a chunk came from, **not** the URL host (`donidcr` and `mowcsc` both serve PDFs from `giwmscdnone.gov.np`, so the host cannot tell those two publishers apart). Second, the field is also written earlier by the per-site dedup of step 010a. So `citation_urls` has two sources feeding it, and `selection.py`'s 12/244 is not the whole story. We have not changed anything because of this; the reader should simply not treat 244 as the count of rows with extra URLs.

## Alternatives we didn't choose
- **Everything in one transaction, index build included.** Simplest to reason about, but a slow build blocks the load and a rollback throws away 27 s of good work. We chose a named intermediate state instead.
- **Keep the index and insert normally.** Slower, and a worse graph.
- **`executemany` inserts.** Thousands of round trips for no benefit.
- **Upsert by `content_hash`.** Faster on re-crawls, but every changed document must also rewrite its chunks or they cite stale dates. Not worth it at 40 s; revisited in 013c.
- **Stripping NULs.** Makes the error go away and hides lost characters. Refusing is honest.
- **Storing float32.** Double the vector storage for no measurable retrieval gain (worst-case cosine 1.000000).

## Try it yourself
Needs the local Postgres running and `DATABASE_URL` set in `.env`. The dry run writes nothing.

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"

# The tests (21 of them, no real database needed for most)
.venv\Scripts\python.exe -m pytest tests/test_load_chunks.py -q

# Phase A only: verify everything, write nothing (about 17 s)
.venv\Scripts\python.exe -m db.load_chunks --dry-run

# Refuses without --yes, because it TRUNCATES
.venv\Scripts\python.exe -m db.load_chunks; echo $LASTEXITCODE     # prints a message, then 1

# The real load: Phase A, load, rebuild, ANALYZE, checks. Expect "No failures."
.venv\Scripts\python.exe -m db.load_chunks --yes

# Is the vector index there, and how big is everything?
.venv\Scripts\python.exe -m db.check_db
```
`check_db` prints one line per expected index and the table and index sizes. Expect every line to
say PASS, `idx_chunks_embedding_hnsw` among them, and about 308 MB. If that index line says FAIL,
rerun the `--yes` command: the data is fine, only the index is missing.

(Do not try to shorten that last command into a `python -c "..."` one-liner with SQL in it.
PowerShell does not treat `\"` as an escape, so the string ends early and you get
`An expression was expected after '('`. Put such a query in a `.py` file, or use `psql`.)

## Problems we hit
1. **Review verdict CHANGES NEEDED, and the finding was the real lesson.** The loader had the transaction boundary right but said nothing when the HNSW rebuild failed after the commit, and a Ctrl-C there escaped as a raw traceback because `KeyboardInterrupt` is not a `psycopg.Error`. Fix: `write_database` was split into `load_rows` and `rebuild_index`, and the recoverable state is now named in the message (kept as a thin wrapper, `write_database`, for callers and tests).
2. **A reviewer finding that was half right, and checking it mattered.** The review claimed a malformed `DATABASE_URL` could print the password in the error. We tested it: libpq reports `missing "=" after "not-a-url" in connection info string`, the bad token and never the password, so that claim is false. But the test showed the uncaught `ProgrammingError` produced a traceback instead of one clean line, so the fix (catch `psycopg.Error`, print `first_line(exc)`) was still made. Lesson: reproduce a claim before acting on it; you may fix a different, real problem than the one described.
3. **Three properties nothing tested.** Tests were added for: the shared-string fan-out (404 chunks, one vector, each row its own copy); awkward text (Devanagari, a double quote, a backslash, a newline, a tab, and a literal `\N`, which is `COPY`'s own marker for NULL) round-tripping byte-identically through `COPY`; and atomicity (a reload that fails partway leaves the original rows *and* the index intact).

## What's next
**013c: upload to the hosted Supabase database. This is blocked:** there is no Supabase project yet and no hosted key in `.env` or `.env.example`, so the developer must create the free-tier project first. The corpus is 308.6 MB measured (345 MB predicted) against the 500 MB cap, and step 015's trigram index (50-100 MB) still has to fit. `db/README.md` already lists the Supabase gotchas: the transaction pooler breaks psycopg's prepared statements, row level security applies to `public` tables, and extensions live in the `extensions` schema. Incremental upsert, deferred from here, belongs in 013c because a hosted reload is costly.

## Check your understanding
1. Why does the loader run `CREATE INDEX` outside the transaction, and what state can that leave behind? Why will `python -m db.migrate` not fix it?
2. Why does Phase A refuse a NUL character instead of removing it?
3. Chunks copy their document's `crawl_date`. What goes wrong if you update only the `documents` row, and how does a full reload avoid it?

<details>
<summary>Answers</summary>

1. So a slow or failed index build cannot hold the load hostage or undo good data. It can leave "data committed, vector index missing". Migration 001 is already recorded in `schema_migrations`, so `db.migrate` never runs its `CREATE INDEX` again; only rerunning `python -m db.load_chunks --yes` rebuilds it.
2. A NUL proves a character was lost upstream (the `pypdfium2` font-mapping problem from 008b), and Postgres `TEXT` cannot hold it. Stripping it would hide the damage; failing loudly keeps the upstream bug visible.
3. The chunks keep the old `crawl_date`, so citations show a stale date. A truncate-and-reload rewrites every document and chunk from the same source in one pass, so they cannot disagree.
</details>
