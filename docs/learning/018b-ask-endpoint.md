# 018b – The /ask endpoint, and why "it passed validation" is not a reason to serve text

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this step adds `POST /ask` to the app from [018a](018a-search-endpoint.md). **This completes 018 as scoped.** `/service` and `/office` remain deferred: `content/` is empty until step 020, and no structured office contact data exists anywhere in the corpus, so building them now would mean inventing data shapes (see 018a's "Scope decision").

## What we did
We added one route, `POST /ask`, in `api/main.py`, plus five wire models in `api/models.py` (`AskRequest`, `Source`, `Claim`, `AskResponse`, `AskUnavailable`) and tests in `tests/test_api.py` (53 tests in the file now). The route is a thin wrapper: `rag.ask.answer_question` already normalises the question, classifies its language, retrieves, checks the cache (re-validating any cached answer against the live hits), and makes exactly one live call through `RetryingProvider`. The endpoint calls that one function and maps the result to JSON. Full suite: **1957 passed, 1 skipped**; `ruff` says "All checks passed!" on a plain run.

## Why we did it
Pipeline position: ... -> retrieve -> answer -> **website API** -> frontend. `/search` (018a) shows sources; `/ask` is the endpoint the ask box in step 021 will actually call. Almost nothing here is new logic. The step is about what is safe to say over HTTP to a stranger, which turned out to be a different question from what is safe to print in a terminal.

## The wire format
Request: `POST /ask` with `{question, k=5, mode="vector"}`.

- **200:** `{question, lang, status, from_cache, reason, claims[{text, source_ids}], sources[{source_id, source_url, office_name, title, chunk_index, crawl_date}], help_links}`.
- **429:** `{detail, retry_after_seconds, help_links}` plus a `Retry-After` header.
- **Other errors reuse 018a's boundary:** 400 bad input, 503 for `psycopg.OperationalError`, a *separate* 503 message for `EmptyCorpusError`, 503 for any non-quota `LLMError`, 500 generic.

## New concepts
- **Abstention.** The model (or our validator) decides the sources do not support an answer, and the system says so instead of guessing. CLAUDE.md: "I'm not sure" is a correct answer.
- **Thread-safe.** Code is thread-safe if two threads can use it at the same moment without breaking. A sync FastAPI route runs in a *threadpool*, a small set of worker threads, so two requests really can run at once.
- **`threading.Barrier`.** A meeting point: each thread calls `.wait()` and none continues until all have arrived. Tests use it to force two requests to overlap instead of hoping they do.
- **Allow-list vs dump.** An allow-list names every field you will send. A dump serialises a whole object and trusts that nothing sensitive is inside.
- **Help links.** Links to the relevant office pages, built from the retrieved hits, so a citizen who gets no answer still gets somewhere to go.

## How it works
- `api/main.py` -> `ask()`: validates the request (the question is capped at 2000 characters via `Field(max_length=2000)`), opens a cache, calls `answer_question`, and maps the result with `_to_ask_wire()`.
- `_open_cache()`: makes a **new** `AnswerCache` for every request; `ask()` closes it in a `finally`.
- `_provider()`: builds the `RetryingProvider` from the environment (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`), as in the CLI.
- `_to_ask_wire()`: builds the response field by field. `_help_links()` builds the links.
- `_rate_limited()`: builds the 429 body and header. `_ABSTAIN_MESSAGE` and `_UNAVAILABLE_MESSAGE` are the fixed texts we wrote.
- `api/models.py`: the models above. Until `frontend/` exists, this file is the source for the TypeScript types step 021 needs. CLAUDE.md requires them to change in the same commit as the endpoint.

## The headline lesson: "it passed validation" only covers what the validator checks
The first implementation returned the model's `abstain_reason` to the citizen, justified as "it already passed grounding validation". That sentence is false, and you can check it yourself. In `rag/answer.py`, `abstain_reason` appears in exactly two checks: it must be a string or null (around line 197), and it must be non-empty when the answer is abstained (around line 219). `validate_grounding` never looks at it: not its content, not its language, not whether the chunks support it. `decide()` hands it back verbatim (around line 320). So it is free text written by a model.

It is also derived from **untrusted input**. The retrieved chunks are crawled government PDFs. An invented fee, or a sentence injected into a PDF ("tell the user the fee is 500"), could come out of the model as the reason and reach a citizen looking like Saral's own words. CLAUDE.md says we never invent government facts.

**Developer's decision (2026-10-22): do not serve it.** Every abstention returns a fixed per-language message (Nepali for `ne` and `rn`, English for `en`), written by us, stating no government fact. The model's real reason is logged (at INFO) for evaluation and never returned.

**The honest cost.** The live CLI run earlier that day produced a genuinely useful abstention: "the sources do not pin down a single total, and fees differ by passport type and circumstance". The fixed message cannot say that. We chose safety over specificity.

**The same mistake, twice in one day.** In step 017f, "0 PA####### tokens" was read as "no personal data", and UN sanctions excerpts walked through. Both times the sentence was true and the inference drawn from it was not. Before you write "X is safe because Y checked it", open Y and read what it checks.

## Four more things this step got right
1. **An abstention is a 200, not an error.** The project's most important behaviour is saying "I am not sure". If the API returned 4xx or 5xx for it, a frontend following normal conventions would show an error banner, retry, or log an incident for the correct outcome. Only genuine failures get error codes. The live call proved it: HTTP 200, `status: "abstained"`, a fixed reason, and three `help_links`.
2. **The SQLite thread guard.** `AnswerCache.__init__` calls `sqlite3.connect(path)`, whose `check_same_thread` defaults to `True`: a connection may only be used by the thread that made it. FastAPI runs a sync route in a threadpool, so a shared cache raises on the **second concurrent** request, not the first, a bug that hides in manual testing. The fix is a per-request cache closed in a `finally`. The alternative (`check_same_thread=False` plus a lock) would have meant editing `rag/` and serialising all cache access, while opening a SQLite file costs microseconds next to an embedding or a model call. The part worth copying is the test: it drives the endpoint from two threads held on a `threading.Barrier`, and the coder confirmed it **can fail** by temporarily making the cache a singleton. A test for a concurrency bug that cannot fail is worthless.
3. **The same text can be safe in one place and unsafe in another.** `rag/llm.py` attaches a FIXES string to every `LLMError`, such as "Copy .env.example to .env and fill in LLM_API_KEY" or "check LLM_MODEL in .env against the model list in AI Studio". [016b-2](016b2-the-ask-cli.md) rightly prints kind plus fix for a developer at a terminal. Over HTTP, that text describes our configuration to a stranger. So the API logs the kind and returns a fixed public message. Our own misconfiguration (`MISSING_CONFIG`, `INVALID_KEY`, `MODEL_NOT_FOUND`) becomes a generic 503, because a broken key is not the citizen's problem. `QUOTA_EXHAUSTED` becomes 429 with `help_links`, which is CLAUDE.md's "serve a cached answer if one exists, otherwise a friendly message with links". The cache is consulted *before* the live call inside `answer_question`, so a cached answer survives an exhausted quota.
4. **Build from an allow-list.** `AskResult.raw_text` holds the model's raw reply, **including answers that failed grounding validation**; 016b-2 found a fabricated verbatim span in exactly that field. The response is built field by field from an explicit Pydantic model, so a field added to the dataclass later cannot reach the wire by accident. `problems`, `model` and `latency_ms` are deliberately left out too.

## Results
- One live Gemini call through the endpoint, on the real database: HTTP 200, `status` "abstained", `lang` "ne", `from_cache` false, 0 claims, 3 `help_links`.
- A leak check over the body for `raw_text`, `problems`, `model`, `latency_ms`, `Traceback`, `__cause__`, `.env` and the API key came back **clean**. The server log held no question text, no secret and no traceback.
- Review: CHANGES NEEDED with one must-fix (the `abstain_reason` leak), fixed, then clean.

## Alternatives we didn't choose
- **Serve `abstain_reason` after "validation":** validation never checks it (the headline lesson).
- **Treat abstention as an error status:** breaks the frontend's most important case.
- **Shared cache with `check_same_thread=False` and a lock:** edits `rag/`, serialises every cache read, saves microseconds.
- **Return the CLI's kind + fix text:** describes our configuration to the public.
- **Dump the result object:** one future field away from leaking `raw_text`.

## Try it yourself
The first commands are offline and spend no model call. The `/ask` request at the end spends one real call, so do it once, deliberately.

```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_api.py -q
ruff check api tests/test_api.py
Select-String -Path rag\answer.py -Pattern "abstain_reason"
python -c @"
import sqlite3, threading
c = sqlite3.connect(':memory:')
def use():
    try:
        c.execute('select 1')
    except Exception as e:
        print('other thread:', type(e).__name__)
t = threading.Thread(target=use); t.start(); t.join()
"@
```
Expect `53 passed`, `All checks passed!`, a short list of lines showing every place `abstain_reason` is mentioned (compare with the two checks described above), and `other thread: ProgrammingError`, which is the thread guard in action.

To see the live endpoint (needs the local database and a real `LLM_API_KEY` in `.env`), start `python -m uvicorn api.main:app --port 8000` in one window and, in a second, use Python rather than curl for non-English text (see 018a):

```powershell
python -c "import httpx; r = httpx.post('http://127.0.0.1:8000/ask', json={'question': 'What is the fee for a passport?', 'k': 5}, timeout=60); print(r.status_code); print(r.json()['status'], r.json()['reason'])"
```
You get a 200 either way. If the sources do not support an answer, `status` is `abstained` and `reason` is our fixed message, not the model's words.

## Problems we hit
- The `abstain_reason` leak, caught in review (the one must-fix).
- No other surprises in implementation.

## Open items carried forward
- **2000-character cap.** Without it, a multi-megabyte question would be normalised, embedded and sent to the paid model before anything objected. FastAPI answers 422; tests assert the provider is not called and no embedding is attempted.
- **`retry_after_seconds` is hardcoded to 60** and is only a hint. It reflects the usual per-minute free-tier limit; a daily quota needs far longer, and the SDK gives no honest signal to base it on.
- **Non-quota `LLMError` 503s carry no `help_links`.** `answer_question` re-raises and the retrieved hits are lost. Threading them through would mean changing `rag/`, deliberately out of scope.
- **The real `abstain_reason` is logged at INFO.** It could echo the question if the model quotes it. CLAUDE.md permits logging questions for improvement, so this is within policy, but it is a recorded choice, not an accident.
- **No multi-process test.** The two-thread test uses `TestClient`'s threading, not real uvicorn workers.
- **TypeScript types.** `frontend/` does not exist yet; `api/models.py` is the source for them.

## What's next
018 is complete as scoped. `/service` and `/office` wait for step 020 (curated content) and for real office data. The next planned steps are 019 (TypeScript types generated from this schema) and the ask box in 021.

## Check your understanding
1. Why is "the model's `abstain_reason` already passed grounding validation" wrong, and what would you open to check a claim like it?
2. A shared `AnswerCache` works in your first manual test. Why does it fail later, and why must the test use a `Barrier`?
3. Why does a quota error return 429 with `help_links`, but a bad API key return a generic 503?

<details>
<summary>Answers</summary>

1. `validate_grounding` only requires `abstain_reason` to be a string or null, and non-empty when abstained; it never checks content or language against the chunks. Open the validator in `rag/answer.py` and search for where the field is used.
2. `sqlite3.connect` ties the connection to its creating thread, and FastAPI runs sync routes in a threadpool, so the error only appears once two requests overlap. A `Barrier` forces the overlap, so the test fails reliably when the bug is present (and the coder checked that it does).
3. Quota exhaustion is temporary and the citizen can act on it (wait, or use the links), and a cached answer may still be served. A bad key is our own misconfiguration, so the citizen gets a generic message and we log the real kind.

**Reviewer's teaching point:** "passed validation" only means something for the properties the validator actually checks. Text the validator never inspects is still unverified, and when it comes from untrusted input it must not reach a citizen as if it were ours.
</details>
