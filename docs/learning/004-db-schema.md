# 004 – PostgreSQL + pgvector, documents/chunks schema

**Phase:** 1 · **Date:** 2026-10-10 · Committed straight to `main` (no issue, no PR — see `docs/PROGRESS.md`)

## What we did
We gave Saral a place to keep data. We set up a local PostgreSQL database named `saral`, installed the pgvector extension, and wrote the first **migration**, `db/migrations/001_initial_schema.sql`, which creates two tables: `documents` (one row per crawled page or PDF) and `chunks` (one row per piece of a document, with its vector). Around it we built `db/migrate.py` (applies migrations safely), `db/check_db.py` (health and size report) and `tests/test_db_schema.py` (36 tests). Final state: 89 tests passed, 1 skipped, `ruff` clean, and `python -m db.check_db` reports all PASS at 8.2 MB.

The environment part (resolving the PostgreSQL superuser credential, creating the UTF-8 database, installing pgvector 0.8.6) was done by hand by the planner, not by a coding subagent. We checked it with a real `halfvec(1024)` round trip, the `<=>` and `<#>` operators, and an HNSW index on `halfvec_cosine_ops`.

## Why we did it
The pipeline is crawl → process → embed → retrieve → answer → website. Step 003 gave us vectors with nowhere to put them. The schema also decides what retrieval can filter on (province, document type) and what a citation can show (source link, crawl date), so it must be right before we crawl anything.

## New concepts
- **Migration:** a numbered SQL file that changes the database structure, e.g. `001_initial_schema.sql`. Instead of editing the database by hand, you add a file; anyone (your laptop, a fresh clone, the hosted database) runs the same files in order and ends up with the same structure. Migrations are **forward-only**: to undo something you write `002_...`, you do not edit `001`.
- **Immutable once applied (checksums):** `db/migrate.py` stores a SHA-256 hash (a fingerprint of the file's bytes) of each applied migration in a table called `schema_migrations`. If an applied file later changes, it refuses to run. Without this, your local database, a fresh clone and the hosted database would silently drift apart with no error. The runner converts CRLF line endings to LF before hashing, because git on Windows may rewrite line endings and make an untouched file look edited on another machine.
- **Transactional DDL:** DDL means statements like `CREATE TABLE`. PostgreSQL can roll these back like any other change. Each migration runs in one transaction together with its bookkeeping row, so a failure leaves nothing half-done. A test proves a failing migration leaves no table and no `schema_migrations` row.
- **Where to enforce a rule: `NOT NULL` vs `CHECK` vs convention** (the main lesson of this step, from the code review). The same fact can be enforced in the schema, in the pipeline code, or nowhere. Schema constraints are cheap, always on, and apply to *every* writer, including scripts you write next month. But they only guard what they can express: `NOT NULL` happily accepts `''` and `'unknown'`. So we add `CHECK (language IN ('ne','en','mixed'))` and `CHECK (office_name <> '')`. Rule of thumb: if a bad value would be indistinguishable from good data later, make the database reject it.
- **NULL as "we don't know yet":** `document_type` is nullable on purpose. Classification (keep or skip) runs *after* ingestion, so NULL is the honest state, and `WHERE document_type IS NULL` becomes a review queue. If we forced `NOT NULL`, the pipeline would fill in `'other'`, which looks like real data forever. Use NULL when "not known yet" is a real state; never invent a placeholder.
- **Deliberate denormalization:** normally you store a fact once and join tables to read it. Here `chunks` carries a *copy* of its document's metadata. Two reasons: only service-relevant chunks are uploaded to the 500 MB hosted database (not the whole documents table), and every answer must show a source link and last-crawled date straight from the retrieved chunk. The honest cost: nothing enforces that the copies match. **Any change to a document's metadata means rewriting its chunks**, above all `crawl_date`, or a re-crawl would leave chunks citing a stale date to users.
- **`halfvec` vs `vector`:** `halfvec(1024)` stores each of the 1024 numbers in 16 bits instead of 32, halving vector storage to fit Supabase's free tier. Normalized components lie in [-1, 1], where half-float precision is about 1e-3, so cosine *ranking* is unaffected except between near-ties the retriever already treats as ties. The 1.46e-07 norm from [step 003](003-embedding-backend.md) is a float32 figure and does **not** survive storage.
- **Indexes cost megabytes:** an index is a side structure that makes one kind of query fast, and it takes disk space. Add one only when a query needs it. We dropped `idx_chunks_document_id` (redundant: `UNIQUE (document_id, chunk_index)` already creates an index starting with `document_id`), dropped a language index (2-3 distinct values, so the planner would never use it), and **deferred the trigram index** (estimated 50-100 MB+ for 20-30k Nepali chunks, nothing queries it yet; an unmeasured estimate). `check_db` prints per-index sizes so this stays visible.
- **Full-text search without a stemmer:** a stemmer reduces words to roots ("running" to "run"); PostgreSQL has none for Nepali. The `simple` config just lowercases and splits on word boundaries. We measured it on real Nepali: `to_tsvector('simple', ...)` gave `'नागरिकता':3 'नेपाल':1 'सरकारको':2 'सेवा':4`, correct tokens with the combining vowel marks (matras) intact. A test asserts `plainto_tsquery('simple', 'सरकार')` matches. Note `सरकारको` and `सरकार` remain different tokens; that is the price of no stemming, and trigrams and vectors help cover it.
- **HNSW:** a graph-based index for approximate nearest-neighbour search: it finds vectors *close to* the query quickly instead of comparing against every row. Building it while rows stream in is slower and gives a worse graph than building it once afterwards. So step 013 must drop the index, bulk load, then recreate it. The migration runner will **not** recreate a dropped index, because `001` is already recorded as applied. The exact statement is in the migration's comments.

## How it works
- `db/migrations/001_initial_schema.sql`: enables `vector` and `pg_trgm`; creates `documents` (unique `source_url`, `CHECK`s on `government_level`, `language`, `office_name`, and a rule that a provincial document must have a province); then `chunks` (foreign key to `documents` with `ON DELETE CASCADE`, nullable `halfvec(1024)` embedding because vectors are filled in later, copied metadata). Indexes: GIN on `to_tsvector('simple', text)`, HNSW with `halfvec_cosine_ops`, and location indexes. `content_hash` is indexed but deliberately *not* unique: the dedup policy for reposted circulars is decided in step 010.
- `db/migrate.py` → `apply_pending()`: lists files in order, applies each in a transaction, records its checksum. `modified_migrations()` detects edits and `print_status()` shows `MODIFIED`. Editing an applied file makes `--status` print `MODIFIED` and an apply exit 1, telling you to put the change in a new migration.
- `db/check_db.py` → `check_size()` and `size_level()`: connection, extensions, tables, indexes, then size. **400 MB warns and exits 0; 500 MB fails and exits 1.** An earlier version failed at 400, which was wrong: 400 MB is the budget for the *hosted, chunks-only* database, while the local one holds full documents and can legitimately exceed it. A check that exits non-zero during normal growth trains people to ignore it.
- `tests/test_db_schema.py`: each run creates a throwaway `saral_test_<random>` database, migrates it, and drops it in a `finally`. Each test runs in a transaction rolled back at teardown; expected-failure cases use **savepoints** (a rollback point inside a transaction) so one failed statement does not poison the connection for later tests.

## Skip vs fail: a green suite can lie
Originally a wrong password made all 12 database tests *skip*, and pytest still reported success. The fix classifies errors by `psycopg`'s `sqlstate` (the standard error code the server sends), not by message text. No sqlstate (connection refused, timeout) means the server is legitimately absent, so skip. Any sqlstate means a reachable server rejected us, which is a broken environment, so fail loudly. Unit tests feed fake exceptions with each sqlstate to prove the guard fires.

## Alternatives we didn't choose
- **A Postgres ENUM instead of `TEXT` + `CHECK`:** adding an ENUM value is its own migration; a `CHECK` is easier to change. All four government levels are allowed now so Phase 3 needs no schema change.
- **Joining to `documents` instead of copying metadata:** cleaner, but the hosted database will not contain `documents`.
- **`vector(1024)`:** more precise, double the storage.
- **An ORM or a tool like Alembic:** more machinery to learn; a small runner we can read is enough for now.
- **Creating every index up front:** simple, but burns the storage budget before any query needs them.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m db.migrate --status     # shows 001 applied
python -m db.check_db             # PASS lines, table and index sizes
pytest tests\test_db_schema.py
```
Needs `DATABASE_URL` in `.env`, in the form `postgresql://USER:PASSWORD@localhost:5432/saral` (see `db/README.md`). Experiment: add a space to a comment in `001_initial_schema.sql`, run `python -m db.migrate --status`, and watch it print `MODIFIED`; then undo the edit.

## Problems we hit
- **Skipped tests hid a broken environment:** fixed with sqlstate classification, above.
- **"FAIL at 400 MB" was wrong:** changed to WARN, above.
- **Redundant and unused indexes** in the first draft were removed after review.

## Honest limitations
- pgvector came from a **third-party community build** (`andreiramani/pgvector_pgsql_windows` 0.8.6_17), because there are no official Windows binaries. It was structurally inspected and virus-scanned, both SHA-256 hashes are in `db/README.md`, and it is local-only: production uses Supabase's own official pgvector. The official alternative is compiling with Visual Studio Build Tools and `nmake /F Makefile.win`.
- Nothing validates province *names* yet, only that a provincial document has one. Free text like "Bagmati" versus "Bagmati Province" would silently break location filtering; a canonical list comes with step 010's tagging.
- Local collation is `English_United States.1252`. It affects string sort order, not storage, and is fine because Nepali search uses `simple` plus trigrams.
- No advisory lock in the runner (single developer; a concurrent run just hits a primary-key violation and rolls back). `CREATE INDEX CONCURRENTLY` and `VACUUM` cannot run inside a migration transaction.
- In pgvector, HNSW applies `WHERE` filters *after* the index scan, so a location-filtered search can return fewer than K rows. Step 014 will need pgvector 0.8's `hnsw.iterative_scan`.
- Index size estimates for 20-30k chunks are estimates, not measurements.

## What's next
Step 005: the first Scrapy spider, for one federal site, storing raw HTML/PDFs with crawl dates. We now have somewhere to put documents and nothing to put in it. The crawling rules start to matter: respect `robots.txt`, at most 1 request per 2 seconds per domain, a User-Agent identifying the project with a contact address, and retries with backoff because government sites are slow and flaky. Raw files are never modified, so we can reprocess without re-crawling.

## Check your understanding
1. Why does `language` have a `CHECK` constraint when it is already `NOT NULL`?
2. `chunks` copies metadata from `documents`. What is the benefit, and what must you do when a document is re-crawled?
3. Why does the migration runner store checksums, and why does it normalize line endings before hashing?

<details>
<summary>Answers</summary>

1. `NOT NULL` only rejects missing values; it accepts `''` or `'unknown'`, which look like real data. `CHECK (language IN ('ne','en','mixed'))` rejects everything outside the allowed set, for every writer.
2. A chunk is self-sufficient in the small hosted database and returns its citation link and crawl date without a join. The cost is that nothing keeps the copies in sync, so a re-crawl must rewrite the document's chunks, or they cite a stale `crawl_date`.
3. Checksums stop an applied migration from being silently edited, which would make databases diverge. Git on Windows may convert CRLF/LF, so without normalizing, an untouched file could hash differently on another machine and look modified.
</details>
