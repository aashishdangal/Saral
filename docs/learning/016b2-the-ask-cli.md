# 016b-2 – The ask CLI, the first real Gemini calls, and the answer that quoted text that does not exist

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Committed straight to `main`

> **Scope, up front:** this is the first step that talks to a real model. The live figures below (4 answered, 17 abstained, latency) came from the **planner's** final `--delay 5` run and are stored in `eval/reports/016b-answers.jsonl`. The commands in "Try it yourself" are offline on purpose; none of them spends a call.

## What we did
We added `rag/ask.py` (`python -m rag.ask "<question>"`), `eval/run_answers.py` (runs the 21-question smoke set and writes `eval/reports/016b-answers.jsonl`), and 36 tests in `tests/test_ask.py`. The CLI runs the whole path once: normalise the question, `classify_query_language`, vector retrieval with k=5, `build_prompt`, **one** call through `RetryingProvider`, `decide_answer`, then print each claim with inline `[n]` markers and a Sources block giving every cited page's URL and crawl date. Full suite: **1838 passed, 1 skipped**.

## Why we did it
Pipeline position: ... -> retrieve -> **answer (the real thing, end to end)** -> website. [016a-2](016a2-answer-contract.md) built the prompt and the validator; [016b-1](016b1-backoff-and-cache.md) built retry and the cache. Until now no real model had ever seen our contract. This step joins the pieces and measures, for the first time, how often a real model passes it. [016c](#whats-next) will judge quality.

## The headline finding: a fluent answer, a real citation, a quote that does not exist
Live result: **4 of 21 answered** (q01, q04, q13, q14), **17 abstained**, 0 unavailable, 0 error. Of the 17 abstentions, **exactly one** (q06) was our validator rejecting the model (`span_not_in_cited`). The other 16 were the model choosing to abstain.

q06 is the one to study. The model returned an answer, set a `span` that it labelled a verbatim copy, and cited it to a real page on `ird.gov.np`. We then searched all **30,894 chunks** (whitespace-normalised on both sides):

- the full span occurs **0** times;
- even its first 40 characters occur **0** times;
- but its *fragments* do occur: `दरखास्त फारम पूर्ण रुपमा भरी` in 1 chunk, `कार्यालयहरुमा दरखास्त गर्न सकिन्छ` in 6.

So the model stitched a smooth, plausible sentence out of pieces of real text and presented the whole as a quotation. It failed the same way in all three live runs that day, so it is reproducible, not a fluke.

**Why this is exactly what RAG exists to stop.** RAG (retrieval-augmented generation) means: fetch real documents, then make the model answer from them, so the answer is *checkable*. The danger is not an answer that sounds wrong. It is an answer that sounds right, carries a real link, and is not in the page. A citizen sees a government domain and trusts it, then acts (travels, pays, files). "It sounds right and cites a real page" is not evidence; the only evidence is that the claimed words are in the cited text. Rule 4 from 016a-2 is a plain substring test, and it caught this. Without it, this answer would have been served as grounded fact.

**The false trail, recorded honestly.** The planner's first hypothesis was that the model had merely "tidied" the source's non-standard spelling `ब्यक्तिगत` into the standard `व्यक्तिगत`. Wrong: the fragments match with *either* spelling, so spelling was not what separated the span from the corpus. The ब/व variation is real (`ब्यक्तिगत` in 67 chunks, `व्यक्तिगत` in 971) and will matter when 016c tunes the span rule, but it did not cause this rejection.

A second near-miss in the method: the first corpus search used SQL `LIKE` on the raw text, while the span had been whitespace-normalised. Different line breaks and spaces can make `LIKE` say "not found" when the text is there (a false negative). The "0 occurrences" result only became trustworthy once **both** sides were normalised in Python. Lesson: before you conclude "this text does not exist", make sure your search and your needle were prepared the same way.

## Second finding: the contract catches invented numbers, not misassembled ones
q14's served answer said "$30 for 15 days, $50 for 30 days, and $125 for 90 days", grounded on a span from a visa fee table: `15 Days\n$30\nUSD\n30 Days\n$50\n90 Days\n$125`. That one is correct. But run `validate_grounding` directly on that span and the real cited chunk — `chunk_index` 1 of `https://immigration.gov.np/visa-information`, fetched from the local corpus:

| Claim | Verdict |
|---|---|
| $30 for 15 days, $50 for 30 days, $125 for 90 days (true) | accepted |
| $125 for 15 days, $50 for 30 days, $30 for 90 days (swapped) | **also accepted** |
| $30 for 90 days | **also accepted** |
| $47 for 15 days | rejected (`number_not_in_cited`) |

Why: rule 4 only proves the span is *present*; rule 5 only asks whether each number appears *somewhere* in a cited chunk. A table fragment contains every number, so rule 5 is satisfied by any shuffle. A fee table is the worst case: all the facts are pairings (duration with price), and the validator checks set membership, not pairing. This is a **limit of 016a-2's contract, not a bug introduced here**, and it is carried to 016c. Nothing in this step fixes it.

## New concepts
- **Order of operations as a safety property.** The model never returns URLs, only numbers (`source_ids`). Code turns each into a page with `hits[id - 1]`. So the *position* in one list is the citation. If anything between retrieval and rendering sorts, filters or dedupes that list, every citation silently points at the wrong page and nothing raises an error. Example: drop hit 2 and "[3]" now means a different page than the model meant. `AskResult.hits` carries a comment saying so, and `test_hits_list_is_the_same_object_everywhere` pins it. (`_office_links` dedupes URLs, but builds new text and never touches `hits`.)
- **A cached answer is only a claim.** `answer_question` re-judges any cached answer with `decide(...)` against the *live* hits every time. If that re-check fails, it counts as a **miss** and we ask the model; it is never served. Same for a corrupt cache row (`ValueError` is caught and treated as a miss). A model's output, even one we stored ourselves, is a claim until code re-checks it against current evidence.
- **The input boundary.** `normalise_question` validates once, up front, before anything is spent. A lone surrogate (a half of a Unicode pair, which Windows argv can produce from bad bytes) cannot be encoded as UTF-8; left alone it would crash `cache_key` and the sqlite insert *after* a paid call. It is refused first, with a message that never repeats the question.
- **Never format `__cause__`.** `main()` prints only `err.kind.value` and `err.fix` for an `LLMError`. A raw SDK error can echo the request, i.e. the citizen's question and the retrieved chunks (the leak found in 016b-1). The eval report likewise stores only the exception *type* and the `error_kind` enum.
- **Dependency injection** (again, see 016b-1): `answer_question(hits=, provider=, cache=)` and `main(..., sleep=)` let 36 tests run with no network, no database and no real wait.
- **Keyword legs off in `--mode alias`.** `retrieve` calls `variant_search(..., include_keyword=False)` because the keyword query is not yet proven to use its index (the keyword plan guard). So alias mode is vector legs only.

## How it works
- `rag/ask.py` -> `answer_question()`: the numbered steps in its body are the design. Zero hits abstains without any model call. One call, **no corrective retry** (developer's decision: measure the honest one-call pass rate first, so 4/21 is that number). Only *served* answers are cached.
- `rag/ask.py` -> `render()`: markers `[n]` are added by code from validated ids; `cited_sources()` lists each cited page once, ascending. An abstention still prints "Pages that may help" so the citizen has somewhere to go (CLAUDE.md). Exit codes: 0 answered or abstained (abstaining is correct behaviour), 1 error, 3 unavailable.
- `rag/ask.py` -> `crawl_day()`: the database returns a datetime, whose `isoformat()` prints a microsecond stamp; we print `YYYY-MM-DD`.
- `eval/run_answers.py` -> `run_one()`, `ThrottledProvider`, `summarise()`. A failed validation also writes `rejected_raw` (the model's reply about *public* chunks and *public* eval questions) so we can do the q06 diagnosis; the comment forbids copying that idea to a citizen's question in 018.

## Alternatives we didn't choose
- **A corrective retry** ("your span was wrong, try again"): costs quota and hides the true pass rate; deferred until 4/21 is known.
- **Serve the cache without re-checking:** one bad row becomes a wrong answer under a real link.
- **Let the model write URLs:** mangled links (016a-2).
- **Print the full exception for debugging:** leaks the question.

## Operational facts
- `.env`'s `LLM_MODEL` was `gemini-flash-latest`: 503 "high demand" on 4 of 5 probes, 46 s mean latency. `gemini-flash-lite-latest` answered 5 of 5 at 722 ms. The name was changed in `.env` only (never committed; CLAUDE.md keeps it there). `gemini-2.5-flash` and `gemini-2.5-flash-lite` return MODEL_NOT_FOUND on this key. Live latency on flash-lite: min 1183 ms, median 1493 ms, max 2134 ms (n=18).
- The unthrottled run sent 18 calls in about 40 s, above the free tier's ~15 requests per minute. q20 came back `unavailable` after exhausting its retries, and q21 came back `error` with kind `UNKNOWN`: a 503, which `RetryingProvider` deliberately does not retry. Hence `--delay` (`ThrottledProvider` waits before each *live* call, not before cache hits). Whether `UNKNOWN`/503 should be retried is now an open question **with evidence**, carried to the developer: a transient 503 is as waitable as a 429, and here it cost the gate question a measurement.

## What the numbers say
- **Gate passed: q21 abstained.** q21 is the true-negative (a water-tap connection, absent from the federal corpus; see 016a-2) that all of 016 had to prove "I am not sure" on.
- Language classification: **21/21** correct live (10 ne, 5 rn, 6 en), 0 mismatches.
- The 16 model-chosen abstentions split: **4** are partial-coverage refusals (q03, q05, q07, q17: relevant material found, but the sources did not cover the whole procedure, which is the prompt's rule 3) and **12** say the sources do not cover the question at all (q02, q08, q09, q10, q11, q12, q15, q16, q18, q19, q20, q21).

## Try it yourself
All offline; none spends a model call. Run from the repo root. (The `Hit` fields are listed in `rag/search.py`.)

```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_ask.py -q
ruff check rag eval tests/test_ask.py
python -m rag.ask --help
python -m eval.run_answers --dry-run --limit 2
```

Expected: `36 passed`; `All checks passed!`; the usage text with `--k`, `--mode {vector,alias}`, `--target`, `--no-cache`, `--json`; and two lines like `q01: 5 hits, prompt 13352 chars (no call made)` (the dry run needs the local database). Plain `ruff check` on the whole repo currently reports one `BLE001` in `processing/extract_docs_run.py`, a file this step did not touch.

To reproduce the second finding without any model or database, paste this. It stands a fee table in for the real chunk; the planner ran the same four claims against the genuine `immigration.gov.np/visa-information` chunk and got the same four verdicts, so the table above is not an artefact of the stand-in:

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -c @"
from datetime import date
from rag.search import Hit
from rag.answer import validate_grounding

table = '15 Days\n`$30\nUSD\n30 Days\n`$50\n90 Days\n`$125'
h = Hit(chunk_id=1, score=0.0, text=table, source_url='https://example.invalid/fees', citation_urls=None, crawl_date=date(2026,10,1), office_name='TODO_VERIFY', office_name_en=None, title='t', document_type=None, is_ocr=False, language='en', chunk_index=0, token_count=None)
def check(text):
    ans = {'abstained': False, 'language': 'en', 'abstain_reason': None, 'claims': [{'text': text, 'source_ids': [1], 'span': table}]}
    return [p.rule for p in validate_grounding(ans, [h], 'en')]
print(check('`$125 for 15 days, `$50 for 30 days, `$30 for 90 days'))
print(check('`$47 for 15 days'))
"@
```

Expected: `[]` (the swapped fees are accepted) then `['number_not_in_cited']`. (In a PowerShell here-string a `$` needs the backtick shown, otherwise it is read as a variable. Verified by running this exact snippet from a .ps1 file in PowerShell.) To see the live results, open `eval/reports/016b-answers.jsonl`; q06's row carries `problem_codes` and `rejected_raw`.

## Problems we hit
- Model overload on `gemini-flash-latest` (switched in `.env`).
- Free-tier rate limit hit by the unthrottled run (added `--delay`).
- The q06 false trail and the `LIKE` false-negative risk (above).

## What's next
**016c** measures answer quality and owns three things: (a) the misassembled-number hole, (b) whether prompt rule 3's no-partial-answers stance is too strict, given 4 of the 17 abstentions were partial-coverage refusals, and (c) the span floor and the ब/व normalisation question.

## Check your understanding
1. The model cites `[3]`. Why would sorting or deduping `hits` after retrieval produce a wrong citation with no error?
2. q06's answer cited a real page and read fluently. What single check rejected it, and why is "real citation" not enough?
3. Why does the validator accept "$125 for 15 days" from a fee table, and is that a bug in this step?

<details>
<summary>Answers</summary>

1. The model returns only a number; code resolves it as `hits[id - 1]`. Change the list and the number points at a different page, and nothing fails because every index is still valid.
2. Rule 4's substring test: the span occurs 0 times in all 30,894 chunks (only fragments do). A link proves the page exists, not that it says the claim.
3. The span is the whole table, so every number is "in a cited chunk" (rule 5) and rule 4 only proves the span is present; pairing of duration to price is never checked. It is a limit of the 016a-2 contract, carried to 016c.
</details>

**Reviewer's teaching point:** the safety of this step lives in the order of operations and in the retrieved list never changing. A model's output, even a cached one, is only a claim until code re-checks it against the current evidence.
