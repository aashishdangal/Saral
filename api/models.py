"""Pydantic models: the single definition of the JSON wire shape (frontend types mirror these)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    """One ranked chunk. Deliberately omits Hit.token_count: an internal number a reader or the
    frontend has no use for. Adding or dropping a field here is a wire change, so a test pins it."""

    chunk_id: int
    score: float
    text: str
    source_url: str
    citation_urls: list[str] | None
    # "YYYY-MM-DD" string, built by rag.ask.crawl_day (the database hands back a datetime).
    crawl_date: str
    office_name: str
    office_name_en: str | None
    title: str | None
    document_type: str | None
    is_ocr: bool
    language: str | None
    chunk_index: int


class SearchResponse(BaseModel):
    query: str  # the NORMALISED query that was actually searched
    mode: str
    k: int
    hits: list[SearchHit]


class HealthResponse(BaseModel):
    status: str  # "ok" (a failure is a 503 with ErrorResponse instead)
    database: str  # "up"
    documents: int
    chunks: int


class ErrorResponse(BaseModel):
    """Every non-2xx body we produce ourselves: a short, safe, human message and nothing else."""

    detail: str


# ---------------------------------------------------------------- /ask (step 018b)


class AskRequest(BaseModel):
    # 2000 characters is far more than any citizen's question needs (a long one is a few hundred).
    # The bound refuses a multi-megabyte body BEFORE it is normalised, embedded or sent to the
    # paid model. It is framework-level validation, so it returns FastAPI's 422, not our 400.
    question: str = Field(max_length=2000)
    k: int = 5
    mode: str = "vector"


class Source(BaseModel):
    """A page the answer cites, or (for a non-answer) a page that may help. Chunk text is left
    out: it is bulky and already public at source_url."""

    source_id: int  # the [n] marker the claims refer to; positions in the retrieved list
    source_url: str
    office_name: str
    title: str | None
    chunk_index: int
    crawl_date: str  # "YYYY-MM-DD": CLAUDE.md requires showing when each source was crawled


class Claim(BaseModel):
    text: str
    source_ids: list[int]


class AskResponse(BaseModel):
    """Built field by field from AskResult. Deliberately absent: raw_text (a rejected model reply
    must never reach a citizen), problems (diagnostic, can quote model output), model and
    latency_ms (describe our setup, not the citizen's answer)."""

    question: str  # the NORMALISED question
    lang: str  # "ne" | "en" | "rn": the language of the answer
    status: str  # "answered" | "abstained"  ("unavailable" is a 429, see AskUnavailable)
    from_cache: bool
    # "" when answered. When not answered this is a FIXED per-language message written in our code,
    # never the model's abstain_reason: the grounding validator checks the claims and never the
    # abstain reason, so that text is untrusted (it can echo injected text from crawled chunks).
    reason: str
    claims: list[Claim]  # empty when abstained
    sources: list[Source]  # the pages the claims cite; empty when abstained
    help_links: list[Source]  # when not answered: distinct retrieved pages worth visiting


class AskUnavailable(BaseModel):
    """429 body. Same `detail` key as ErrorResponse so clients handle every error one way."""

    detail: str
    retry_after_seconds: int
    help_links: list[Source]  # pages retrieved before the quota ran out (may be empty)
