# 002 – Gemini API test request from Nepal

**Phase:** 1 · **Date:** 2026-10-10 · Committed straight to `main` (no issue, no PR — see `docs/PROGRESS.md`)

## What we did
We wrote the one place in Saral that talks to a large language model (LLM): `rag/llm.py`. We then wrote a small smoke test, `python -m rag.check_llm`, that sends two real requests to Google's Gemini API from this PC, one in English and one in Nepali, and prints PASS or FAIL. The result: the free tier **is reachable from Nepal**. The key works, there is no region block, and we hit no quota error. We also added 28 tests (38 in total now) that run without any network.

## Why we did it
The whole product ends with "retrieve some chunks, ask an LLM to write an answer from them". If Gemini were blocked in Nepal, or its Nepali were poor, we would need a different plan, and finding that out in step 16 would be expensive. So we de-risk it first with the smallest possible experiment. We also build the client properly now, because every later step (answer generation, caching, retries) will sit on top of it.

## New concepts
- **LLM API call:** your code sends text (a *prompt*) over HTTPS with an API key, and gets text back. Example: `client.generate("Reply with exactly: OK")` returns `"OK"`. You use quota per *token*, a chunk of text roughly three-quarters of a word in English, and usually more tokens per word in Nepali.
- **Provider-agnostic interface:** callers should not know which company's LLM is behind the curtain. In `rag/llm.py` this is a `typing.Protocol`, which is Python's way of saying "any class that has a `generate(prompt) -> LLMResponse` method counts as an LLM provider". It is a *structural* contract: `GeminiProvider` never has to inherit from anything. A dictionary `PROVIDERS = {"gemini": GeminiProvider}` plus the function `get_client()` picks the class named in `LLM_PROVIDER`. Adding Groq later is one new class plus one dict line, and no calling code changes. CLAUDE.md requires this so we can switch if Gemini's free-tier limits hurt.
- **Fail-fast config validation:** `LLMConfig.from_env()` checks all three variables (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`) immediately and raises one clear error naming what is missing. The alternative is discovering a missing model name halfway through a call, with a confusing message from deep inside a library.
- **Error classification (the main idea of this step):** see the next section.
- **Devanagari and UTF-8:** Devanagari, the script Nepali is written in, occupies the Unicode block U+0900 to U+097F. `has_devanagari()` checks whether any character falls in that range. Windows consoles often default to an old code page that prints Devanagari as garbage, so `check_llm` calls `sys.stdout.reconfigure(encoding="utf-8")` first.
- **Monkeypatching:** pytest's `monkeypatch` temporarily replaces something (a function, an env var) for one test, then restores it. We use it to stop tests reading your real `.env`.

## The main lesson: classify errors at an API boundary

"The call failed" can mean five unrelated things, and each needs a different fix:

| Kind | What it means | What you do |
|---|---|---|
| `INVALID_KEY` | Google rejected the key | check or recreate the key |
| `REGION_BLOCKED` | Google doesn't serve your location | other network, or other provider |
| `MODEL_NOT_FOUND` | typo or retired model in `LLM_MODEL` | fix the name |
| `QUOTA_EXHAUSTED` | too many requests | wait, retry, cache |
| `UNKNOWN` | network down, timeout, server error, anything unrecognised | read the raw detail |

(`MISSING_CONFIG` is a sixth kind, raised before any request is sent.)

Google reports all of these as HTTP errors carrying a **numeric code** (400, 401, 403, 404, 429), a **status word** (`RESOURCE_EXHAUSTED`, `FAILED_PRECONDITION`, ...) and a **message**. `classify_error()` in `rag/llm.py` decides in this order: code and status first, message text only as a fallback. Why not catch the SDK's exception classes? Because those class names and hierarchies change between library versions, whereas HTTP codes and Google's status strings are part of the API contract and stay put.

**Ordering matters.** Checks run top to bottom and the first match wins, so a vague early check can swallow a specific case. A real example from our tests: a quota error whose message says "Quota exceeded for this API key" contains the words "API key". If we tested "mentions key" before "code is 429", we would tell the user their key is broken when they have simply asked too often. That is why the numeric code is checked before any message wording, and why that exact case has its own test.

**`UNKNOWN` must stay honest.** If we do not recognise a failure, we say so and print the raw detail (with the key redacted). We do not pick the nearest-looking category. This is the project's core rule in miniature: a confident wrong diagnosis is worse than an admitted "I don't know", exactly as the assistant must be allowed to answer "I'm not sure" rather than guess.

## How it works
- `rag/llm.py` → `LLMConfig`: reads `.env` via `load_dotenv()`, validates, and its custom `__repr__` prints `api_key=<hidden>` so the key cannot leak into a log or traceback.
- `rag/llm.py` → `LLMResponse`: a plain data holder: text, model, token counts, latency in ms.
- `rag/llm.py` → `GeminiProvider.generate()`: calls the `google-genai` SDK, times it, and passes any exception through `classify_error()` to raise an `LLMError` carrying `.kind` and a human-readable `.fix`. The SDK is imported inside `__init__`, so code that only needs the error types does not pay the import cost.
- `rag/check_llm.py` → `main()`: prints config (the key only as `set (NN chars)`), makes the English call, then the Nepali call, requires non-empty text and Devanagari in the reply, and returns exit code 0 or 1. On failure it prints the kind, the fix, and the raw detail with the key replaced by `<hidden>`.
- `tests/test_llm.py`: 28 tests, no network. They use a fake exception class with `code`/`status`/`message` attributes, a fake client built from `SimpleNamespace`, and an autouse fixture that disables `load_dotenv`, so a developer's real `.env` can never change a result.

### Secret hygiene, in one place
The key lives only in the gitignored `.env`. It is never in the tracked `.env.example`, never printed (only its presence is), hidden in `__repr__`, and redacted from error detail. This is not theoretical: during this step the developer filled in the **tracked** `.env.example` instead of creating `.env`. The step-001 test `test_env_example_has_no_real_secrets` failed, and the mistake was caught before anything was staged or committed. That is the reason that test exists.

## Alternatives we didn't choose
- **Call the SDK directly everywhere:** shorter today, but swapping providers would mean editing every caller.
- **An abstract base class instead of `Protocol`:** works too, but forces inheritance; a Protocol is lighter and enough here.
- **Catch SDK exception classes (`except ClientError`):** breaks when the library renames or reshuffles them.
- **One generic `except` that prints "LLM failed":** exactly the unhelpful message this step exists to avoid.

## Try it yourself
Create `.env` (not `.env.example`!) from the template, fill in your own values, then:

```powershell
.venv\Scripts\Activate.ps1
python -m rag.check_llm
pytest tests\test_llm.py
ruff check .
```

Expected shape of the output (numbers vary):

```
provider: gemini
model:    <your LLM_MODEL>
api key:  set (NN chars)
[english] 3012 ms, prompt tokens=..., response tokens=...
[english] reply: OK
[nepali] 3600 ms, prompt tokens=..., response tokens=36
[nepali] reply: <a Nepali sentence in Devanagari>

VERDICT: PASS
```

Experiment: temporarily set `LLM_MODEL` to a nonsense name and rerun; you should see `MODEL_NOT_FOUND` with its fix line. Put it back afterwards.

## Results
- Gemini free tier is reachable from Nepal: no region block, no quota error. We made roughly a dozen requests and never hit a rate limit. **We did not measure the free-tier limits** (requests per minute or per day), and published figures change, so check AI Studio for current numbers rather than trusting any we might quote. Step 016 handles quota properly.
- Nepali quality looked good. Asked in Nepali why a citizenship certificate is needed, `gemini-flash-latest` replied:

  > आफ्नो राष्ट्रिय पहिचान प्रमाणित गर्न र राज्यबाट प्राप्त हुने सम्पूर्ण कानुनी अधिकार तथा सेवा-सुविधाहरू उपभोग गर्न नागरिकता प्रमाणपत्र चाहिन्छ।

  Fluent and idiomatic, not translated-sounding. Note this is the model's own general knowledge, which is exactly what the finished product must **not** rely on — from step 016 onward every answer comes only from retrieved sources. Here we are testing the pipe, not the answer.
- 38 tests pass, `ruff` is clean, live smoke test PASS.
- **Latency (real numbers):**

| Situation | Seconds |
|---|---|
| Very first calls on a cold network path | 72.8 and 79.4 (for a one-token reply!) |
| Same process, second call | 47.7 and 17.2 |
| Across later runs | 11.9, then 4.7 |
| Fully warm | 3.0 English, 3.6 Nepali (36 tokens) |

A one-token reply cannot take 72 seconds to *generate*. The cost is first-contact setup (DNS lookup, TLS handshake) on a slow route, which later calls reuse. Budget about 3 to 5 seconds when warm with Flash, and about 1 second with Flash-Lite. This matters later: step 021's ask box needs a real progress state rather than an optimistic spinner, and in step 023 free hosting sleeps when idle, so its cold starts stack on top of this.

## Which model, and why we pinned it

The numbers above were measured with `gemini-flash-latest`. Two things came out of testing alternatives.

**Choosing a smaller model does not save tokens.** On an identical 1,526-token Nepali prompt, Flash and Flash-Lite both consumed exactly 1,526 input tokens. Token count is a property of *your text*, not of the model. A smaller model changes speed and price-per-token; it cannot change how much text you send. The levers that actually reduce tokens are all on our side: how many retrieved chunks go into the prompt (the dominant cost in RAG), chunk size, system-prompt length, an output-token cap, and caching repeated questions.

**Flash-Lite is genuinely faster**, roughly 2.5 to 3 times, on the same prompt:

| Model | Latency (warm) |
|---|---|
| `gemini-flash-latest` | 2,565 and 3,332 ms |
| `gemini-flash-lite-latest` | 1,289 and 883 ms |
| `gemini-3.5-flash-lite` (what we pinned) | 1,598 English, 798 Nepali |

**We pinned an exact version instead of using `-latest`.** `LLM_MODEL` is now `gemini-3.5-flash-lite`, not an alias. An alias silently re-points as Google ships new models, and this project re-runs an eval set after any change to chunking, embeddings, retrieval, or prompts. A model changing underneath us is exactly that kind of change — except invisible in git and impossible to attribute when the score moves. Pinning makes an upgrade a deliberate act with an eval run attached.

The open question, deliberately left to step 017: the hard part of answer generation is not fluency but **discipline** — staying inside the retrieved sources, citing them, and saying "I'm not sure" when they are weak. Smaller models are generally worse at refusing. That is measurable on the eval set, so it will be measured rather than argued about. Flash-Lite is clearly the right choice for the cheap, high-volume, error-tolerant jobs coming up — classifying whether a crawled page is a service page or a news item (step 006), detecting the query language, rewriting Romanized Nepali — where a mistake costs nothing and gets caught downstream.

## Problems we hit
- **First live call: 401 UNAUTHENTICATED, classified as `UNKNOWN`.** Our classifier only knew the failures we had *guessed* in advance. We added 401 handling and three regression tests (a regression test pins a fixed bug so it cannot silently return). Lesson: a classifier is only as good as the failures you have actually seen, which is precisely why a live smoke test exists.
- **The same key worked minutes later, unchanged.** Most likely Google's key-activation delay. The `INVALID_KEY` fix text now says "if you just made it, wait and retry".
- **A wrong fact from the planner.** The coder was told an AI Studio key is "39 characters starting with `AIza`". That got baked into a user-facing hint before it was caught, and the developer's working key has a different shape. A confident, outdated detail in a diagnostic message sends the next person chasing a non-problem. That is the same class of harm as a wrong answer in the product, so the hint was removed.
- **Real key in `.env.example`:** described under secret hygiene above.

## Honest limitations
- "Nepali round trip" is a weak claim. We checked that Devanagari characters came back, not that the model understood the question or that nothing was corrupted. Real quality checking arrives with the eval set.
- Our tests prove the classifier handles the error shapes *we believe* Google sends, and that `GeminiProvider` handles the response shape we believe the SDK returns. Only the live run proves Google really does that. A fake can only agree with your assumptions.
- No retry, no caching, no fallback provider yet. These are deliberately deferred to step 016.

## What's next
Step 003: test a local embedding backend on Windows with the AMD RX 9070 XT (ROCm, DirectML, ONNX Runtime, or the CPU fallback). Embeddings are the next thing to de-risk because the pipeline cannot store anything searchable until some local backend can turn text into vectors with `bge-m3`, and CUDA is not available on this machine.

## Check your understanding
1. Why does `classify_error()` look at the HTTP code and status before the message text, and why is the 429 check placed before any "mentions API key" check?
2. Why does `UNKNOWN` exist instead of mapping unrecognised errors to the closest category?
3. Our tests all passed, yet the first live call still hit an unclassified error. What does this tell you about what fake-based tests can and cannot prove?

<details>
<summary>Answers</summary>

1. Codes and Google's status strings are part of the API contract, while message wording and SDK exception classes change. A quota message can contain the words "API key"; checking 429 first stops it being misreported as a bad key.
2. A confident wrong diagnosis sends the developer after the wrong fix. Admitting "unrecognised" and showing the raw detail is honest, the same principle as the assistant saying "I'm not sure".
3. Fake tests only confirm our own assumptions about what Google sends. They cannot reveal failures we never imagined; only a live smoke test against the real service can, and each surprise becomes a new regression test.
</details>
