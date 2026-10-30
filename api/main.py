"""Saral FastAPI app (step 018a): /health and /search, JSON only.

Routes and wire models live here; retrieval logic does not. Input cleaning is
rag.ask.normalise_question and the search itself is rag.ask.retrieve.

Run locally:  python -m uvicorn api.main:app --reload

PRIVACY RULE for this file: no response body or log line may carry an exception's text,
traceback or __cause__ chain. Driver errors can embed the connection string, and search errors
can embed the citizen's question. We log only the exception CLASS NAME.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.models import (
    AskRequest,
    AskResponse,
    AskUnavailable,
    Claim,
    ErrorResponse,
    HealthResponse,
    ReportRateLimited,
    ReportRequest,
    ReportResponse,
    SearchHit,
    SearchResponse,
    Source,
)
from db.migrate import get_target_url
from rag.answer_cache import DEFAULT_PATH as ANSWER_CACHE_PATH
from rag.answer_cache import AnswerCache
from rag.ask import (
    _UNAVAILABLE_MESSAGE,
    MODES,
    AskResult,
    EmptyCorpusError,
    answer_question,
    cited_sources,
    crawl_day,
    normalise_question,
    retrieve,
    source_dict,
)
from rag.language import QueryLanguage
from rag.llm import ErrorKind, LLMError, LLMProvider, temperature_from_env
from rag.search import Hit, _connect, check_k

load_dotenv()  # same .env the rest of the project reads; never printed

log = logging.getLogger("saral.api")

# Which database the API reads: "local" on the dev PC, "hosted" (Neon) on Render.
DB_TARGET = os.environ.get("API_DB_TARGET") or "local"  # "or": an empty .env line means unset

# Comma-separated origins allowed to call the API from a browser. The default is the Next.js dev
# server; production sets the real frontend origin in the environment, never in code.
_DEFAULT_ORIGINS = "http://localhost:3000"
CORS_ORIGINS = [
    o.strip() for o in (os.environ.get("API_CORS_ORIGINS") or _DEFAULT_ORIGINS).split(",") if o.strip()
]

# The read-only connection pool (017b-6b). None until the lifespan opens it, and None under tests
# (TestClient used without `with` never runs the lifespan), where everything falls back to
# per-call rag.search._connect or is stubbed. Routes read it through _pool_kwargs().
_pool = None


def _make_pool():
    from rag.db_pool import make_pool

    return make_pool(DB_TARGET)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pool
    try:
        pool = _make_pool()
        pool.open(wait=False)  # do not block startup on the database (it may be cold-starting)
        _pool = pool
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - e.g. host guard; class name only
        log.error("pool not started, using per-request connections: %s", type(exc).__name__)
    try:
        yield
    finally:
        if _pool is not None:
            _pool.close()
            _pool = None


def _pool_kwargs() -> dict:
    """{'pool': pool} when a pool is open, else {} (so stubs with the old signature still work)."""
    return {"pool": _pool} if _pool is not None else {}


app = FastAPI(title="Saral API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST"],  # /ask is a POST
    allow_headers=["*"],
)

_GENERIC_500 = "Something went wrong on our side. Please try again."
_DB_DOWN = "The database is not reachable right now."
# Distinct from the empty-corpus 503 so the two are tellable apart in logs and tests.
_UNAVAILABLE = "The service is temporarily unavailable. Please try again shortly."


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(ErrorResponse(detail=message).model_dump(), status_code=status)


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    # Backstop for anything a route did not catch. Class name only, never str(exc).
    log.error("unhandled %s on %s", type(exc).__name__, request.url.path)
    return _error(500, _GENERIC_500)


def _count_rows() -> tuple[int, int]:
    """(documents, chunks). Split out so tests can replace it without a database."""
    # Read path, so it shares the pool when there is one.
    def count(conn) -> tuple[int, int]:
        docs = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
        chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        return docs, chunks

    if _pool is not None:
        # Retry once: the warm pooled connection can be stale after a Neon suspend, and a
        # failed health check could get the service marked unhealthy.
        from rag.db_pool import run_read_with_retry

        return run_read_with_retry(_pool, count)
    with _connect(DB_TARGET) as conn:
        return count(conn)


@app.get("/health", response_model=HealthResponse, responses={503: {"model": ErrorResponse}})
def health():
    try:
        docs, chunks = _count_rows()
    # SystemExit too: db.migrate calls sys.exit(<message with the host>) on a misconfigured URL,
    # and SystemExit is a BaseException, so plain `except Exception` would let it escape.
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - any failure means "not reachable"
        log.error("health check failed: %s", type(exc).__name__)
        return _error(503, _DB_DOWN)
    return HealthResponse(status="ok", database="up", documents=docs, chunks=chunks)


def _to_wire(hit: Hit) -> SearchHit:
    # Field-by-field on purpose: a new Hit field must not reach the wire unless added to SearchHit.
    return SearchHit(
        chunk_id=hit.chunk_id,
        score=hit.score,
        text=hit.text,
        source_url=hit.source_url,
        citation_urls=hit.citation_urls,
        crawl_date=crawl_day(hit.crawl_date),
        office_name=hit.office_name,
        office_name_en=hit.office_name_en,
        title=hit.title,
        document_type=hit.document_type,
        is_ocr=hit.is_ocr,
        language=hit.language,
        chunk_index=hit.chunk_index,
    )


@app.get(
    "/search",
    response_model=SearchResponse,
    # NOTE for generated frontend types: there are TWO error body shapes. Our own 400/500/503 use
    # ErrorResponse {"detail": str}. FastAPI's built-in 422 (missing q, non-integer k) uses its own
    # {"detail": [{"loc": ..., "msg": ..., "type": ...}]} list shape.
    responses={
        400: {"model": ErrorResponse},
        422: {"description": "FastAPI validation error: detail is a list of objects, not a string"},
        503: {"model": ErrorResponse},
    },
)
def search(q: str, k: int = 5, mode: str = "alias"):
    # Default "alias" since step 017b-5: hit@5 30/47 vs 24/47 for "vector" (see AskRequest).
    # 400s: these messages are written by our own code and never contain the query text.
    if mode not in MODES:
        return _error(400, f"mode must be one of {list(MODES)}")
    try:
        check_k(k)
        question = normalise_question(q)
    except ValueError as exc:
        return _error(400, str(exc))

    try:
        hits = retrieve(question, k=k, mode=mode, target=DB_TARGET, **_pool_kwargs())
    except psycopg.OperationalError as exc:
        # Connection refused, host unreachable, auth failure, server gone mid-query, or a
        # scale-to-zero cold start. Retryable, so 503. Deliberately NOT psycopg.Error: a
        # ProgrammingError (bad SQL) is our bug and must stay a 500. Class name only is logged.
        log.error("search: database unavailable: %s", type(exc).__name__)
        return _error(503, _UNAVAILABLE)
    except EmptyCorpusError:
        return _error(503, "Search is not available yet.")
    # SystemExit: see health(). Its message can carry the host, so only the class name is logged.
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - deliberate catch-all, see privacy rule
        log.error("search failed: %s", type(exc).__name__)
        return _error(500, _GENERIC_500)

    return SearchResponse(query=question, mode=mode, k=k, hits=[_to_wire(h) for h in hits])


# ---------------------------------------------------------------- /ask (step 018b)

# The public text for "our side is broken". It must say nothing about keys, models or env vars:
# LLMError.fix is written for the developer ("fill in LLM_API_KEY in .env") and never goes over HTTP.
_ASSISTANT_DOWN = "The assistant is temporarily unavailable. Please try again later."
# A hint, not a promise: the free-tier limit that usually trips is per minute. A daily quota would
# need longer, so the wording on the wire stays "shortly" and this is only the Retry-After header.
RETRY_AFTER_SECONDS = 60


# Shown for EVERY abstention, whatever the cause. Decision.reason is not served: when the model
# abstains it is free model-authored text that validate_grounding never inspects (it checks claims
# only), derived from crawled documents we do not control. Our own internal reasons ("answer failed
# grounding checks", ...) are safe but would add little for a citizen, so one message covers all
# and the real reason goes to the log only. Nepali for both ne and rn, as _UNAVAILABLE_MESSAGE.
_NE_ABSTAIN = "हामीसँग भएका स्रोतहरूले यो प्रश्नको उत्तर दिँदैनन्। कृपया तलका पृष्ठहरू र सम्बन्धित कार्यालयमा हेर्नुहोस्।"
_ABSTAIN_MESSAGE = {
    QueryLanguage.NE: _NE_ABSTAIN,
    QueryLanguage.RN: _NE_ABSTAIN,
    QueryLanguage.EN: "The sources we have do not answer this question. Please check the pages below and the relevant office.",
}

# 017o: two honest kinds of "no answer". "Not covered" (above) = the model abstained cleanly or
# nothing was retrieved. "Unverified" = the model DID attempt an answer but it failed grounding
# (even after the repair call), so pages exist that may cover it. Telling a citizen "the sources
# do not answer this" in that case would be false. Also fixed text, never the model's own reason.
_NE_UNVERIFIED = "यस विषयसँग सम्बन्धित हुन सक्ने आधिकारिक पृष्ठहरू भेटिए, तर तिनबाट उत्तर स्वचालित रूपमा पुष्टि गर्न सकिएन। कृपया तलका पृष्ठहरू पढ्नुहोस् वा सम्बन्धित कार्यालयमा सम्पर्क गर्नुहोस्।"
_UNVERIFIED_MESSAGE = {
    QueryLanguage.NE: _NE_UNVERIFIED,
    QueryLanguage.RN: _NE_UNVERIFIED,
    QueryLanguage.EN: "We found official pages that may cover this, but could not check an answer against them automatically. Please read the pages below, or contact the office.",
}


def _provider() -> LLMProvider | None:
    """None means "build the configured client" (rag.llm.get_client). Tests replace this."""
    return None


def _open_cache() -> AnswerCache | None:
    """CACHE LIFECYCLE: one AnswerCache per request, closed by the caller (option a).

    Why not one shared cache: AnswerCache uses sqlite3.connect with check_same_thread=True, and
    FastAPI runs this plain `def` route on a threadpool, so a shared connection raises
    sqlite3.ProgrammingError as soon as two requests land on different threads. Sharing it would
    need check_same_thread=False plus a Lock around every get/put, which serialises all cache
    access and edits rag/ code. Opening a SQLite file is microseconds next to a model call or a
    database search, so a connection per request costs nothing that matters.

    The cache is an optimisation, so if it cannot be opened we answer without it rather than fail.
    """
    try:
        # The temperature is part of the cache key, so it must match the one the client uses.
        return AnswerCache(ANSWER_CACHE_PATH, temperature=temperature_from_env())
    except Exception as exc:  # noqa: BLE001 - sqlite errors can carry the file path
        log.error("ask: answer cache unavailable: %s", type(exc).__name__)
        return None


def _source(i: int, hit: Hit) -> Source:
    return Source(**source_dict(i, hit))  # explicit fields in source_dict; Source drops nothing extra


def _help_links(hits: list[Hit]) -> list[Source]:
    """Distinct retrieved pages, in retrieval order, for answers we could not give."""
    seen: set[str] = set()
    out: list[Source] = []
    for i, h in enumerate(hits, start=1):
        if h.source_url not in seen:
            seen.add(h.source_url)
            out.append(_source(i, h))
    return out


def _abstain_message(result: AskResult) -> str:
    # decision.problems is non-empty exactly when the validator rejected an attempted answer
    # (a clean model abstention and "retrieval found nothing" both have no problems).
    table = _UNVERIFIED_MESSAGE if result.decision.problems and result.hits else _ABSTAIN_MESSAGE
    return table[result.lang]


def _to_ask_wire(result: AskResult) -> AskResponse:
    # Field by field on purpose: a new AskResult field must not reach the wire unless added here.
    # raw_text, problems, model and latency_ms are deliberately never read.
    answered = result.status == "answered"
    if not answered:
        # Server-side only (useful for evaluation); never returned to the citizen.
        log.info("ask: abstained, reason=%r", result.decision.reason)
    claims = (
        [Claim(text=c["text"], source_ids=sorted(set(c["source_ids"]))) for c in result.decision.answer["claims"]]
        if answered
        else []
    )
    return AskResponse(
        question=result.question,
        lang=result.lang.value,
        status=result.status,
        from_cache=result.from_cache,
        reason="" if answered else _abstain_message(result),
        claims=claims,
        sources=[_source(i, h) for i, h in cited_sources(result)],
        help_links=[] if answered else _help_links(result.hits),
    )


def _rate_limited(result: AskResult | None) -> JSONResponse:
    links = _help_links(result.hits) if result is not None else []
    message = _UNAVAILABLE_MESSAGE[result.lang] if result is not None else "Too many requests right now. Please try again shortly."
    body = AskUnavailable(detail=message, retry_after_seconds=RETRY_AFTER_SECONDS, help_links=links)
    return JSONResponse(
        body.model_dump(), status_code=429, headers={"Retry-After": str(RETRY_AFTER_SECONDS)}
    )


@app.post(
    "/ask",
    response_model=AskResponse,
    responses={
        400: {"model": ErrorResponse},
        422: {"description": "FastAPI validation error: detail is a list of objects, not a string"},
        429: {"model": AskUnavailable},
        500: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def ask(body: AskRequest):
    # Same boundary as /search; these messages never contain the question text.
    if body.mode not in MODES:
        return _error(400, f"mode must be one of {list(MODES)}")
    try:
        check_k(body.k)
        normalise_question(body.question)
    except ValueError as exc:
        return _error(400, str(exc))

    cache = _open_cache()
    try:
        # answer_question does everything in a safe order, including the CLAUDE.md "on a 429 serve a
        # cached answer" rule: it consults the cache BEFORE the live call, so a cached answer never
        # reaches the provider. Do not add a second cache lookup here.
        result = answer_question(
            body.question, k=body.k, mode=body.mode, target=DB_TARGET, provider=_provider(), cache=cache,
            **_pool_kwargs(),
        )
    except psycopg.OperationalError as exc:
        log.error("ask: database unavailable: %s", type(exc).__name__)
        return _error(503, _UNAVAILABLE)
    except EmptyCorpusError:
        return _error(503, "Search is not available yet.")
    except LLMError as err:
        # Log kind and class name only. err.fix is developer-facing and err.__cause__ can echo the
        # question and chunks, so neither goes in a response or a log line.
        log.error("ask: LLM failure: %s kind=%s", type(err).__name__, err.kind.value)
        if err.kind is ErrorKind.QUOTA_EXHAUSTED:
            return _rate_limited(None)
        # MISSING_CONFIG, INVALID_KEY, MODEL_NOT_FOUND are our misconfiguration; REGION_BLOCKED and
        # UNKNOWN are outside the citizen's control. All look the same from outside.
        return _error(503, _ASSISTANT_DOWN)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - see privacy rule; SystemExit as in health()
        log.error("ask failed: %s", type(exc).__name__)
        return _error(500, _GENERIC_500)
    finally:
        if cache is not None:
            cache.close()

    if result.status == "unavailable":
        # Quota gone and no cached answer: friendly message plus the pages retrieval found.
        return _rate_limited(result)
    # "answered" and "abstained" are both 200: "I am not sure" is a correct answer here.
    return _to_ask_wire(result)


# ---------------------------------------------------------------- /report (step 018c)

# At most this many reports per client in the window. In memory only (a restart forgets it, and
# each Render instance counts separately): good enough to stop a script flooding the table, and it
# means no IP address is ever written to disk or the database.
REPORT_LIMIT = 5
REPORT_WINDOW_SECONDS = 600
REPORT_MAX_CLIENTS = 10_000  # above this many tracked clients, expired entries are pruned
_report_times: dict[str, deque[float]] = defaultdict(deque)
_report_lock = threading.Lock()  # FastAPI runs plain `def` routes on a thread pool


def _report_retry_after(client_key: str) -> int:
    """0 if this client may report now (and the attempt is counted), else seconds to wait."""
    now = time.monotonic()
    with _report_lock:
        times = _report_times[client_key]
        while times and now - times[0] >= REPORT_WINDOW_SECONDS:
            times.popleft()
        if len(times) >= REPORT_LIMIT:
            return max(1, math.ceil(REPORT_WINDOW_SECONDS - (now - times[0])))
        times.append(now)
        if len(_report_times) > REPORT_MAX_CLIENTS:
            # Bound memory: expire old timestamps for EVERY client, then drop emptied keys.
            for key in list(_report_times):
                old = _report_times[key]
                while old and now - old[0] >= REPORT_WINDOW_SECONDS:
                    old.popleft()
                if not old:
                    del _report_times[key]
        return 0


def _store_report(report: ReportRequest) -> None:
    """Insert one row. Split out so tests can replace it without a database.

    A separate WRITE connection on purpose: rag.search._connect is read-only so that search code
    can never modify the corpus. Same URL and same host guard as the rest of the project.
    """
    url = get_target_url(DB_TARGET)  # runs the host guard before any connection
    # `with connect` commits on success and rolls back on error.
    with psycopg.connect(url) as conn:
        conn.execute(
            "INSERT INTO reports (reason, details, email, page, lang) VALUES (%s, %s, %s, %s, %s)",
            (report.reason, report.details, report.email, report.page, report.lang),
        )


@app.post(
    "/report",
    status_code=201,
    response_model=ReportResponse,
    responses={
        422: {"description": "FastAPI validation error: detail is a list of objects, not a string"},
        429: {"model": ReportRateLimited},
        500: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def report(body: ReportRequest, request: Request):
    wait = _report_retry_after(request.client.host if request.client else "unknown")
    if wait:
        body_429 = ReportRateLimited(detail="Too many reports. Please try again later.", retry_after_seconds=wait)
        return JSONResponse(body_429.model_dump(), status_code=429, headers={"Retry-After": str(wait)})
    # A failed insert still counts toward the limit, on purpose: it stops hammering a sick database.
    try:
        _store_report(body)
    except psycopg.OperationalError as exc:
        log.error("report: database unavailable: %s", type(exc).__name__)
        return _error(503, _UNAVAILABLE)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - see privacy rule; SystemExit as in health()
        log.error("report failed: %s", type(exc).__name__)
        return _error(500, _GENERIC_500)
    # Reason is one of five fixed words, safe to log. Never log email or details.
    log.info("report stored reason=%s", body.reason)
    return ReportResponse(status="received")
