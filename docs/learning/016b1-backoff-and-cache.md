# 016b-1 – Quota backoff and the answer cache (and the test that hid a leak)

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Committed straight to `main`

> **Scope, up front:** this step is **entirely offline. Zero live Gemini calls.** It builds the two things that must exist *before* the first real call: a retry wrapper for rate-limit errors and a cache of served answers. The CLI and the real calls are 016b-2. Whether any of this behaves against the real API is unknown (see "Limits").

## What we did
We added `RetryingProvider` to `rag/llm.py`, a new file `rag/answer_cache.py` (`AnswerCache` and `cache_key()`), and 37 tests in `tests/test_llm_retry_and_cache.py`. CLAUDE.md states the requirement in one sentence: on a 429 / `RESOURCE_EXHAUSTED` error, retry with exponential backoff, then serve a cached answer if one exists, otherwise show a friendly "too many requests" message. It also says "cache answers to repeated questions". This step is the first two clauses plus the cache; the friendly message is 016b-2.

## Why we did it
Pipeline position: ... -> retrieve -> **answer (rate limits, repeat questions)** -> website. [016a-2](016a2-answer-contract.md) built the prompt, the JSON contract and the validator, and handed 016b a raw reply to feed to `decide_answer`. Free-tier Gemini has rate limits, so before we spend a single real call we need a plan for the day it says "no". Doing this first also means the first live run cannot hammer the API by accident.

## New concepts
- **Exponential backoff.** After a failure, wait, retry, and double the wait each time: 2 s, 4 s, 8 s. A rate-limited server needs time to recover; retrying instantly just adds load. Doubling gives it more room each round without waiting a long time at the start.
- **Jitter.** A small random shrink applied to each wait. If 100 clients were rejected at the same moment and all wait exactly 2 s, they all come back at the same instant and get rejected together again. Randomising the wait spreads them out. Here each delay is scaled by a random factor between 0.5 and 1.0.
- **Dependency injection.** Instead of the class calling `time.sleep` directly, it takes `sleep` as a constructor argument that *defaults* to `time.sleep`. Production passes nothing; a test passes a function that just records the number. The same for `rand`. Without this, testing backoff means either a test that really waits 14 seconds or no test at all.
- **The wrapper (decorator) pattern.** An object that has the same method as the thing it wraps, and adds behaviour around the call. `RetryingProvider.generate(prompt)` looks exactly like `GeminiProvider.generate(prompt)` to the caller, but retries inside.
- **Cache key.** The string we look an answer up by. Two requests with the same key are claimed to have the same right answer.
- **Exception chaining.** In Python, `raise X from exc` stores `exc` as `X.__cause__`, and an exception raised inside an `except` block gets the old one in `__context__` automatically. Tracebacks print the whole chain.

## How it works

### `rag/llm.py` -> `RetryingProvider`
- `LLMProvider` is a `Protocol`, meaning "anything with a `generate(prompt) -> LLMResponse` method". Because the wrapper is typed against that, it wraps *any* provider. CLAUDE.md requires that switching to Groq means adding one class, not rewriting callers; the retry rule is about rate limits, not about Gemini, so a future Groq class gets it for free.
- `delay_for(n)` = `min(30, 2 * 2**n)` times `1 - 0.5 * (1 - rand())`. With `rand` returning `1.0` (jitter off) the delays are exactly `2, 4, 8`.
- `generate()` tries up to `RETRY_MAX_ATTEMPTS = 4` times. 4 attempts means only **3 sleeps**, because there is no point sleeping after the last failure. About 14 s worst case: long enough to ride out a per-minute burst limit, short enough that a citizen is not staring at a spinner.
- **Retry only what retrying can fix.** Only `ErrorKind.QUOTA_EXHAUSTED` is retried. `INVALID_KEY`, `REGION_BLOCKED`, `MODEL_NOT_FOUND`, `MISSING_CONFIG` and `UNKNOWN` raise on the first call. Waiting cannot repair a rejected key, and re-sending it over and over is behaviour a provider may punish. A non-`LLMError` (a plain bug) passes through untouched.

### `rag/answer_cache.py` -> `cache_key()` and `AnswerCache`
`AnswerCache` is a one-table SQLite file under gitignored `data/cache/`, in WAL mode, same shape as the embedding cache. `get()` looks up by key; `put()` stores a *served* answer. It also records model, prompt version and timestamp so a later reader can judge how old an entry is.

## The cache key is the heart of the step
> **A cache key must contain everything that would change the right answer, and nothing else.**

Too little in the key and you serve a wrong answer. Too much and you miss for no reason and pay for a call you did not need. The key is a sha256 over JSON of:

`[normalised question, language, prompt_version, [[source_url, chunk_index, sha256(NFC(chunk text))], ...]]`

Each part exists because of a failure it prevents:

- **`prompt_version`.** Without it, after we fix the prompt, the cache keeps serving answers written by the old prompt, and the fix never reaches users.
- **The hash of each chunk's text.** Without it, a re-crawled page that changed *in place* keeps serving the old answer. **The first version got this wrong.** The brief said to key on `(source_url, chunk_index)`. That is right for *identity* (which chunk) and silent about *content* (what it says). The planner then rewrote a chunk's text, changing `वडा` to `जिल्ला` and adding `शुल्क रू. ५००`, and the cache still returned a HIT. For a product whose whole purpose is telling citizens what a service costs, serving a stale fee under a citation that looks current is the worst thing this cache could do. The fix is a content hash, like the embedding cache uses.
- **`(source_url, chunk_index)` and their order.** Identity plus position. Answers cite sources by number (`[1]`, `[2]`), so the same chunks in a different order are a different answer.
- **JSON encoding, not a delimiter join.** With `"a|b|c"`, a `|` inside a question or URL can make two different inputs produce the same string. JSON quotes and escapes every part, so that cannot happen.
- **The question is normalised** (NFC plus collapsed whitespace) so a double space or a decomposed Devanagari sequence is not a pointless miss. Case is *not* folded, because we cannot be sure it never matters, and a miss only costs one call.

### What is deliberately *out* of the key
This is not an oversight; each one was decided.
- **`chunk_id`.** `db/load_chunks.py` TRUNCATEs and reloads, which reassigns it. A `chunk_id`-keyed cache would miss after every reload for nothing. This is the identity-versus-surrogate distinction that step 017c-3 turned on: see [017c-3](017c3-loader-gap-check.md).
- **`crawl_date`.** Identical text means the answer is still grounded, so a re-crawl that changed nothing should not force a new call. The date shown to the user stays accurate because 016b-2 renders citations from the **live** hits, not from the cached row. The cache stores only the answer JSON.
- **`score`, `title`, `office_name`, `office_name_en`, `citation_urls`, `document_type`, `is_ocr`, `language`, `token_count`.** Metadata that does not change the right answer.

**A nice trick.** A test pins all of those as "ignored", and also asserts that the listed fields are *exactly* the fields of the `Hit` dataclass. So if someone adds a field to `Hit` later, the test fails until a human decides whether it belongs in the key or out. That turns "we forgot to think about this" into a failing test.

**Abstentions are not cached.** `put()` returns `False` and stores nothing when the decision is not served. An abstention is a failure we may fix with a better prompt or corpus; caching it would deny that question a fresh chance.

## The most important part: a vacuous test was hiding a real privacy leak
A test called `test_retry_error_message_has_no_prompt_or_key` asserted that the prompt did not appear in the final error message. It passed. But it **could not fail**: the message is a fixed string (`"Still rate-limited after N attempts."` plus static help text), so the prompt was never going to be in it. The assertion was true for a reason unrelated to the property being claimed. (A test that cannot fail is called *vacuous*.)

It was rewritten so it *could* fail: a **canary** (a distinctive fake question) is echoed back inside the provider's error text, and the test walks the **whole** `__cause__` / `__context__` chain looking for it. **The canary leaked.** `RetryingProvider` raised `from exc`, so `__cause__` held the provider's original error, canary included. In real life that error is the SDK's, and an API error often echoes the request. A traceback written to a log would have carried the user's question and the retrieved government chunks with it.

**Lesson: exception chaining is a data-leak path.** `raise X from exc` is normally good practice, because it keeps a debugging trail. But the trail carries whatever text the original exception held. The fix is in `RetryingProvider.generate`: the exhausted-quota `LLMError` is raised *outside* the `except` block and with no `from`, so it has no cause chain at all (both `__cause__` and `__context__` are `None`; the Try-it below prints them). The trade-off is explicit: we lose the debugging trail on that one error. That is acceptable, because "still 429 after 4 attempts" needs no further explanation, and leaking a citizen's question into a log does not.

**Five tests in this project have now passed without being able to fail:** 015b-2's sort key, 015c-1's empty TOML table, 016a-1's threshold surviving 0.5 to 0.3, 016a-2's `।` span, and this one. The shared shape: *the assertion was true for a reason unrelated to the property being claimed.* What makes this instance worse: the other four hid nothing. This one hid a live leak.

One more honest detail: the coder's **first attempt at proving the leak test red was botched.** `exc` had gone out of scope, so the "failures" were just a `NameError`, which proves nothing. The coder redid both mutations properly. Same lesson one level up: **a red test is only evidence if it is red for the reason you think.**

## Alternatives we didn't choose
- **Put retry inside `GeminiProvider`.** Then Groq would need its own copy.
- **Sleep for real in tests.** Slow, and you cannot see the exact sequence anyway.
- **Key on `chunk_id`.** Misses after every reload.
- **Key on `(source_url, chunk_index)` only.** The stale-fee bug above.
- **Add `crawl_date` to the key.** Forces a paid call after every no-change re-crawl.
- **Keep `from exc` for debuggability.** It leaks.
- **Cache abstentions.** Denies a fixable failure a second chance.

## Limits (not softened)
- **The leak is closed only for the exhausted-quota error.** A non-quota `LLMError` is re-raised as-is and keeps its own `__cause__` from `classify_error`, which is the raw SDK exception. The planner verified both: the canary is absent from the quota error's chain and traceback, and **still present** in a non-quota error's chain. **016b-2 and 018 must not log `LLMError` tracebacks without stripping the chain.**
- **`Retry-After` is ignored.** A 429 saying "retry in 40 s" still gets 2, 4, 8. Deliberate: parsing the hint means reading SDK exception shapes, which `classify_error`'s docstring avoids because they move between versions. And a *daily* quota will not clear in about 14 s, so the cache fallback and the friendly message are the real handling.
- **`ErrorKind.UNKNOWN` is not retried**, though its own help text says it covers network blips. An open question, left to CLAUDE.md's literal wording (it names only 429).
- **A lone surrogate crashes `cache_key`** with `UnicodeEncodeError`, and the SQLite insert too. That belongs at the input boundary, not inside the cache.
- **`sqlite3.connect` defaults to `check_same_thread=True`**, so one shared cache across FastAPI's threadpool will raise.
- **`cache.get()` returns the answer unvalidated.** 016b-2 should re-run `validate_grounding` against the live hits before serving it.
- **The cache stores the raw question text.** CLAUDE.md sanctions logging questions locally and the file is gitignored, but this must be revisited before any hosted deployment (Nepal's Individual Privacy Act, 2075).
- **Concurrent multi-process cache writes are untested.**
- **Nothing ran against the real API**, and `get_client` is not yet wrapped in `RetryingProvider`. Both are 016b-2.

## Results
37 tests in `tests/test_llm_retry_and_cache.py`; full suite **1802 passed, 1 skipped**; `ruff check` clean; 25 hand mutations; review verdict **APPROVE**, no must-fix items. The planner independently reproduced the delay sequence `[2, 4, 8]`, the five non-retried kinds, recovery mid-sequence, 4 attempts producing only 3 sleeps, non-`LLMError` pass-through, all seven cache-key cases, and both sides of the leak.

## Try it yourself
A `Hit` needs all its fields (see `rag/search.py`). This runs a provider that always says "quota", records the sleeps instead of waiting, shows the final error has no cause, then shows that changing only a chunk's text changes the key.

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -c @"
from datetime import date
from rag.llm import RetryingProvider, LLMError, ErrorKind
from rag.search import Hit
from rag.answer_cache import cache_key

class Always429:
    def generate(self, prompt):
        raise LLMError(ErrorKind.QUOTA_EXHAUSTED)

sleeps = []
p = RetryingProvider(Always429(), sleep=sleeps.append, rand=lambda: 1.0)
try:
    p.generate('hello')
except LLMError as e:
    print(e.kind.value, e.__cause__, e.__context__)
print(sleeps)

def hit(text):
    return Hit(chunk_id=1, score=0.0, text=text, source_url='https://example.invalid/a', citation_urls=None, crawl_date=date(2026,10,1), office_name='TODO_VERIFY', office_name_en=None, title='t', document_type=None, is_ocr=False, language='ne', chunk_index=0, token_count=None)

print(cache_key('q', 'ne', 'answer_v1', [hit('शुल्क रू. १००')]) == cache_key('q', 'ne', 'answer_v1', [hit('शुल्क रू. ५००')]))
"@
python -m pytest tests/test_llm_retry_and_cache.py -q
```

Expected: `QUOTA_EXHAUSTED None None`, then `[2.0, 4.0, 8.0]`, then `False` (different text, different key), then `37 passed`. To see the leak yourself, change `raise LLMError(...)` at the end of `RetryingProvider.generate` to add `from exc` (you will need to capture the exception) and run the cause-chain test.

> **If you save this as a `.ps1` rather than pasting it, the file must be UTF-8 *with* a BOM.** Windows PowerShell 5.1 reads a BOM-less script as the ANSI codepage, so the Devanagari literals (`शुल्क रू. १००`) reach Python already mangled and the snippet silently tests the wrong strings.

## Problems we hit
- The stale-fee cache hit (a key on identity only), found by the planner rewriting a chunk.
- The vacuous privacy test and the real leak behind it.
- The first mutation run that was just a `NameError`.

## What's next
**016b-2:** the CLI and the first real Gemini calls. It wraps `get_client` in `RetryingProvider`, falls back to the cache, re-validates a cached answer against live hits, renders citations from live hits, and must not log unstripped `LLMError` chains. **016c** then measures answer quality.

## Check your understanding
1. Why do we inject `sleep` and `rand` into `RetryingProvider`, and why does 4 attempts produce only 3 sleeps?
2. A chunk's text changes but its `source_url` and `chunk_index` do not. Why must the cache miss, and which key part makes it do so? Why is `crawl_date` left out?
3. Why could the original `test_retry_error_message_has_no_prompt_or_key` never fail, and what did the rewritten version reveal?

<details>
<summary>Answers</summary>

1. So a test can record the exact delay sequence (`[2, 4, 8]`, with jitter off) without waiting. There is no sleep after the final failed attempt, since nothing follows it: 3 waits sit between 4 attempts.
2. The old answer may quote a stale fee, and `(source_url, chunk_index)` is only identity. The per-chunk text hash makes the key change. `crawl_date` is left out because identical text means the answer is still grounded; citations show the live date from the current hits, not the cached row.
3. The message was a fixed string, so the prompt could never be in it; the assertion was true for an unrelated reason. With a canary echoed in the provider error and a full `__cause__` / `__context__` walk, it showed that `raise ... from exc` leaked the question and chunks through the cause chain. The fix raises with no `from`.
</details>

**Reviewer's teaching point:** a cache key must contain everything that would change the right answer, and nothing else. Tests have the same duty: an assertion has to be able to fail for the reason you claim, or it protects nothing.
