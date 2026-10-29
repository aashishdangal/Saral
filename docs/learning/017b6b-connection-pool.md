# 017b-6b – A connection pool for the API

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29

## What we did
The API now keeps a small set of already-open database connections (a "connection pool") and lends one to each search request, instead of opening a new connection every time. We also removed the separate "is the table empty?" query from the normal search path. Result on hosted Neon: alias-mode `retrieve()` went from a median of 2,340 ms to 447 ms.

## Why we did it
[017b-6a](017b6a-one-round-trip.md) cut the cost of the *searching*. What remained was the cost of *connecting*. Opening a connection to Neon takes about 706 ms (TCP handshake, TLS encryption setup, password check: several round trips at about 125 ms each today), and `retrieve()` did that on every request. Together, 6a and 6b take hosted retrieval from about 2.4 s to about 0.45 s.

## New concepts
- **Connection pool:** a box of open connections that code borrows and returns. Like a library: opening the building (slow) happens once; each visitor just borrows a book. In Python: `with pool.connection() as conn:` borrows, and leaving the block returns it (it is not closed).
- **Pool in our process vs. Neon's `-pooler`:** CLAUDE.md forbids Neon's server-side `-pooler` endpoint (PgBouncer there drops session settings). Our pool lives inside the API process and talks to the *direct* connection string, so every setting we make sticks. Same word, different thing.
- **min/max size:** the pool keeps at least `min_size` connections open (1) and grows to `max_size` (4) when requests overlap.
- **`max_idle`:** idle connections *above* `min_size` are closed after this many seconds (240).
- **Lifespan:** FastAPI's hook for "run this at startup, and that at shutdown". We open the pool at startup and close it at shutdown.
- **Idempotent:** doing it twice has the same effect as once. A search is idempotent; submitting a report is not.
- **Scale-to-zero:** Neon's free tier suspends the database after 5 idle minutes, which kills open connections.

## How it works
- `rag/db_pool.py` → `make_pool(target)`: builds a `ConnectionPool` from the direct URL (via `get_target_url`, which also runs the host guard). Settings: min 1, max 4, `max_idle` 240 s, checkout timeout 10 s, connect timeout 15 s. It is created with `open=False`; the caller opens it.
- `configure_connection(conn)`: runs once per *new physical* connection. It sets `read_only = True` (Postgres itself rejects any write on the search path), registers pgvector, and commits so the pool gets the connection back idle.
- `api/main.py` → `lifespan`: opens the pool at startup, closes it at shutdown. If creating the pool fails, `_pool` stays `None` and the API falls back to the old per-request `_connect`, which still runs the host guard each time, so a refused host stays refused. The CLI and eval keep one-shot connections.
- `rag/ask.py` → `retrieve(..., pool=None)` and `answer_question(..., pool=None)`: with a pool they borrow a connection; without one they behave as before. Routes pass it using `_pool_kwargs()`.
- **Emptiness check folded in:** search first; only if there are zero hits do we check whether the table is empty (a non-empty table always returns k hits). One round trip fewer, same behaviour.
- `run_read_with_retry(pool, work)`: see the trap below.

### The trap: idle timeout does not save you
We chose not to health-check every borrowed connection, since that costs a round trip per request and defeats the point. But the pool's `max_idle` only trims connections *above* `min_size` (confirmed in psycopg_pool's source). So the one warm connection is never retired, and after Neon suspends it is dead, yet the pool does not know. The first request would fail.

The fix is `run_read_with_retry`: on `psycopg.OperationalError` it tries **once more**; the pool throws away the broken connection, so the second try gets a fresh one. Rules:
- Only for read-only work: `retrieve` and `/health`'s `_count_rows` (review added `/health`, since Render's health checks would hit the dead connection after every suspend).
- Never for `/report`'s write (not safe to repeat blindly).
- Never on `PoolTimeout` (database saturated or down): a second 10 s wait only doubles the delay.

General lesson: a client that reuses connections must treat a connection error as "get a fresh one and try again", and that is safe only for idempotent reads.

## Alternatives we didn't choose
- **Neon's `-pooler` endpoint:** forbidden (drops session settings such as `read_only`).
- **Health check on every checkout** (psycopg_pool offers a `check` option): costs a round trip per request.
- **Keep one global connection by hand:** no concurrency, no replacement of broken connections.
- **Retry everything:** would risk double writes.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
pip show psycopg-pool          # Version: 3.3.3
python -m pytest tests -k "pool" -q
```
Start the API and call `/search` twice; the second call should be much faster than a cold connection would allow:
```powershell
uvicorn api.main:app --port 8000
Measure-Command { Invoke-RestMethod "http://localhost:8000/search?q=passport" }
```
(Adjust the query parameter name if your route differs.)

## Problems we hit
- The `max_idle` trap above, found in review, which led to the retry and the `/health` retry.
- Not verified: behaviour after a real 5-minute Neon suspend, and the clean pool-shutdown log line (the agent could not stop its test servers). The first request after idle took 21.7 s on Neon waking up; the frontend's loading state covers that. A simulated dead socket recovered via the retry (2 checkouts).
- Measured: real HTTP `/search` against Neon median 434-494 ms, all 200; eval output byte-identical; no connection strings in logs. The known flaky `test_ask_cache_works_from_two_threads` failed in some runs.

## What's next
Two things this step could not verify, both worth watching: a real request after Neon's 5-minute scale-to-zero (it should succeed on the retry), and the pool's clean shutdown line in a server log. Beyond that, retrieval is no longer the slow part of an answer: `/ask` takes about 6 s and almost all of it is the Gemini call, so the next useful work is an answer-quality spot check on the alias-retrieved sources (016c judged answers built on vector retrieval), not more retrieval speed.

## Check your understanding
1. Why can `max_idle=240` not protect us from Neon's 5-minute suspend?
2. Why is it fine to retry `retrieve` after a connection error but not `/report`?
3. How is our pool different from Neon's `-pooler` endpoint, and why is only ours allowed?

<details>
<summary>Answers</summary>

1. It only closes connections above `min_size`; the single warm connection is never retired, so it can sit there dead after the suspend.
2. A search is idempotent (twice equals once). A report is a write; if the first attempt actually succeeded, a retry could store it twice.
3. Neon's pooler is a server-side PgBouncer that drops session settings. Ours is inside our own process on the direct connection, so settings like `read_only` persist.
</details>
