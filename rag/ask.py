r"""Ask a question end to end (step 016b-2): retrieve -> prompt -> ONE model call -> validate -> cite.

    python -m rag.ask "राहदानी बनाउन के के कागजात चाहिन्छ?"

This module only orchestrates. Retrieval is rag.search, the prompt and the grounding policy are
rag.answer, the model is rag.llm, repeats are rag.answer_cache. The one thing decided here is the
ORDER of those steps, because the order carries the safety properties (see answer_question).
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from rag.aliases import expand_query
from rag.answer import (
    PROMPT_VERSION,
    Decision,
    build_prompt,
    build_repair_prompt,
    decide,
    decide_answer,
)
from rag.answer_cache import AnswerCache
from rag.db_pool import run_read_with_retry
from rag.embed_run import VectorCache
from rag.language import QueryLanguage, classify_query_language
from rag.llm import (
    ErrorKind,
    LLMError,
    LLMProvider,
    RetryingProvider,
    get_client,
    temperature_from_env,
)
from rag.search import (
    QUERY_CACHE_PATH,
    Hit,
    _connect,
    _needs_backend,
    check_k,
    chunks_table_is_empty,
    embed_queries,
    variant_search,
    vector_search,
)

MODES = ("vector", "alias")
STATUSES = ("answered", "abstained", "unavailable")

# Exit codes. Abstaining is correct behaviour (CLAUDE.md: "I'm not sure" is an answer), so it is 0.
EXIT_OK, EXIT_ERROR, EXIT_UNAVAILABLE = 0, 1, 3

# Shown when the quota is gone. Nepali for both ne and rn: per the 2026-10-21 decision Romanized
# Nepali users are answered in Devanagari.
_UNAVAILABLE_MESSAGE = {
    QueryLanguage.NE: "धेरै अनुरोध आएकाले अहिले उत्तर दिन सकिएन। कृपया केही समयपछि फेरि प्रयास गर्नुहोस्।",
    QueryLanguage.RN: "धेरै अनुरोध आएकाले अहिले उत्तर दिन सकिएन। कृपया केही समयपछि फेरि प्रयास गर्नुहोस्।",
    QueryLanguage.EN: "Too many requests right now. Please try again shortly.",
}


class EmptyCorpusError(RuntimeError):
    """The chunks table has no rows, so there is nothing to retrieve from."""


@dataclass(frozen=True)
class AskResult:
    question: str  # the NORMALISED question (what the cache key and the prompt saw)
    lang: QueryLanguage
    # ORDER IS IDENTITY: the model's source_ids index into this as hits[id - 1]. Nothing after
    # retrieval may sort, dedupe, filter or re-rank it.
    hits: list[Hit]
    decision: Decision
    status: str  # one of STATUSES
    from_cache: bool
    model: str  # "" when no model was called
    # Sum of the model calls' own time (first + repair); backoff sleeps between retries are NOT
    # included. None when no model was called.
    latency_ms: int | None
    # The model's raw reply, set whenever a live call was made (None for a cache hit, a retrieval
    # abstention or "unavailable"). For the EVAL report only, to diagnose validation failures.
    # render() never shows it: a rejected answer must not reach a citizen.
    raw_text: str | None = None
    # 017l repair loop. attempts is 2 when a repair call was made; first_problem_codes and
    # first_raw_text describe attempt 1 and are empty/None when no repair happened. Like raw_text
    # they are for the eval and for debugging only and never reach the API response.
    attempts: int = 1
    first_problem_codes: list[str] = field(default_factory=list)
    first_raw_text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe view. Chunk text is left out on purpose: it is bulky and already public at
        source_url; the cited sources carry what a reader needs to find it."""
        return {
            "question": self.question,
            "lang": self.lang.value,
            "status": self.status,
            "from_cache": self.from_cache,
            "model": self.model,
            "latency_ms": self.latency_ms,
            "reason": self.decision.reason,
            "problems": [{"rule": p.rule, "detail": p.detail} for p in self.decision.problems],
            "answer": self.decision.answer,
            "sources": [source_dict(i, h) for i, h in cited_sources(self)],
            "hits": [source_dict(i, h) for i, h in enumerate(self.hits, start=1)],
        }


# ---------------------------------------------------------------- input boundary


def normalise_question(q: str) -> str:
    """The first thing that touches the text. Everything downstream may assume the result is
    non-empty, NFC, trimmed and encodable as UTF-8."""
    if not isinstance(q, str):
        raise ValueError("the question must be text")  # noqa: TRY004 - callers catch ValueError
    try:
        # A lone surrogate (e.g. "\ud800", which Windows argv can produce from bad bytes)
        # cannot become UTF-8. Left alone it crashes cache_key and the sqlite insert deep inside,
        # after a paid model call, so refuse it here, before anything is spent.
        q.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(
            "the question contains a character that cannot be encoded as UTF-8 "
            "(a lone surrogate); please retype it"
        ) from None
    cleaned = unicodedata.normalize("NFC", q).strip()
    if not cleaned:
        raise ValueError("the question is empty")
    return cleaned


# ---------------------------------------------------------------- retrieval


# NOTE: the API defaults to "alias" (017b-5: hit@5 30/47 vs 24/47); the library default stays
# "vector" so the eval baselines and the CLI keep their recorded meaning.
def retrieve(question: str, *, k: int = 5, mode: str = "vector", target: str = "local",
             exact: bool = False, pool=None) -> list[Hit]:
    """Embed through the query-vector cache, then search. The returned order is final.

    pool: an optional rag.db_pool pool (the API passes one). None keeps the per-call _connect.

    exact=True forces exact (non-index) vector search; only the eval uses it, to check a
    result against HNSW artefacts."""
    check_k(k)
    if mode not in MODES:
        raise ValueError(f"mode must be one of {list(MODES)}, got {mode!r}")
    # Element 0 of expand_query is always the original question, so the vector mode and the
    # alias mode share one embedding path and differ only in how many texts they embed.
    texts = expand_query(question) if mode == "alias" else [question]

    cache = VectorCache(QUERY_CACHE_PATH)
    try:
        backend = None
        # Loading bge-m3 takes tens of seconds; only do it when some text is not cached.
        if any(_needs_backend(t, cache) for t in texts):
            from rag.embeddings import get_backend

            backend = get_backend()
        # Keyed by variant index, which is what variant_search expects.
        # One batched model call for all uncached variants (faster than one at a time).
        vecs = dict(enumerate(embed_queries(texts, backend=backend, cache=cache)))
    finally:
        cache.close()

    def search_on(conn) -> list[Hit]:
        if mode == "vector":
            hits = vector_search(conn, vecs[0], k, exact=exact)
        else:
            # include_keyword=False: the keyword legs are blocked by the keyword plan guard (the
            # keyword query is not yet proven to use its index), so alias mode is vector legs only.
            fused = variant_search(conn, question, k, vecs=vecs, include_keyword=False,
                                   variants=texts, exact=exact)
            hits = [f.hit for f in fused]
        # Search first: a non-empty table always returns k hits, so emptiness only needs checking
        # when nothing came back (saves one round trip, ~125 ms hosted, on every request).
        if not hits and chunks_table_is_empty(conn):
            raise EmptyCorpusError("the chunks table is empty; nothing to search")
        return hits

    if pool is None:  # CLI and eval: one read-only connection per call, exactly as before
        with _connect(target) as conn:  # the URL is never printed
            return search_on(conn)

    # API path: retry-once-on-dropped-connection lives in run_read_with_retry (read-only only).
    return run_read_with_retry(pool, search_on)


# ---------------------------------------------------------------- the pipeline


def _abstain(question, lang, hits, reason, *, status="abstained", problems=(), model="", latency_ms=None):
    return AskResult(
        question, lang, hits, Decision(False, None, reason, list(problems)),
        status, False, model, latency_ms,
    )


def answer_question(
    question: str,
    *,
    k: int = 5,
    # API defaults to "alias" (017b-5: hit@5 30/47 vs 24/47); the library stays "vector" so
    # eval baselines and the CLI keep their recorded meaning.
    mode: str = "vector",
    target: str = "local",
    hits: list[Hit] | None = None,
    provider: LLMProvider | None = None,
    cache: AnswerCache | None = None,
    pool=None,
    prompt_version: str = PROMPT_VERSION,
) -> AskResult:
    """Run the whole pipeline once. `hits`, `provider` and `cache` can be injected so tests
    never touch the database or the network.

    prompt_version selects the prompt file (eval only; the API keeps the default)."""
    if cache is not None and getattr(cache, "prompt_version", prompt_version) != prompt_version:
        # The cache key includes its own version; a mismatch would silently serve (or store)
        # answers under the wrong prompt, which would corrupt a prompt comparison.
        raise ValueError("the answer cache was built for a different prompt version")
    question = normalise_question(question)  # 1. before anything else sees the text
    lang = classify_query_language(question)  # 2. decided by code, never by the model

    if hits is None:  # 3.
        # pool is passed only when there is one, so callers/tests with the old signature still work.
        extra = {"pool": pool} if pool is not None else {}
        hits = retrieve(question, k=k, mode=mode, target=target, **extra)
    if not hits:
        # Nothing to ground an answer on, so there is nothing to ask the model.
        return _abstain(question, lang, hits, "retrieval found nothing for this question")

    # 4. Cache. The cached JSON is re-judged against the LIVE hits every time: the key already
    # covers chunk text, but a bug or an edited cache file must never be able to serve an
    # answer that fails validation. A failed re-check is simply a miss.
    if cache is not None:
        try:
            cached = cache.get(question, lang, hits)
        except ValueError:  # includes json.JSONDecodeError: a corrupt row is a miss, not a crash
            cached = None
        if cached is not None:
            decision = decide(cached, hits, lang)
            if decision.serve:
                return AskResult(question, lang, hits, decision, "answered", True, "", None)

    # 5. Exactly one live call. RetryingProvider retries only quota errors, inside itself.
    prompt = build_prompt(question, hits, lang, prompt_version)
    client = provider or get_client()
    try:
        resp = RetryingProvider(client).generate(prompt)
    except LLMError as err:
        if err.kind is ErrorKind.QUOTA_EXHAUSTED:
            return _abstain(question, lang, hits, "rate limited", status="unavailable")
        raise

    # 6. Judge the reply. If the VALIDATOR rejected it (problems, or unparseable), make exactly one
    # repair call and judge again with the same validator (017l; the one-call pass rate was
    # measured first, per the 2026-10-21 decision). A clean model abstention has no problems and
    # a served answer is already fine, so neither is ever retried.
    decision = decide_answer(resp.text, hits, lang)
    attempts, first_codes, first_raw = 1, [], None
    latency = resp.latency_ms
    if not decision.serve and decision.problems:
        attempts, first_codes, first_raw = 2, [p.rule for p in decision.problems], resp.text
        repair_prompt = build_repair_prompt(prompt, resp.text, decision.problems)
        try:
            # Deliberately NOT wrapped in RetryingProvider: a single attempt. The repair is optional
            # (a failure falls back to the validated first rejection), but backoff on both calls
            # could sleep ~28 s plus a cold start, against the frontend's 60 s ask timeout.
            repair = client.generate(repair_prompt)
        except LLMError:
            # The first call DID succeed, so a failed repair (429, outage) must not
            # turn into an error page: keep the first rejection and abstain, exactly as before
            # 017l. This differs from a failed FIRST call (503/unavailable) on purpose: there the
            # user has nothing, here we hold a validated "no".
            return AskResult(question, lang, hits, decision, "abstained", False, resp.model,
                             latency, resp.text, attempts, first_codes, first_raw)
        decision = decide_answer(repair.text, hits, lang)
        resp = repair
        latency = (latency or 0) + (repair.latency_ms or 0)  # total model time for the question
    if decision.serve:
        if cache is not None:
            cache.put(question, lang, hits, decision, resp.model)  # only served answers get here
        return AskResult(question, lang, hits, decision, "answered", False, resp.model,
                         latency, resp.text, attempts, first_codes, first_raw)
    return AskResult(question, lang, hits, decision, "abstained", False, resp.model,
                     latency, resp.text, attempts, first_codes, first_raw)


# ---------------------------------------------------------------- rendering


def cited_sources(result: AskResult) -> list[tuple[int, Hit]]:
    """(id, hit) for each CITED source id once, ascending. Only a served answer has citations."""
    answer = result.decision.answer if result.status == "answered" else None
    if not answer:
        return []
    ids = {sid for c in answer.get("claims", []) for sid in c.get("source_ids", [])}
    # validate_grounding already rejects ids outside 1..len(hits); this guard is a second
    # line so a rendering bug can never turn into an IndexError in front of a citizen.
    return [(i, result.hits[i - 1]) for i in sorted(ids) if 1 <= i <= len(result.hits)]


def crawl_day(d: date) -> str:
    """YYYY-MM-DD. Hit.crawl_date is annotated `date` but the database returns a datetime, and
    its isoformat() would print a microsecond stamp. datetime is a subclass of date, so test for
    it first; a plain date is left alone (it has no .date())."""
    if isinstance(d, datetime):
        d = d.date()
    return d.isoformat()


def source_dict(source_id: int, hit: Hit) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "source_url": hit.source_url,
        "chunk_index": hit.chunk_index,
        "office_name": hit.office_name,
        "title": hit.title,
        "crawl_date": crawl_day(hit.crawl_date),
    }


def _source_lines(label: str, hit: Hit) -> list[str]:
    title = f" - {hit.title}" if hit.title else ""
    lines = [f"{label} {hit.office_name}{title}", f"    {hit.source_url}"]
    if hit.citation_urls:
        lines.append(f"    also: {', '.join(hit.citation_urls)}")
    lines.append(f"    crawled: {crawl_day(hit.crawl_date)}")
    return lines


def _office_links(hits: Sequence[Hit]) -> list[str]:
    """One line per distinct URL, in retrieval order (this builds text only; hits is untouched)."""
    seen: set[str] = set()
    lines: list[str] = []
    for h in hits:
        if h.source_url not in seen:
            seen.add(h.source_url)
            lines.append(f"  {h.office_name}: {h.source_url}")
    return lines


def render(result: AskResult) -> str:
    out: list[str] = []
    if result.status == "answered":
        # The marker is added by code, not the model, so a reader can see which source backs
        # which claim. The ids were validated against the hits before this answer was served.
        for c in result.decision.answer["claims"]:
            marks = " ".join(f"[{i}]" for i in sorted(set(c["source_ids"])))
            out.append(f"{c['text']} {marks}")
        out.append("")
        out.append("Sources:")
        for i, hit in cited_sources(result):
            out.extend(_source_lines(f"[{i}]", hit))
        return "\n".join(out)

    if result.status == "unavailable":
        out.append(_UNAVAILABLE_MESSAGE[result.lang])
    else:
        out.append(f"No answer: {result.decision.reason}")
        if result.decision.problems:
            out.append("Checks that failed: " + ", ".join(p.rule for p in result.decision.problems))
    # Even with no answer the citizen needs somewhere to go (CLAUDE.md).
    links = _office_links(result.hits)
    if links:
        out.append("")
        out.append("Pages that may help:")
        out.extend(links)
    return "\n".join(out)


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m rag.ask", description="Ask Saral a question.")
    parser.add_argument("question")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--mode", choices=list(MODES), default="vector")
    parser.add_argument("--target", choices=["local", "hosted"], default="local")
    parser.add_argument("--no-cache", action="store_true", help="bypass the answer cache")
    parser.add_argument("--json", action="store_true", help="print the whole result as one JSON object")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    try:
        check_k(args.k)
        normalise_question(args.question)  # fail before opening the cache or loading a model
    except ValueError as exc:  # these messages never contain the question text
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    try:
        cache = None if args.no_cache else AnswerCache(temperature=temperature_from_env())
    except LLMError as err:  # a bad LLM_TEMPERATURE: kind and fix only
        print(f"error: {err.kind.value}: {err.fix}", file=sys.stderr)
        return EXIT_ERROR
    try:
        result = answer_question(
            args.question, k=args.k, mode=args.mode, target=args.target, cache=cache
        )
    except EmptyCorpusError as exc:
        print(f"error: {exc}.", file=sys.stderr)
        return EXIT_ERROR
    except LLMError as err:
        # PRIVACY: report only the kind and the fix. Never print the traceback or err.__cause__ /
        # __context__: a non-quota LLMError still wraps the raw SDK exception, and that can echo
        # the request, i.e. the citizen's question and the retrieved chunks.
        print(f"error: {err.kind.value}: {err.fix}", file=sys.stderr)
        return EXIT_ERROR
    finally:
        if cache is not None:
            cache.close()

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False))
    else:
        print(render(result))
    return EXIT_UNAVAILABLE if result.status == "unavailable" else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
