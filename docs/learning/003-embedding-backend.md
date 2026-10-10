# 003 – Embedding backend on Windows/AMD (CPU baseline)

**Phase:** 1 · **Date:** 2026-10-10 · Committed straight to `main` (no issue, no PR — see `docs/PROGRESS.md`)

## What we did
We wrote the one place in Saral that turns text into vectors: `rag/embeddings.py`. It loads the `BAAI/bge-m3` model on the CPU and exposes a small interface, so a GPU backend can be added later without touching any caller. We then wrote `python -m rag.bench_embeddings`, which measures speed and runs seven PASS/FAIL correctness checks, and `tests/test_embeddings.py` (10 tests, no network, no model download). All seven checks pass. The AMD GPU was **not** used or tested; this step is the CPU baseline.

## Why we did it
The pipeline is crawl → process → **embed** → retrieve → answer → website. We cannot store anything searchable until some local backend can produce vectors, and CUDA (the usual GPU route) does not exist on this AMD machine. Like step 002, this is a de-risking step: find out now what embedding costs in time, memory and quality, before step 004 designs a database around it.

## New concepts
- **Embedding:** a function from text to a list of numbers. With `bge-m3` the list has 1024 numbers, so each text becomes a point in a 1024-dimensional space. The model is trained so that texts with similar *meaning* land near each other. Picture 2 dimensions: "passport" and "visa" close together, "football" far away. The real space has 1024 directions instead of 2, but the idea is the same. Searching later becomes "find the stored points nearest to the question's point".
- **Cosine similarity:** a way to measure "nearby" as the angle between two vectors. 1.0 means same direction, 0 means unrelated, -1 means opposite. `cosine()` in `rag/embeddings.py` implements the formula: dot product divided by the two lengths.
- **L2 normalization:** rescaling a vector to length 1 (`l2_norm()` returns the length). Once every vector has length 1, the lengths in the cosine formula are 1, so cosine equals a plain dot product, which is cheaper. We pass `normalize_embeddings=True` to get this. A precise point to avoid a common mistake: pgvector's cosine operator `<=>` does **not** need unit vectors; only the inner-product operator `<#>` does. We choose the operator deliberately in step 004. Also, CLAUDE.md requires storing vectors as `halfvec(1024)` (half-precision floats) to fit the 500 MB hosted database, so the tiny norm error we measured (1.46e-07) will not survive storage. That is expected, not a bug.
- **Multilingual model:** `bge-m3` was trained on many languages into one shared space, so the Nepali sentence "पासपोर्ट कसरी बनाउने?" and "How do I get a passport?" land near each other. An English question can therefore retrieve a Nepali document with **no translation step**. That is why the project chose it over an English-only model.
- **Relative vs absolute scores:** cosine values depend on the model. A score of 0.7 means something different in every model, so asserting "related pairs must score above 0.7" would be meaningless. Our checks only compare *related must beat unrelated*, and we report by how much (the **margin**).
- **Batch vs single embedding:** documents are embedded in batches (faster); a user's query is embedded one at a time. Batching pads short texts to the length of the longest, which could in principle nudge values. If documents and queries came out subtly different for the same text, search quality would degrade quietly with no error anywhere, which is nearly impossible to debug later. So we check it: batch vs single gives cosine 1.000000.
- **Lazy loading:** do the expensive work on first use, not at import. `import rag.embeddings` must not pull in torch and a 2 GB model, or every test and script would pay for it. The model loads inside `CpuBackend._load()` the first time `embed()` runs.
- **Hugging Face cache and `HF_HOME`:** the model is downloaded from Hugging Face (a model hosting site) into a cache folder. The `HF_HOME` environment variable says where. We want it off `C:`.

## How it works
- `rag/embeddings.py` → `EmbeddingBackend`: a `typing.Protocol` (same idea as in `rag/llm.py`, see [002](002-gemini-api-test.md)) requiring `name`, `dim`, `device`, `model_name` and `embed(texts, batch_size)`. `model_name` exists so we can later store it next to each vector and detect model mismatches.
- `CpuBackend`: uses `sentence-transformers` with `device="cpu"`. The model name is a constant (`MODEL_NAME`), deliberately **not** an env variable: an override would make it easy to embed documents with one model and queries with another, which silently ruins retrieval.
- `BACKENDS` + `get_backend()`: a dict of name → class, and a factory that reads `EMBEDDING_BACKEND` (default `cpu`). An unknown name raises an error listing the supported ones. Adding a GPU backend later is one class plus one dict entry.
- `_apply_hf_home()`: loads `.env`, makes a relative `HF_HOME` absolute (against the repo root, so it works from any folder), and does this **before** Hugging Face is imported, because `huggingface_hub` reads `HF_HOME` once at import time. Set it too late and it is silently ignored.
- `rag/bench_embeddings.py` → `main()`: a performance block, then seven checks (dimension, normalization, determinism, batch-vs-single, cross-lingual, Romanized vs unrelated, Romanized vs a competing service), printing margins and a `[WARN]` when one is thin (`margin_note()`).
- `tests/test_embeddings.py`: tests without the model. A fake class proves the Protocol is easy to satisfy. A **subprocess** starts a fresh Python, imports `rag.embeddings` and checks `torch` was not loaded (plus a positive control proving that check can fail). A fake `sentence_transformers` placed in `sys.modules` checks we pass `normalize_embeddings=True` and the batch size. One slow test runs the real model only if you set `SARAL_RUN_MODEL_TESTS=1`.
- `pyproject.toml` registers the `slow` marker; `requirements.txt` pins `torch` (CPU build) and `sentence-transformers`.

## Alternatives we didn't choose
- **GPU now (ROCm or DirectML):** support for this RDNA4 card on Windows is uncertain, and we would risk a day to save hours on a batch job. See below.
- **An English-only model plus translation:** adds a translation step, cost, and a new place for errors.
- **Calling `SentenceTransformer` directly everywhere:** a GPU swap would then mean editing every caller.
- **Model name from `.env`:** convenient, but dangerous, as explained above.

## Results
Correctness (all seven PASS): 1024 dimensions; normalized to within 1.46e-07; deterministic (cosine 1.000000); batch equals single (cosine 1.000000).

Cross-lingual, a Nepali sentence against its English translation versus unrelated text: related 0.800–0.935, unrelated 0.222–0.478. Margins were 48–76% of the related score. Strong.

Romanized Nepali, `"passport kasari banaune"`: versus unrelated topics the margin was 38%. Fine. Versus a **competing government service** (passport text 0.506, citizenship text 0.501) the margin was **0.005, about 1%**. That triggers `[WARN]`.

Performance, CPU only. Throughput varied with how busy the CPU was, so read these as ranges:

| Input | Speed |
|---|---|
| Short texts (~10 words) | 17–52 texts/sec |
| Realistic chunk, 317 tokens | 2.47 texts/sec (783 tokens/sec) |
| Larger chunk, 542 tokens | 1.20 texts/sec (648 tokens/sec) |
| A separate run at 168 words | 2.74 texts/sec |

A *token* is a small piece of text the model reads (roughly a word fragment). Short texts are fast but unrepresentative, so quoting "17 per second" alone would mislead; real chunks are the number that matters. Extrapolated: 20k chunks ≈ 2.3–4.7 h, 50k ≈ 5.6–11.6 h, 200k ≈ 22–46 h. Peak memory about 1.9–2.2 GB. Model load took 11–76 s depending on whether the OS had the file cached. The very first run took 8m42s, almost all of it the 2.2 GB download.

## The judgements behind the step
1. **CPU is good enough, so we are not chasing the GPU.** Embedding runs locally, offline, once per crawl. Phase 1 is roughly 20–50k chunks, which is a few hours unattended. Revisit before Phase 3 (753 local levels + 77 DAOs means 200k+ chunks, 22–46 hours), where CPU stops being reasonable. The interface exists so that swap is cheap. "Good enough" is a judgement about Phase 1 scale, not a claim that CPU is fast.
2. **The real cost is re-embedding, not embedding.** Changing chunk size or fixing a Preeti bug means re-embedding everything, hours each time, and steps 012–013 will iterate. The fix is incremental embedding keyed by content hash (only embed chunks whose text changed). That is worth far more than any GPU. Flag this for step 013.
3. **The thin-margin finding.** The first version of the Romanized check compared against weather and football. It passed comfortably, but it only proved "topic vs non-topic". Adding a competing *service* as a **hard negative** (a wrong answer that looks plausible) dropped the margin to 1%. The lesson is test design: a check is only as strong as its hardest negative, and a PASS can be literally true while giving a false impression. It is the same flaw as reporting "17 texts/sec" without saying the texts were about 15 tokens. Both were caught in review, and the benchmark now prints margins and warns when they are thin.
4. **What the thin margin means later.** Hybrid search (step 015) is not optional: keyword matching on the word "passport" rescues what the vector side cannot separate. A curated alias table for Romanized service names moves from "probably unnecessary" to "likely needed". Romanized queries that could match two services must be in the eval set (step 017). We still decided *against* a general transliterator; see the Decisions section of `docs/PROGRESS.md`.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
pytest tests\test_embeddings.py
ruff check .
python -m rag.bench_embeddings      # downloads ~2.2 GB on first run; takes minutes
$env:SARAL_RUN_MODEL_TESTS = "1"; pytest tests\test_embeddings.py -m slow
```
Expect **53 passing and 1 skipped** from the plain pytest run across the whole project (10 of those come from `tests/test_embeddings.py`: 9 pass, 1 skipped unless you set `SARAL_RUN_MODEL_TESTS=1`), and PASS lines for all seven checks from the benchmark (plus a `[WARN]` on the competing-service margin). Your speeds will differ from ours. Experiment: run the benchmark while something heavy is running and watch the throughput change.

## Problems we hit
- **Misleading first numbers:** throughput on very short texts looked great; realistic chunks are roughly 7–20x slower. Fixed by benchmarking real chunk lengths.
- **A check that was too easy:** described above; fixed with a hard negative and margin reporting.
- **Outstanding:** `.env.example` still needs an `HF_HOME=` line. The permission system blocked the subagent from adding it, so the developer needs to add it.

## Honest limitations
- Throughput was measured under varying CPU contention: a range, not a precise benchmark.
- The GPU was never tested.
- `_apply_hf_home` only works if nothing imported `huggingface_hub` earlier in the process. It warns when it can detect this, but a future FastAPI startup could still defeat it.
- A future ONNX or DirectML backend will give slightly different float values, so mixing backends between documents and queries is only approximately safe. Documents and queries must use the same model (a hard rule in CLAUDE.md), and ideally the same backend.

## What's next
Step 004: local PostgreSQL + pgvector and the documents/chunks schema. We can now produce vectors but have nowhere to put them. The schema is also what makes metadata filtering (province, document type) and hybrid search possible later. Two known blockers are recorded in `docs/PROGRESS.md`: pgvector is not installed and has no winget package, and the PostgreSQL superuser password is unresolved.

## Check your understanding
1. Why do we normalize vectors, and does pgvector's `<=>` operator require it?
2. Why would "related pairs must score above 0.7" be a bad test, and what do we assert instead?
3. The Romanized check passed with weather and football as negatives, but the margin fell to 1% against citizenship. What does that teach about tests, and what does it imply for step 015?

<details>
<summary>Answers</summary>

1. Unit-length vectors make cosine equal a plain dot product, which is cheaper. `<=>` does not require it; only the inner-product operator `<#>` does.
2. Scores are model-specific, so 0.7 has no stable meaning. We assert that related beats unrelated and look at the margin.
3. A test is only as strong as its hardest negative; easy negatives give a true but misleading PASS. It implies vector search alone cannot tell two similar services apart for Romanized queries, so keyword matching (hybrid search) is needed.
</details>
