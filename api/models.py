"""Pydantic models: the single definition of the JSON wire shape (frontend types mirror these)."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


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
    # Default "alias" (step 017b-5): eval hit@5 30/47 vs 24/47 for plain vector (Romanized
    # 8/16 vs 3/16). Costs ~1.86 embeddings per question (max 3), embedded in one batch
    # (~94 ms vs ~87 ms for a single query). "vector" is still accepted.
    mode: str = "alias"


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


# ---------------------------------------------------------------- /report (step 018c)

ReportReasonName = Literal["wrong_fee", "wrong_documents", "outdated", "wrong_office", "other"]

# Deliberately loose: one "@", something either side, a dot in the domain, no spaces. Real
# validation is a reply bouncing; this only stops obvious junk.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ReportRequest(BaseModel):
    """Body of POST /report. Mirrors what frontend ReportForm sends."""

    reason: ReportReasonName
    # The form lets the visitor leave this empty unless reason is "other" (checked below).
    # Stripped first, so whitespace-only counts as empty.
    details: str = Field(max_length=2000)
    # Used only to reply about this report. Never logged, never sent to the LLM.
    email: str | None = Field(default=None, max_length=254)
    page: str = Field(default="", max_length=500)
    lang: Literal["ne", "en"]

    # Postgres text cannot hold a NUL byte (the insert would fail as a 500), so refuse it up front.
    # Runs before the other validators; the message never echoes the input.
    @field_validator("details", "email", "page", mode="before")
    @classmethod
    def _no_nul(cls, v):
        if isinstance(v, str) and "\x00" in v:
            raise ValueError("text must not contain NUL characters")
        return v

    @field_validator("details", mode="before")
    @classmethod
    def _strip_details(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None  # an empty box means "no email"
            if not _EMAIL_RE.match(v):
                raise ValueError("email is not valid")  # message does not echo the address
        return v

    @field_validator("page")
    @classmethod
    def _site_path_only(cls, v: str) -> str:
        # Same rule as the frontend's safeFromPath: a path on this site, never another site.
        if v and (not v.startswith("/") or v.startswith("//") or "\\" in v):
            raise ValueError("page must be empty or a site path starting with a single '/'")
        return v

    @model_validator(mode="after")
    def _other_needs_details(self):
        if self.reason == "other" and not self.details:
            raise ValueError("details are required when reason is 'other'")
        return self


class ReportResponse(BaseModel):
    status: Literal["received"]


class ReportRateLimited(BaseModel):
    """429 body for /report. Same `detail` key as ErrorResponse; the frontend reads the seconds."""

    detail: str
    retry_after_seconds: int
