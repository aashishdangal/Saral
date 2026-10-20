# 013c – Uploading to Neon: guard the destructive command, and measure before you build

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
We copied the 36,644 embedded chunks (8,701 documents) from the local Postgres to a free hosted Postgres on **Neon**, so the website can query them from the internet. The same loader from [013b](013b-loading-postgres.md) does the work; it gained a `--target {local,hosted}` flag and a safety guard. Files changed: `db/migrate.py`, `db/load_chunks.py`, `db/check_db.py`, `.env.example`, `.gitignore` and three test files.

Result: the hosted counts match local exactly, with 0 NULL embeddings, 0 wrong-dimension vectors, and a worst-case cosine of 1.000000 over 20 sampled vectors after the `halfvec` round trip. Almost all the new code is about *not hurting yourself*, not about moving data.

## Why we did it
Pipeline position: crawl, process, chunk ([012](012-chunking.md)), embed and load ([013b](013b-loading-postgres.md)), **upload (013c)**, retrieve, answer, website. The hosted API (on Render) cannot reach a database on the dev PC, so the final chunks and vectors must live somewhere public. Crawling, OCR and embedding stay local; only the finished chunks go up.

### The decision: Neon instead of Supabase
`CLAUDE.md` said Supabase from day one. On 2026-10-20 we re-checked both providers' live pricing and switched to Neon. (`CLAUDE.md` is a local-only file that is never committed, so the diff will not show this change.)

| | Supabase free | Neon free |
|---|---|---|
| Storage | 500 MB per project | 1 GB per project |
| Idle behaviour | paused after 7 days idle, manual restore | scale-to-zero after 5 min idle, wakes automatically |
| Compute | small | 100 CU-hours/month, autoscales to 2 CU (8 GB RAM) |

The deciding argument was arithmetic: the database is already **306 MB**, and step 015's trigram index will add 50-100 MB. Supabase's 500 MB would be nearly full before Phase 2 even starts. Switching cost almost nothing, because both are plain Postgres with pgvector: only the connection string changes.

## New concepts
- **Connection string (URL).** One line such as `postgresql://user:PASSWORD@host/dbname` that says where the database is and how to log in. The password is *inside* it. Ours lives in `.env` as `HOSTED_DATABASE_URL` and is never printed.
- **Scale-to-zero.** The free compute shuts down after 5 idle minutes and wakes on the next query. The first query after idle took **140 ms** extra to wake it. When timing anything, discard that first query or it looks like a slowdown.
- **Connection pooler (PgBouncer).** Opening a database connection is expensive, so a pooler keeps a few real connections and lends them to many clients. In **transaction mode** a client holds a real connection only for one transaction; the next transaction may get a different one. So anything *session-level* (a `SET` meant to last "for my connection") cannot be remembered: there is no stable "my connection". Neon offers a direct string and a pooled one whose hostname contains `-pooler`. Pooling suits many short web requests; it does not suit a bulk loader.
- **`maintenance_work_mem`.** How much memory Postgres may use for jobs like `CREATE INDEX`. Too little and the HNSW graph build runs slowly.
- **Index existing vs. index used.** Creating an index does not guarantee the planner uses it. `EXPLAIN (ANALYZE) <query>` prints the plan it actually chose.

## How it works
- `db/migrate.py` → `TARGET_ENV_VARS`: maps `local` to `DATABASE_URL` and `hosted` to `HOSTED_DATABASE_URL`. `migrate`, `load_chunks` and `check_db` all import it, so the mapping lives in one place.
- `db/migrate.py` → `check_target_host(url, target)`, called from `get_target_url()` **before any connection is opened**. It refuses (a) a `hosted` target whose host does not end in `.neon.tech`, (b) a `hosted` target whose host contains `-pooler`, and (c) a `local` target whose host *does* end in `.neon.tech`.
- `db/load_chunks.py` → main: resolves the URL first (even for `--dry-run`, to prove the wiring), prints `Target: hosted - about to TRUNCATE and reload this database.`, then runs the 013b phases.
- `db/load_chunks.py` → `rebuild_index()`: sets `maintenance_work_mem = '512MB'` (it was 1 GB locally).
- `db/load_chunks.py` → `rerun_command(target)`: builds the "rerun this" hint printed after a failure.

### Idea 1: two databases, one `TRUNCATE`, no undo
The loader runs `TRUNCATE documents CASCADE`, which deletes everything. Locally that is fine because we can reload. But Neon's free plan keeps only a **6-hour history window** and has no instant restore. One wrong flag could wipe the wrong database for good.

The fix is a guard that checks the target's host **before** anything dangerous can happen. The general lesson: *validate a destructive operation's target before you could possibly perform it, and run the cheap check first.* It costs microseconds, versus 66 seconds of load or an unrecoverable wipe. It is a pure string check, so it needs no database to test.

Why is the missing undo acceptable? Because **local is the source of truth and hosted is a derived copy**. If hosted is ever damaged, the 162 MB embedding cache rebuilds it. A copy you can regenerate does not need a backup; the original does.

### Idea 2: error messages must not leak the password
The URL contains the password, so any message that echoes the URL leaks it into terminals, logs and screenshots. `check_target_host` extracts only the hostname with `urllib.parse.urlsplit(url).hostname`, and its messages name only the host and the target. If the URL cannot even be parsed, it says `(no host found)` instead of quoting it.

A **test** in `tests/test_db_schema.py` builds a URL with the fake password `SUPERSECRETPW` and asserts the string is absent from the error message, including for a garbage URL. A test is the right place because the danger is a *future* edit: someone helpfully adds the URL to an error "for debugging", and the test fails immediately. This enforces `CLAUDE.md`'s rule "Never print secrets in logs, test output, error messages".

### Idea 3: the pooled connection would have broken the index silently
`rebuild_index()` runs `SET maintenance_work_mem = '512MB'` so the vector index builds in memory. On the `-pooler` endpoint that `SET` is dropped (see transaction mode above). We measured the default on this Neon project: only **64 MB**. The index would still build, just slowly, with no error and no warning, which is the worst kind of bug. So the guard refuses a `-pooler` host, turning a silent slowdown into a loud message that says to use the direct string.

Why 512 MB? The vector data is only about **75 MB** (36,644 chunks x 1024 dimensions x 2 bytes for `halfvec`), so 512 MB is ample, and Neon advises staying under 50-60% of the compute's RAM.

### Two smaller things
- **`db/check_db.py` budget** changed from 400 MB warn / 500 MB fail to **800 / 1024**. The old numbers encoded Supabase's cap. A threshold copied from an assumption that later changes becomes a false alarm (or false comfort).
- **The failure hint carries the target.** After a failed hosted load, telling the operator to run the plain local reload would be actively harmful, so `rerun_command()` always includes `--target`.

## Measured results
- Hosted server: Postgres 17.11, pgvector 0.8.0 (`halfvec` needs 0.7.0 or newer). That is an exact match with local 17.11, so migrations 001 and 002 applied cleanly to the empty database.
- Upload: verify 2.9 s, load 66.8 s, HNSW build 13.4 s, `ANALYZE` 4.3 s.
- Sizes: whole database **306.5 MB of the 1 GB** limit. `chunks` 292.6 MB, `documents` 6.2 MB. The HNSW index alone is 94.4 MB and the full-text index 38.8 MB, so about a third of the database is index, not content. **Index size, not document size, is what the storage cap really constrains.**
- Planner check: `EXPLAIN (ANALYZE)` shows `Index Scan using idx_chunks_embedding_hnsw on chunks`, and both the indexed and unindexed queries return the identical 5 ids. An index existing is not the same as an index being used; `EXPLAIN` is how you tell.
- **Measure the server and the network separately, or you will fool yourself.** A top-5 search timed from Python takes **78 ms** with the index and **172 ms** without. That looks like a mere 2.2x win. But `EXPLAIN (ANALYZE)` reports the server's own work as **0.5 ms** with the index and **100.6 ms** without — the index does **about 200x less work**. The difference is that a bare `SELECT 1` to this Neon project also takes **78 ms**: that is the round trip from Nepal to Singapore (`ap-southeast-1`), and every query pays it. So the indexed search is *entirely* network time; the database does essentially nothing. Two lessons. First, wall-clock timing of a remote database measures your internet connection at least as much as your query, so use `EXPLAIN (ANALYZE)`'s own figure when you want to know whether an index helped. Second, for this product the floor on hosted retrieval is latency, not compute — no amount of index tuning gets below ~78 ms, which is worth knowing before optimising the wrong thing.

## Alternatives we didn't choose
- **Stay on Supabase.** 500 MB would be nearly full before Phase 2.
- **Trust the operator to pass the right flag.** People slip at exactly the moments that cost the most.
- **Use the pooled string.** Fine for the web API later, wrong for a bulk load that relies on session settings.
- **Incremental upsert plus resume.** Planned, then not needed (see Problems).

## Try it yourself
Needs `HOSTED_DATABASE_URL` (the direct string, not `-pooler`) in `.env`. `--dry-run` writes nothing.

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"

# Guard tests, including the password-not-in-message test (no database needed)
.venv\Scripts\python.exe -m pytest tests/test_db_schema.py -q

# Verify only, write nothing; the host guard runs first
.venv\Scripts\python.exe -m db.load_chunks --target hosted --dry-run

# Apply migrations, then load, to the hosted database (the load TRUNCATEs it)
.venv\Scripts\python.exe -m db.migrate --target hosted
.venv\Scripts\python.exe -m db.load_chunks --target hosted --yes

# Sizes and index presence on the hosted copy
.venv\Scripts\python.exe -m db.check_db --target hosted
```
Expect `Target: hosted` printed first, then PASS lines including `idx_chunks_embedding_hnsw`. To see the planner's choice, run `EXPLAIN (ANALYZE) SELECT id FROM chunks ORDER BY embedding <=> (SELECT embedding FROM chunks LIMIT 1) LIMIT 5;` in `psql` and look for `Index Scan using idx_chunks_embedding_hnsw`. Run it twice and ignore the first timing.

## Problems we hit
1. **A prediction that turned out wrong.** `docs/PROGRESS.md` had planned incremental upsert by `content_hash` plus resume support for this step, reasoning that "~300 MB over a home uplink is not one clean COPY". It was: the whole load took **66.8 seconds** in a single transaction. The planned complexity was not needed. Incremental upsert is still worth building later for re-crawls, but 013c did not require it. Lesson: measure before building for a problem you have only assumed; run the simple thing first and let the number decide.
2. Nothing else broke. The guards were designed from the risks above before the first hosted run.

## What's next
Retrieval over this database comes next. Step 015 adds the trigram index for Nepali keyword search, which will add 50-100 MB and still fit comfortably inside 1 GB. Keep using the direct connection for index builds; the pooled one may suit the API's many short queries later.

## Check your understanding
1. Why does `check_target_host` run before any connection is opened, and why is having no undo acceptable for the hosted database?
2. The pooled endpoint raises no error when `rebuild_index()` runs. What goes wrong, and how does the project turn that silent problem into a loud one?
3. Why is a test, rather than just careful code, the right guard against leaking the password in an error message?

<details>
<summary>Answers</summary>

1. The check is cheap and the `TRUNCATE` is irreversible (Neon free keeps only 6 hours of history), so the safe order is cheapest check first. Hosted is a derived copy: local is the source of truth and the 162 MB embedding cache can rebuild it.
2. The transaction-mode pooler drops the session `SET`, so the index builds with the 64 MB default instead of 512 MB: slow, with no warning. The guard refuses any host containing `-pooler` and tells the operator to use the direct string.
3. A future edit might add the URL to a message without anyone noticing. The test (fake password `SUPERSECRETPW` must be absent from the message) fails the moment that happens.
</details>
