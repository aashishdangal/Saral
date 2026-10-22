# 018a – The first web endpoints: /health and /search

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this step adds `GET /health` and `GET /search` only. **`/ask` is not here.** It is step 018b, which also carries the remaining three items [016b](016b2-the-ask-cli.md) addressed to step 018. `/service` and `/office` were deferred on purpose (see "Scope decision").

## What we did
We built the first web-facing piece of Saral: a FastAPI app in `api/main.py` with two routes, plus the wire models in `api/models.py` and 25 offline tests in `tests/test_api.py`. It returns JSON only (CLAUDE.md: the backend renders nothing). It is deliberately thin: `api/` holds routes and models, and all retrieval logic stays in `rag/`. Two new config values went into `.env.example` (`API_DB_TARGET`, `API_CORS_ORIGINS`) and two notes into `api/README.md`. Full suite: **1929 passed, 1 skipped**; `ruff` clean apart from the old `BLE001` in `processing/extract_docs_run.py`.

## Why we did it
Pipeline position: ... -> retrieve -> answer -> **website API** -> frontend. Until now everything ran from a terminal. Step 019 (TypeScript types) and step 021 (the ask box) need something to call. We start with `/search` because it needs no LLM: it is retrieval alone, so it can be checked against what `rag.ask` already does.

## Scope decision (developer's call, 2026-10-22)
Step 018 originally named four endpoints: search, ask, service, office. It was split into 018a (`/search`) and 018b (`/ask`). **`/service` and `/office` are deferred** because they have no data to serve. `content/` holds only a README until step 020, and there is no structured office contact data anywhere in the corpus, only 16 office names derivable from `documents.office_name`. Building either now would mean inventing the shape of data that does not exist, and CLAUDE.md forbids inventing government facts. A deferred endpoint is cheaper than a wrong one.

## New concepts
- **FastAPI route.** A Python function tied to a URL and an HTTP method. `@app.get("/health")` above `def health()` means "when someone sends GET /health, run this and return the result as JSON".
- **Pydantic model (wire contract).** A class that declares the exact fields of a JSON body, for example `SearchHit` with `chunk_id: int`, `score: float`. FastAPI validates and documents responses from it.
- **HTTP status code.** A number in every response: 200 fine, 422 your request is malformed, 500 our bug, 503 temporarily unavailable. The frontend branches on it.
- **`BaseException` vs `Exception`.** Python exceptions form a tree. `BaseException` is the root. `Exception` is one branch under it, and nearly all ordinary errors (`ValueError`, `KeyError`) live there. `SystemExit` and `KeyboardInterrupt` sit on a *different* branch. So `except Exception:` does **not** catch `SystemExit`. Try it: `sys.exit("bye")` inside `try ... except Exception` never reaches the except; the program just exits.
- **CORS.** A browser rule: a page on `localhost:3000` may not read responses from a different origin unless the server says so. `API_CORS_ORIGINS` lists the allowed frontends.

## How it works
- `api/main.py` -> `search()`: validates `q`, `k`, `mode`, then calls `rag.ask.normalise_question`, `rag.search.check_k`, `rag.search.MODES`, `rag.ask.retrieve`, and `rag.ask.crawl_day` for the date. Nothing is reimplemented. Each hit becomes wire form in `_to_wire()`. The connection comes from `rag.search._connect`.
- `api/main.py` -> `health()`: two `COUNT` queries (documents, chunks) via `_count_rows()`. 200 with the counts, or 503 if the database cannot be reached.
- `api/main.py` -> `_unexpected()`: the catch-all handler. It logs only `type(exc).__name__`, never the message, because a message can carry the citizen's question or a database host.
- `api/models.py`: `SearchHit`, `SearchResponse`, `HealthResponse`, `ErrorResponse` (`{"detail": str}`).
- `API_DB_TARGET` picks the local or hosted database; the code uses `or "local"` so an empty `.env` line counts as unset.

## The headline lesson: `except Exception` is not a boundary
The handler already logged only the exception class name in six places. The reviewer still found two leaks.

**Leak 1: returning a message you did not write.** One branch sent `str(exc)` to the client as a 400 for a `ValueError` from `retrieve`. But `q`, `k` and `mode` are validated *before* `retrieve` runs, so a `ValueError` there is not the caller's fault. It comes from the embedder, numpy, the cache or a pgvector adapter, and its text is written by a library. That is how internal detail, or a secret, reaches a user. Fix: delete the branch; it falls to the generic 500.

**Leak 2: `SystemExit` walks past `except Exception`.** `db/migrate.py` calls `sys.exit(...)` in six places on the connection path: env var unset, the `.neon.tech` host check, the `-pooler` refusal, the local-versus-hosted mismatch, unknown target. Several messages contain the **host**. Those guards are good: CLAUDE.md requires the *direct* Neon connection, because PgBouncer in transaction mode drops session-level `SET`, and index builds would silently fall back to the 64 MB default `maintenance_work_mem`. But a guard written for a command line becomes a raw traceback when it fires inside a web request. Fix: catch `(Exception, SystemExit)` on every path that reaches the database (`health()` and `search()`).

Takeaway: a catch-all is only a boundary if you know what *can* come through it, and every message you return must be one your own code wrote.

## Status codes are a contract with the frontend
A database outage during `/search` first returned 500. It now returns **503**, matching `/health`. Reason: free hosting sleeps (CLAUDE.md), so step 021's ask box must tell "temporarily down, retry" from "this is broken". Details:
- The empty-corpus 503 carries a **different message** from the connectivity 503, so the two cannot be confused.
- The catch is deliberately narrow: `psycopg.OperationalError` only, never `psycopg.Error`. A test pins that a `ProgrammingError` still returns 500, so a real SQL bug can never be disguised as "temporarily unavailable".

## Pydantic models pin the contract
Step 019 will generate TypeScript types from this schema, and CLAUDE.md requires frontend types to change in the same commit as an endpoint. A test pins the **exact field set** of the response, so adding or dropping a field fails loudly instead of silently desynchronising the two sides. One wrinkle is documented, not hidden: the API has **two error body shapes**. Ours is `{"detail": "text"}`. FastAPI's own 422 (missing `q`, non-integer `k`) uses a *list of objects* for `detail`. Both are recorded in the endpoint's `responses=` metadata so 019 handles both.

## Verification method is part of the result
The planner's first live test used `curl` from Git Bash. The Devanagari query was mangled by the shell before the request left the machine; the API faithfully embedded the corrupted text and returned OCR-garbage chunks at score 0.52. It looked exactly like a retrieval bug. It was not: the same request sent from Python returned the right chunks at 0.76, with a byte-identical round trip. **When a result looks wrong, suspect the measuring instrument before the thing measured.** The project already has a note on Windows shells mangling Devanagari (see the Nepali terminal encoding memory note).

## Results
- Live against a real `uvicorn` and the real database: `/health` returned 200 with **8,426 documents / 30,451 chunks**; `/search` returned hits identical to `rag.ask` for the same Nepali question (**0.7649 / 0.7596 / 0.7497**).
- Review verdict: CHANGES NEEDED with two must-fixes (the two leaks), both fixed, then clean.

## Alternatives we didn't choose
- **Build all four endpoints:** two would have invented data shapes (scope decision).
- **Put retrieval logic in `api/`:** two copies would drift; the route would no longer match the CLI.
- **Echo the library's error text for "helpful" 400s:** leak 1.
- **Catch `psycopg.Error` for 503:** hides genuine SQL bugs.
- **Catch `BaseException`:** would also swallow `KeyboardInterrupt`; we name `SystemExit` exactly.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_api.py -q
ruff check api tests/test_api.py
python -c "import sys; exec('try:\n    sys.exit(\"guard fired\")\nexcept Exception:\n    print(\"caught by Exception\")\nexcept SystemExit as e:\n    print(\"only SystemExit sees:\", e)')"
python -m uvicorn api.main:app --port 8000
```
Expect `25 passed`, `All checks passed!`, and `only SystemExit sees: guard fired`. With uvicorn running (it needs the local database), open a second PowerShell window. Use Python rather than curl for non-English text:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
python -c "import httpx; print(httpx.get('http://127.0.0.1:8000/search', params={'q': 'passport fee', 'k': 3}).json()['hits'][0]['score'])"
```
Opening `http://127.0.0.1:8000/docs` in a browser shows the generated schema. (If `httpx` is not installed, `Invoke-RestMethod "http://127.0.0.1:8000/search?q=passport%20fee&k=3"` also works for ASCII queries.)

## Problems we hit
- The two leaks above (caught in review).
- The curl/Devanagari false alarm above.
- Starlette's `ServerErrorMiddleware` re-raises after the exception handler has already sent its response, so a real uvicorn still logs a full traceback for anything that reaches it. Removing the `SystemExit` escape removed the known trigger; the behaviour is recorded in `api/README.md`.

## Open items carried forward
- **No score floor on `/search`.** A corrupted or nonsense query returns five confident-looking hits with no sign anything is wrong (seen live during the curl accident). Not an 018a defect: [016c](016c-answer-quality.md) showed a similarity threshold cannot detect "no source" (the true negative scored 0.5476 against 0.5401 for an answerable question). But step 021 puts this in front of citizens and the endpoint now exposes it over HTTP.
- **Lone surrogate: resolved at the HTTP boundary.** The server decodes bad bytes to U+FFFD first, so a lone surrogate cannot arrive over HTTP. A test sends `%ED%A0%80` and pins that it is searched as U+FFFD, not a crash. `normalise_question`'s guard stays correct and is still needed for the CLI.
- **`/health` cost.** Two `COUNT` queries wake a Neon scale-to-zero database on every uptime ping. Revisit before the 023 deploy; a cheaper `SELECT 1` may be right.

## What's next
**018b** adds `/ask` and the remaining three 016b items. Then 019 (TypeScript types generated from this schema).

## Check your understanding
1. Why does `except Exception` not stop a `sys.exit()` inside `db/migrate.py` from escaping a request handler, and why is that a leak?
2. Why does a database outage return 503 and not 500, and why catch only `OperationalError`?
3. A `curl` search returns junk at score 0.52, but Python returns good hits at 0.76. Where do you look first?

<details>
<summary>Answers</summary>

1. `SystemExit` derives from `BaseException`, not `Exception`. The command-line guard messages can contain the database host, so it reaches the user as a raw traceback. Catch `(Exception, SystemExit)` and log only the class name.
2. The frontend must tell "temporarily down, retry" (503) from "broken" (500), since free hosting sleeps. Only `OperationalError` means connectivity; a wider catch would label a SQL bug as downtime.
3. At the measuring instrument: the shell mangled the Devanagari before it was sent. Re-send from Python and compare bytes.

**Reviewer's teaching point:** `except Exception` is not a boundary. `SystemExit` is a `BaseException`, so command-line guards escape it, and any message you return to a client must be one your own code wrote, never a library's `str(exc)`.
</details>
