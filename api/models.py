"""Pydantic models: the single definition of the JSON wire shape (frontend types mirror these)."""

from __future__ import annotations

from pydantic import BaseModel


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
