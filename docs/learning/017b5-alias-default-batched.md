# 017b-5 – Alias mode becomes the API default, with batched query embedding

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29

## What we did
The API's `/search` and `/ask` now default to mode `"alias"` instead of `"vector"`. The website's ask page sends only `{question}`, so it now gets alias retrieval without any frontend change. To keep alias cheap, `retrieve()` no longer embeds each query variant one at a time: a new `embed_queries()` embeds all uncached variants in a single model call.

## Why we did it
[017b-3](017b3-max-score-fusion.md) showed alias mode finds the right source more often: hit@5 is 30/47 vs 24/47 for plain vector, and on Romanized questions 8/16 vs 3/16. [017b-4](017b4-romanized-transliteration-not-shipped.md) tried one more trick and did not ship it, so alias as it stands is the best retrieval we have. A better mode nobody uses is worth nothing, so real users should get it. But alias asks several variants per question, so we first checked the cost. Pipeline position: question -> **expand variants -> embed (batched)** -> retrieve -> answer.

## New concepts
- **Query variants (alias expansion).** One question becomes up to 3 texts (for example the original plus an alias-rewritten form). Each is embedded and searched; results are merged by max score.
- **Batching.** Sending several texts to the model in one call instead of one call each. Like posting three letters in one trip to the post office.
- **Fixed per-call overhead.** Every model call has a start-up cost no matter how short the input. For short queries that cost dominates, so 3 texts in one call cost about the same as 1.
- **Library default vs API default.** The same parameter can have different defaults at different layers. Ours differ on purpose (see below).

## How it works
- `api/models.py` (request model) and `api/main.py` -> `search()`: default `mode` changed to `"alias"`. Passing `mode=vector` still works.
- `rag/ask.py` -> `retrieve()`, `answer_question()`, and the CLI `--mode`: still default to `"vector"`, with comments marking the split. Reason: recorded eval baselines were measured with vector, and silently changing a library default would change what those numbers mean. The API is the product surface, so only it changes.
- `rag/search.py` -> `embed_queries(texts, backend=, cache=)`:
  1. Work out which texts are already in the query cache.
  2. Dedupe the misses with `dict.fromkeys` (keeps first-seen order, drops repeats).
  3. Call `backend.embed(missing)` once; check the count and the 1024 dimension.
  4. Write the new vectors with the cache's transactional `put_many`.
  5. Return vectors in the original input order. Cached variants never touch the model.

## Measured cost
Local CPU, over the 66 eval questions: mean 1.86 and max 3 variants per question; 37 of 66 get more than one.

| Method | Median | p90 |
|---|---|---|
| 1 query | 87 ms | 104 ms |
| all variants, ONE batch | 94 ms | 114 ms |
| one at a time | 172 ms | 263 ms |

So batched alias costs about 7 ms more than plain vector, against a 3-4 s Gemini call. Caveat: this is a proxy. The hosted query-embedding service does not exist yet (step 023).

## Alternatives we didn't choose
- **Keep embedding one at a time:** roughly doubles embedding time for no benefit.
- **Change the library default too:** would make old eval numbers incomparable. Callers who want alias pass it explicitly.
- **Frontend sends `mode`:** more code and a second place to get wrong; a server default is simpler.

## Safety checks
- Eval reports are byte-identical whether variants are embedded batched or singly (same vectors, same fusion).
- 66 questions with an empty cache each made exactly one embedding call (123 texts total).
- A model-gated test (`SARAL_RUN_MODEL_TESTS=1`) asserts batched vs single cosine >= 0.9999.
- An API test proves a `{question}`-only body reaches retrieval as alias.
- **Answer cache:** `answer_cache.cache_key` hashes the retrieved chunks in order (plus text), not the mode. A vector-mode answer is reused only if alias retrieves exactly the same chunks in the same order, and then it really is the same answer.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests -k "embed_queries or defaults" -q
$env:SARAL_RUN_MODEL_TESTS = "1"   # needs the bge-m3 model on disk; takes ~20 s
python -m pytest tests/test_search.py::test_real_model_batch_matches_single -m slow -q
Remove-Item Env:SARAL_RUN_MODEL_TESTS
```
The first command (17 tests) includes the three `embed_queries` tests (one call with only the uncached texts, a fully cached question needs no model, batched equals per-text) and the two API-default tests. `test_ask_defaults_to_alias_and_vector_still_accepted` posts exactly the `{"question": ...}` body the frontend sends and checks it reaches retrieval as `alias`. The second runs the real model and checks a batched vector matches the same text embedded alone.

## Problems we hit
None in the change. The tester's full run had two timing flakes that pass in isolation: `test_ask_cache_works_from_two_threads`, and (newly seen) `tests/test_crawler_resume.py::test_a_killed_crawl_leaves_a_job_that_a_resume_refuses` ("no snapshot appeared in time"). Suite on the coder's run: 2038 passed, 2 skipped.

## Not done
No answer-quality spot check under alias retrieval. 016c judged answers built on vector retrieval, so answers under alias are unverified by a human. Retrieval is better; answer quality is assumed, not measured.

## What's next
Step 023, the hosted embedding service. Requirement recorded: it must accept a batch of up to 3 texts in one request and return vectors in input order. Otherwise the saving is lost to network round trips.

## Check your understanding
1. Why did the API default change but not `retrieve()`'s?
2. Why does embedding 3 variants in one call cost about the same as 1?
3. Why is it safe that the answer cache key ignores the mode?

<details>
<summary>Answers</summary>

1. Eval baselines were recorded with vector; changing the library default would silently change their meaning. The API is what users hit, so it gets the better mode.
2. Fixed per-call overhead dominates for short inputs (94 ms vs 87 ms median), so extra texts add little.
3. The key hashes the retrieved chunks in order. If alias returns the same chunks in the same order, the answer is the same; otherwise the key differs.
</details>
