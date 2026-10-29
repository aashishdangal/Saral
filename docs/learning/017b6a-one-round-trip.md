# 017b-6a – One network round trip per search (pipelining)

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29

## What we did
Vector search against the hosted database now sends all its SQL statements together and waits for one reply, instead of one reply per statement. Alias mode (up to 3 searches per question) sends all its searches in one go. We also stopped re-running `register_vector` on every search, and raised `HNSW_EF_SEARCH` from 400 to 1000 after measuring recall on the hosted index.

## Why we did it
Once [017b-5](017b5-alias-default-batched.md) made alias mode the API default, each question could cost up to 3 searches. On hosted Neon one network round trip is about 125 ms today (it was 78 ms on 2026-10-20; it varies). The search itself takes a few ms. The old code did BEGIN, `SET LOCAL hnsw.ef_search`, the query and COMMIT as separate trips (about 516 ms per search), and alias ran its searches one after another. Network waiting, not computing, was the cost. (Opening a fresh connection, about 706 ms, is a separate problem for step 6b.)

## New concepts
- **Round trip:** a message to the server and its reply. Like mailing a letter and waiting for the answer; 125 ms each, no matter how small the letter.
- **Pipelining (psycopg `conn.pipeline()`):** send many statements back to back, then read all the replies. Like handing the waiter your whole order instead of one dish at a time. It only works if no statement needs an earlier statement's result.
- **`SET LOCAL` vs `set_config(name, value, true)`:** both change a setting until the transaction ends. `SET LOCAL` is a special command; `set_config` is an ordinary `SELECT`, which can ride in a pipeline. The `true` means "transaction-local".
- **`hnsw.ef_search`:** how many candidates the approximate index (HNSW, see [017b-1](017b1-hnsw-ef-search.md)) examines. Higher = better recall, slower.
- **`weakref.WeakSet`:** a set that tracks live objects by identity and forgets one when it is garbage-collected. We use it to remember "this connection is already set up" without keeping dead connections alive.

## How it works
All in `rag/search.py`:
- `vector_search_many(conn, vecs, k, exact=False)`: registers pgvector once, computes `ef`, then runs `with conn.transaction(): with conn.pipeline():` containing the `set_config('hnsw.ef_search', ...)` select and one query per vector. Results are read after the pipeline block syncs.
- `vector_search` is now a thin wrapper: `vector_search_many(conn, [vec], k)[0]`.
- `variant_search`: when there is no keyword leg (alias mode), all vector legs go through one `vector_search_many` call. The keyword/RRF path is deliberately unchanged for now.
- `set_exact_mode`: still the single helper the eval's EXPLAIN guard uses, now via `set_config(..., true)` too.
- `_VECTOR_REGISTERED` (a `WeakSet`): `register_vector` looks up type IDs on the server (extra round trips; a pipelined search measured about 1100 ms with it on every call). It now runs once per connection and is added to the set only after it succeeds.
- `HNSW_EF_SEARCH = 1000`, equal to pgvector's cap `HNSW_EF_SEARCH_MAX`. The `min(max(...), MAX)` clamp stays so lowering the constant later is still safe.

Nesting order matters: transaction outside, pipeline inside measured 256 ms; the reverse 343 ms.

## Alternatives we didn't choose
- **Keep `SET LOCAL`:** it cannot be sent as a bound statement in a pipeline, so it forces a separate wait.
- **Set `ef_search` once per connection:** would leak into other queries and break the "settings die with the transaction" safety.
- **Threads/async for parallel searches:** more complexity; one pipeline is simpler and uses one connection.
- **Keep ef 400:** locally it already equalled exact search (0.985 recall), but on the hosted index recall@5 was 0.961 and vector hit@5 23/47. At 1000 it is 1.000 (24/47 = exact). Lesson: recall depends on the particular index build, so tune on the index users actually hit.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests -q -k "search"
python -c "import rag.search as s; print(s.HNSW_EF_SEARCH, s.HNSW_EF_SEARCH_MAX)"
```
Expect the tests to pass and `1000 1000` printed. Then open `rag/search.py` and compare `vector_search_many` with the description above.

Timings (hosted, one reused connection, median of 20): single search 436 -> 346 ms; three searches 1299 ms serial -> 543 ms pipelined.

## Problems we hit
- `register_vector` per search was a hidden cost (~1100 ms pipelined) found only by measuring.
- Hosted runs sometimes died with "server closed the connection unexpectedly" (once inside `register_vector` on a fresh connection, so not caused by pipelining). Step 6b's connection pool must check connections and handle this.
- The committed `017-vector` / `017-alias` reports were regenerated because a few lower-ranked chunks moved at ef 1000; every metric stayed identical (vector 24/47; alias 30/47). Connection hygiene was checked: after 50 searches the connection is idle with ef_search back to 40, and after a forced error it still runs `SELECT 1`.

## What's next
Step 6b: stop opening a new connection per `retrieve()` call (~706 ms), with a pool that survives dropped connections.

## Check your understanding
1. Why can't `SET LOCAL` go in a pipeline but `set_config(..., true)` can?
2. Why is the weak set better than a plain set for tracking registered connections?
3. The search takes a few ms, yet it cost 500 ms. Why, and what did pipelining change?

<details>
<summary>Answers</summary>

1. Pipelining needs ordinary statements that can be sent without waiting; `set_config` is a normal `SELECT`, which fits, while `SET LOCAL` did not (it forced its own wait).
2. A plain set would keep closed connections alive forever (a leak); a weak set drops them when they are garbage-collected.
3. Each statement waited a ~125 ms round trip. Pipelining sends them all and waits once, so the cost is about one trip, not four.
</details>
