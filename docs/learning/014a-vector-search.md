# 014a – Vector search: ask a question, get the nearest chunks

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-20 · Committed straight to `main` (no issue, no PR)

## What we did
We built `rag/search.py`. Running `python -m rag.search "passport kasari banaune" --k 5` embeds the question with the same `bge-m3` model the documents used, asks Postgres for the k closest chunks, and prints each with everything a citation will need (office, title, source link, crawl date, OCR flag). There is no LLM, no keyword search and no API yet; those are steps 015, 016 and 018. 15 new tests were added; the full suite is 1,481 passed, 1 skipped. (PROGRESS.md's "1,447" is 013b's older figure, not a regression.)

Searched corpus: 8,701 documents / 36,644 chunks in the local Postgres, 0 NULL embeddings.

## Why we did it
Pipeline position: crawl, process, chunk ([012](012-chunking.md)), embed and load ([013b](013b-loading-postgres.md)), upload ([013c](013c-uploading-to-neon.md)), **retrieve (014a)**, answer, website. Until now the vectors were just sitting in a table. This is the first time anyone can ask them a question. It is deliberately the smallest possible retrieval: if answers are bad later, we want to know whether retrieval or the LLM is to blame, so retrieval must be testable on its own.

## New concepts
- **Query vector.** A question is turned into 1024 numbers by the same model that turned the documents into numbers. Nearby points mean similar meaning. Because a query vector is the *same kind of object* as a document vector, the model name and revision are pinned in `rag/embeddings.py`. Embed documents with one model and queries with another and the numbers live in different "maps": nothing errors, results are just quietly wrong.
- **No prefix on the query.** Documents were embedded as `"<title line>\n\n<text>"`. That prefix was a *title*, not an instruction to the model. The intuitive move, "add the same prefix everywhere", is wrong: a fake title on a question pulls it away from the body text it should match. The query goes in exactly as typed (`embed_query()`, with a test that checks the raw text reaches the backend).
- **Cosine distance and `<=>`.** Cosine distance compares the *direction* of two vectors (0 = same direction, larger = less alike). pgvector spells it `<=>`. We show `similarity = 1 - distance`, so higher is closer: 0.5401 is a closer match than 0.5338.
- **Operator class.** An index is built for one specific operator. Ours uses `halfvec_cosine_ops`, so only `<=>` can use it. Use `<->` (Euclidean distance) by mistake and Postgres does not complain; it silently reads all 36,644 rows one by one.
- **Reading an EXPLAIN plan.** `EXPLAIN` shows how Postgres *would* run a query without running it. `Seq Scan` means "read every row" (slow, grows with the table). `Index Scan` means "jump via the index". Ours says `Limit (cost=818.61..829.14 rows=5) -> Index Scan using idx_chunks_embedding_hnsw on chunks`, with `Order By: (embedding <=> '[...]'::halfvec)`. The cost numbers are the planner's own unit-less estimate, useful for comparing plans, not a time in seconds.
- **HNSW is approximate.** HNSW (the index type) walks a graph of vectors toward the query instead of checking every vector. That is fast, but it can miss a true neighbour. *Recall* is the fraction of the true top-k that it finds; below 100% means some are missed. `hnsw.ef_search` is how many candidates the walk keeps in mind: bigger is more accurate and slower. Its server default is 40, so asking for `LIMIT 100` would quietly return worse results than exist. The code sets `max(40, 2k)` per query. **Nobody has measured this corpus's recall yet; step 014b does.**
- **`SET LOCAL`.** A plain `SET` lasts for the whole connection. `SET LOCAL` lasts only until the current transaction ends, so it cannot leak into the next query when connections are reused (pooling). We verified it reverts to 40 afterwards.
- **Read-only connection.** `conn.read_only = True` makes Postgres itself reject `INSERT`, `UPDATE`, `DELETE`, `DROP`. Safety is a structural guarantee, not a habit every future query must remember.
- **halfvec.** The stored column is 16-bit floats; the query vector is 32-bit. The code wraps it in `HalfVector`, so the comparison happens in halfvec space. 013b verified this round trip loses almost nothing (worst cosine 1.000000).

## How it works
- `rag/search.py` -> `embed_query()`: builds a cache key from the text and reuses a stored vector only if the key is in `cache.cached_keys(model, revision)`. This check matters because `VectorCache.get()` ignores model and revision; a vector made by different weights is not comparable and must count as a miss. This is *content-addressed caching* (the key is derived from the content) with a model guard.
- Query vectors live in `data/embeddings/query_cache.sqlite`, separate from the document cache, which must keep meaning "one row per corpus chunk" (36,240 rows, 162 MB; verified untouched).
- `vector_search()`: validates k with `check_k` (k is placed into `SET LOCAL`, which cannot take bound parameters), opens a transaction, sets `hnsw.ef_search`, runs `SEARCH_SQL` (`ORDER BY embedding <=> %s LIMIT %s`) and returns `Hit` objects.
- `Hit`: a frozen dataclass carrying the fields step 016's citation rule needs.
- `_print_hit()`: labels each result by **office name, not URL host**. 19,014 of 36,644 chunks (52%) are served from one shared CDN host, `giwmscdnone.gov.np`, by several publishers, so the host would misattribute most of the corpus.
- `main()`: times four phases separately and prints them.
- `tests/test_search.py`: unit tests for the missing prefix, cache, model-mismatch miss, bad k and citation fields, plus two database tests. One runs `EXPLAIN` on the real SQL and asserts the plan contains `Index Scan using idx_chunks_embedding_hnsw`, so a wrong operator fails a test instead of relying on a person reading a plan once. The other checks that a chunk's own vector finds that chunk. It accepts ties at similarity ~1.0 rather than demanding strict rank 1, and that is the correct test, not a weakened one: chunks with identical embedded text share an identical vector, so two chunks genuinely tie for first.

## Alternatives we didn't choose
- **Exact search (no index).** Always correct, but reads every row. We keep it for 014b as the ground truth to measure HNSW against.
- **Same title prefix on queries.** Rejected, see above.
- **Label by URL host.** Misleading for over half the corpus.
- **Metadata or location filters now.** Deliberately left out (see the trap below).
- **One combined timing.** See Problems.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m rag.search "passport kasari banaune" --k 5
python -m rag.search "passport kasari banaune" --k 5   # second run uses the cache
python -m pytest tests/test_search.py -q
```
Expected: the top hit has similarity 0.5401, office राहदानी विभाग, title "राहदानी नियमावली, २०७७-१"; all top 5 are from that office, scores 0.5401 down to 0.5338. The first run's last line was `model load 8.58s | embed 0.09s | connect 0.09s | query 0.06s`; cached runs gave `model load 0.00s | embed 0.00s | connect 0.15s | query 0.02s`. Your timings will differ.

## Problems we hit
- **A timing label that lied.** The first version printed one number, "database 0.17s". Splitting it showed the query is 0.02 s and the rest was connection setup. 013b had measured the search at 59 ms, so the combined label made the same query look three times slower than it is. On the hosted database it matters more: connect is dominated by the ~78 ms round trip to Singapore while the indexed query is ~0.5 ms server-side, so one number would report a network cost as a database cost. **A measurement's label is part of the measurement.**
- **The reviewer's teaching point.** Approximate nearest-neighbour search is a recall/speed trade-off you control per query. Keep `hnsw.ef_search` at least k, and keep the query's distance operator in line with the index's operator class; the EXPLAIN test is what proves the match.

## Known gaps (honest list)
- **Retrieval quality is unjudged.** The top-5 scores cluster within 0.006 of each other and sit near 0.54, not 0.8. Romanized Nepali did reach the right office through `bge-m3` alone, which is what CLAUDE.md's "no transliterator" decision bet on. But whether the *right chunk* ranks first is untested: that is 014b's job, and also the argument for hybrid search in 015.
- No automated test for `--no-cache`; it was verified by hand (query-cache row count and mtime unchanged before and after).
- The exit-1 "chunks table is empty" branch has never been executed; testing it would mean truncating the database.
- `--target hosted` goes through the existing host guard but has never been run. Hosted search is not verified.
- **No metadata or location filters, on purpose. The post-filter trap, for step 028:** pgvector applies a `WHERE` clause *after* the HNSW scan has picked its candidates. With `WHERE province = 'X'` the index may return 40 candidates, 38 get thrown away, and you receive fewer than k rows, or Postgres falls back to a sequential scan. Do not assume filtered search "just works"; test it on this data. We did not build it now because nothing consumes it until step 028 (province-filtered retrieval), and 013c's lesson was not to build for an assumed difficulty.

## What's next
Step 014b: 10 hand-written smoke questions in `eval/`, including Romanized Nepali; a retrieval report; HNSW recall@5 measured against exact search; and a count of how often the top 5 collapses onto a single document.

## Check your understanding
1. Why is the query embedded without the title prefix the documents had?
2. Your query uses `<->` instead of `<=>`. What happens, and which test catches it?
3. Why must `hnsw.ef_search` be at least k?

<details>
<summary>Answers</summary>

1. The prefix was a title, not an instruction. A made-up title on a question moves its vector away from the body text it should match.
2. No error: Postgres cannot use the cosine index and sequentially scans all rows, only slower. `test_real_query_uses_the_hnsw_index` fails because the plan lacks `Index Scan using idx_chunks_embedding_hnsw`.
3. The index inspects at most ef_search candidates. If k is larger it cannot return k good results, so recall silently drops. The default of 40 is too small for `LIMIT 100`.
</details>
