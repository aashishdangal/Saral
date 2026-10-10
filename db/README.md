# db

Database schema and migrations for PostgreSQL + pgvector.

- `migrations/*.sql` - forward-only SQL migrations, applied in filename order.
- `migrate.py` - the migration runner. It stores a SHA-256 checksum of each applied file
  and refuses to run if an applied migration was edited: never edit an applied migration,
  add a new numbered one instead.
- `check_db.py` - health report, including database size against the hosted limit.

Connection strings and passwords never go in this folder; use `.env`.

## Setup on a fresh Windows machine

1. **Install PostgreSQL 17** (the EnterpriseDB installer is fine). Remember the
   `postgres` superuser password you choose. Default port is 5432.
2. **Create the database** with UTF-8 encoding (needed for Nepali text). In `psql`:

   ```sql
   CREATE DATABASE saral ENCODING 'UTF8' TEMPLATE template0 LC_COLLATE 'English_United States.1252' LC_CTYPE 'English_United States.1252';
   ```

   The local collation is `English_United States.1252`. That affects string sort order
   but not storage, and is acceptable because Nepali search uses the `simple` text-search
   config and `pg_trgm`, not locale-based ordering.
3. **Install pgvector** (see the next section), then restart the PostgreSQL service.
4. **Set `DATABASE_URL`** in `.env` (copy `.env.example` first), in the form
   `postgresql://USER:PASSWORD@localhost:5432/saral`. `.env` is gitignored.
5. **Run the migrations** (from the repo root, venv active):

   ```powershell
   python -m db.migrate --status   # see what is pending
   python -m db.migrate            # apply
   ```
6. **Verify:**

   ```powershell
   python -m db.check_db
   ```

   Every line should say PASS or WARN. It also prints table and index sizes. Size levels:
   below 400 MB is PASS, 400 MB up to 500 MB is WARN (exit code stays 0), 500 MB or more
   is FAIL (exit code 1). The 400 MB figure is the budget for the *hosted, chunks-only*
   database; the local database holds full documents and can legitimately exceed it.
   Override the budget with `--max-mb` (and `--limit-mb`) when checking another database.

Tests (`pytest tests/test_db_schema.py`) create and drop their own throwaway database,
so they never touch `saral`. They skip if `DATABASE_URL` is unset or the server is down.

## About the local pgvector binary

There are no official pgvector binaries for Windows. The local install uses a
**third-party community build**: `andreiramani/pgvector_pgsql_windows`, release
`0.8.6_17` (pgvector 0.8.6 for PostgreSQL 17). It was virus-scanned and structurally
inspected before installing. To check a download against what was installed:

| File | SHA-256 |
|------|---------|
| release zip | `420388E9E9F05D92F06D6967CE8772483629B27A66CA9255925FA0FDD445438E` |
| `vector.dll` | `5B194DBE938F0BE9AA48630D83E39E2ADEFFD119ADB859E8BB13CE6C674C640A` |

```powershell
Get-FileHash <file> -Algorithm SHA256
```

The official alternative is compiling pgvector from source with Visual Studio Build
Tools and `nmake /F Makefile.win` (see the pgvector README).

This binary only ever runs on the developer's PC. The hosted Supabase database uses
Supabase's own official pgvector, so this build never reaches production.

## Keeping chunks consistent with documents

Retrieval metadata (government level, province, district, local level, language, source
URL, crawl date, office name, title, OCR flag, document type) is deliberately copied from
`documents` onto every row in `chunks`, so a chunk is self-sufficient in the small hosted
database. The price is a rule: **any change to a document's metadata requires rewriting
its chunks.** This matters most for `crawl_date`: a re-crawl updates
`documents.crawl_date`, and chunks that are not rewritten keep citing the old date, which
the product shows to users.

## Indexes that are deliberately not created yet

- **Trigram index on `chunks.text`**: the `pg_trgm` extension is installed, but the index
  is estimated at 50-100 MB+ for 20-30k Nepali chunks and nothing queries it yet. Create
  it in the hybrid-search step after measuring on real data.
- **HNSW rebuild**: for a large bulk load, drop `idx_chunks_embedding_hnsw`, load, then
  recreate it (statement is in the migration's comments). `db.migrate` will not recreate a
  dropped index, because migration 001 is already recorded.

## Deploying to Supabase (step 023)

Things that differ from the local database and will bite if forgotten:

- **Transaction pooler (port 6543) breaks psycopg's automatic prepared statements.** Run
  migrations over the direct or session connection, or pass `prepare_threshold=None` when
  connecting.
- **Tables in `public` are exposed through Supabase's REST API.** Enable row level
  security on `documents` and `chunks` with read-only access, otherwise the public anon
  key could write to them.
- **Extensions may live in the `extensions` schema**, so unqualified names such as
  `halfvec_cosine_ops` only resolve if that schema is on `search_path` (it is by default).
  Check this if an index creation fails with "operator class does not exist".
