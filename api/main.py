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
import os

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.models import ErrorResponse, HealthResponse, SearchHit, SearchResponse
from rag.ask import MODES, EmptyCorpusError, crawl_day, normalise_question, retrieve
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

app = FastAPI(title="Saral API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET"],  # read-only API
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
    with _connect(DB_TARGET) as conn:
        docs = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
        chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    return docs, chunks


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
def search(q: str, k: int = 5, mode: str = "vector"):
    # 400s: these messages are written by our own code and never contain the query text.
    if mode not in MODES:
        return _error(400, f"mode must be one of {list(MODES)}")
    try:
        check_k(k)
        question = normalise_question(q)
    except ValueError as exc:
        return _error(400, str(exc))

    try:
        hits = retrieve(question, k=k, mode=mode, target=DB_TARGET)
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
