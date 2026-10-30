"""Tests for api/main.py (step 018a). Offline: retrieval and the DB are monkeypatched.

Fixture content is fictional on purpose (CLAUDE.md: never invent government facts).
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from api import main
from api.models import SearchHit
from rag.search import Hit

# A fake URL with a fake password. Tests assert none of its parts ever appear in a response.
FAKE_DB_URL = "postgresql://fakeuser:s3cr3tpass@db.example.invalid:5432/fakedb"
SECRET_PARTS = ["fakeuser", "s3cr3tpass", "db.example.invalid", "fakedb", "postgresql://"]

# raise_server_exceptions=False so a bug shows up as the 500 a real client would get.
client = TestClient(main.app, raise_server_exceptions=False)


def make_hit(n: int = 1) -> Hit:
    return Hit(
        chunk_id=n, score=0.8, text=f"नमुना पाठ {n}", source_url=f"https://example.invalid/{n}",
        citation_urls=None,
        crawl_date=datetime(2026, 10, 1, 12, 30, 45, 123456),  # the DB returns datetimes
        office_name="नमुना कार्यालय TODO_VERIFY", office_name_en=None, title="Sample",
        document_type="service", is_ocr=False, language="ne", chunk_index=2, token_count=40,
    )


@pytest.fixture
def fake_retrieve(monkeypatch):
    calls = []

    def _fake(question, *, k=5, mode="vector", target="local"):
        calls.append((question, k, mode))
        return [make_hit(1), make_hit(2)]

    monkeypatch.setattr(main, "retrieve", _fake)
    return calls


# ---------------------------------------------------------------- /health


def test_health_ok_and_leaks_no_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", FAKE_DB_URL)
    monkeypatch.setattr(main, "_count_rows", lambda: (7, 123))
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "up", "documents": 7, "chunks": 123}
    for part in SECRET_PARTS:
        assert part not in r.text


def test_health_db_down_is_503_and_leaks_nothing(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", FAKE_DB_URL)

    def boom():
        # What a driver error can look like: it echoes the connection string.
        raise ConnectionError(f"could not connect to {FAKE_DB_URL}")

    monkeypatch.setattr(main, "_count_rows", boom)
    r = client.get("/health")
    assert r.status_code == 503
    assert set(r.json()) == {"detail"}
    for part in SECRET_PARTS + ["ConnectionError", "could not connect", "Traceback"]:
        assert part not in r.text


# ---------------------------------------------------------------- /search happy path


def test_search_returns_well_formed_hits(fake_retrieve):
    r = client.get("/search", params={"q": "  पासपोर्ट  ", "k": 2, "mode": "alias"})
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "पासपोर्ट"  # normalised (stripped) query is echoed
    assert body["mode"] == "alias"
    assert body["k"] == 2
    assert len(body["hits"]) == 2
    assert fake_retrieve == [("पासपोर्ट", 2, "alias")]
    SearchHit.model_validate(body["hits"][0])
    assert body["hits"][0]["crawl_date"] == "2026-10-01"  # a day, not a microsecond stamp


def test_search_defaults(fake_retrieve):
    assert client.get("/search", params={"q": "x"}).status_code == 200
    assert fake_retrieve == [("x", 5, "alias")]  # alias is the default since 017b-5


def test_search_explicit_vector_still_works(fake_retrieve):
    assert client.get("/search", params={"q": "x", "mode": "vector"}).status_code == 200
    assert fake_retrieve == [("x", 5, "vector")]


def test_ask_defaults_to_alias_and_vector_still_accepted(ask_env, monkeypatch):
    ask_env(FakeProvider(good_answer()))
    modes = []

    def spy(q, *, k=5, mode="vector", target="local"):
        modes.append(mode)
        return ask_hits()

    monkeypatch.setattr(rag_ask, "retrieve", spy)
    assert post_ask({"question": ASK_Q}).status_code == 200
    assert post_ask({"question": ASK_Q, "mode": "vector"}).status_code == 200
    assert modes == ["alias", "vector"]


def test_hit_json_has_exactly_the_declared_fields(fake_retrieve):
    hit = client.get("/search", params={"q": "x"}).json()["hits"][0]
    assert set(hit) == set(SearchHit.model_fields)
    # Pinned literally too, so changing the model alone cannot slip through.
    assert set(hit) == {
        "chunk_id", "score", "text", "source_url", "citation_urls", "crawl_date", "office_name",
        "office_name_en", "title", "document_type", "is_ocr", "language", "chunk_index",
    }


# ---------------------------------------------------------------- /search bad input


@pytest.mark.parametrize("q", ["", "   ", "\t\n"])
def test_empty_or_blank_q_is_400(fake_retrieve, q):
    r = client.get("/search", params={"q": q})
    assert r.status_code == 400
    assert fake_retrieve == []  # rejected before any retrieval


def test_lone_surrogate_is_400_not_500(fake_retrieve):
    # A surrogate cannot survive a real URL (the server decodes bad bytes to U+FFFD), so call the
    # route function directly to prove the ValueError -> 400 mapping.
    resp = main.search(q="abc\ud800", k=5, mode="vector")
    assert resp.status_code == 400
    assert "surrogate" in json.loads(resp.body)["detail"]
    assert fake_retrieve == []


def test_invalid_percent_encoded_bytes_do_not_crash(fake_retrieve):
    r = client.get("/search?q=%ED%A0%80")  # the UTF-8 bytes of a lone surrogate
    # The server decodes bad bytes to U+FFFD (a valid, non-blank character), so the query is
    # legitimate text and gets searched: 200. It must never be a 500.
    assert r.status_code == 200


@pytest.mark.parametrize("k", [0, -1, 1001])
def test_bad_k_is_400(fake_retrieve, k):
    r = client.get("/search", params={"q": "x", "k": k})
    assert r.status_code == 400
    assert fake_retrieve == []


def test_bad_mode_is_400_and_lists_valid_modes(fake_retrieve):
    r = client.get("/search", params={"q": "x", "mode": "banana"})
    assert r.status_code == 400
    assert "vector" in r.json()["detail"] and "alias" in r.json()["detail"]


def test_missing_q_is_rejected(fake_retrieve):
    assert client.get("/search").status_code == 422


# ---------------------------------------------------------------- failures leak nothing


def test_unexpected_error_is_generic_500(monkeypatch):
    secret = f"driver said: {FAKE_DB_URL}"

    def boom(*a, **k):
        try:
            raise OSError(secret)
        except OSError as inner:
            raise RuntimeError("wrapped") from inner  # a __cause__ chain, as in real life

    monkeypatch.setattr(main, "retrieve", boom)
    r = client.get("/search", params={"q": "x"})
    assert r.status_code == 500
    assert set(r.json()) == {"detail"}
    for part in SECRET_PARTS + ["RuntimeError", "OSError", "wrapped", "Traceback", "driver said"]:
        assert part not in r.text


def test_empty_corpus_is_503(monkeypatch):
    def empty(*a, **k):
        raise main.EmptyCorpusError("the chunks table is empty")

    monkeypatch.setattr(main, "retrieve", empty)
    assert client.get("/search", params={"q": "x"}).status_code == 503


def test_cors_allows_configured_origin_only():
    ok = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    other = client.get("/health", headers={"Origin": "https://evil.example.invalid"})
    assert "access-control-allow-origin" not in other.headers


def test_date_only_crawl_date_also_works():
    h = make_hit()
    d = Hit(**{**h.__dict__, "crawl_date": date(2026, 1, 2)})
    assert main._to_wire(d).crawl_date == "2026-01-02"


# ---------------------------------------------------------------- DB outage during /search


def _raises(exc):
    def _boom(*a, **k):
        raise exc

    return _boom


def test_search_db_unreachable_is_503_and_leaks_nothing(monkeypatch):
    import psycopg

    monkeypatch.setattr(
        main, "retrieve",
        _raises(psycopg.OperationalError(f"connection to server failed: {FAKE_DB_URL}")),
    )
    r = client.get("/search", params={"q": "x"})
    assert r.status_code == 503
    assert set(r.json()) == {"detail"}
    for part in SECRET_PARTS + ["OperationalError", "connection to server", "psycopg", "Traceback"]:
        assert part not in r.text


def test_two_503s_have_different_messages(monkeypatch):
    import psycopg

    monkeypatch.setattr(main, "retrieve", _raises(psycopg.OperationalError("down")))
    outage = client.get("/search", params={"q": "x"}).json()["detail"]
    monkeypatch.setattr(main, "retrieve", _raises(main.EmptyCorpusError("empty")))
    empty = client.get("/search", params={"q": "x"}).json()["detail"]
    assert outage != empty


@pytest.mark.parametrize("which", ["runtime", "programming"])
def test_non_connectivity_errors_stay_500(monkeypatch, which):
    """Guards the narrow catch: only psycopg.OperationalError means 'retry later' (503). If
    someone widens it to psycopg.Error, a ProgrammingError (a SQL bug of ours) would be turned
    into a 503 and hidden. A real bug must stay a 500."""
    import psycopg

    exc = RuntimeError("bug") if which == "runtime" else psycopg.ProgrammingError("bad sql")
    monkeypatch.setattr(main, "retrieve", _raises(exc))
    assert client.get("/search", params={"q": "x"}).status_code == 500


def test_value_error_from_retrieve_is_500_not_400(monkeypatch):
    """Inputs are validated before retrieve runs, so a ValueError out of it is OUR bug (embedder,
    cache, adapter), not the caller's. Its text must not reach the client."""
    monkeypatch.setattr(main, "retrieve", _raises(ValueError(FAKE_DB_URL)))
    r = client.get("/search", params={"q": "x"})
    assert r.status_code == 500
    for part in SECRET_PARTS:
        assert part not in r.text


def test_system_exit_from_misconfigured_url_leaks_nothing(monkeypatch, caplog):
    """db.migrate uses sys.exit(<message containing the host>); SystemExit is not an Exception."""
    msg = "postgresql://user:pw@secret-host/db"

    def exits(*a, **k):
        raise SystemExit(msg)

    monkeypatch.setattr(main, "_connect", exits)
    monkeypatch.setattr(main, "retrieve", exits)
    with caplog.at_level(logging.DEBUG):
        health = client.get("/health")
        search = client.get("/search", params={"q": "x"})
    assert health.status_code == 503
    assert set(health.json()) == {"detail"}
    assert search.status_code == 500
    assert set(search.json()) == {"detail"}
    everything = health.text + search.text + caplog.text
    for part in ["secret-host", "pw", "postgresql"]:
        assert part not in everything


# ================================================================ POST /ask (step 018b)
# Offline: rag.ask.retrieve returns canned hits, the provider is a fake, the cache is a temp file.

import functools
import threading
from concurrent.futures import ThreadPoolExecutor

from rag import ask as rag_ask
from rag.answer_cache import AnswerCache
from rag.llm import FIXES, ErrorKind, LLMError, LLMResponse, RetryingProvider

ASK_Q = "सेवा शुल्क कति लाग्छ?"
ASK_CHUNK_1 = "सेवा शुल्क रु. १००० लाग्छ।\nआवेदन फारम बुझाउनुपर्छ।"
ASK_CHUNK_2 = "आवश्यक कागजात: फोटो २ प्रति र परिचयपत्र।"
FAKE_MODEL = "fake-model-xyz"


def ask_hits() -> list[Hit]:
    out = []
    for n, text in ((1, ASK_CHUNK_1), (2, ASK_CHUNK_2)):
        h = make_hit(n)
        out.append(Hit(**{**h.__dict__, "text": text}))
    return out


def good_answer(abstained=False, reason=None) -> str:
    if abstained:
        body = {"abstained": True, "language": "ne", "claims": [], "abstain_reason": reason}
    else:
        claim = {"text": "सेवा शुल्क रु. १००० लाग्छ", "source_ids": [1], "span": "सेवा शुल्क रु. १००० लाग्छ"}
        body = {"abstained": False, "language": "ne", "claims": [claim], "abstain_reason": None}
    return json.dumps(body, ensure_ascii=False)


class FakeProvider:
    def __init__(self, text="", error=None, barrier=None):
        self.text, self.error, self.barrier, self.calls = text, error, barrier, 0
        self.threads: set[int] = set()

    def generate(self, prompt):
        self.calls += 1
        self.threads.add(threading.get_ident())
        if self.barrier is not None:
            self.barrier.wait(timeout=10)  # both requests must be in flight at once
        if self.error is not None:
            raise self.error
        return LLMResponse(text=self.text, model=FAKE_MODEL, prompt_tokens=None, response_tokens=None, latency_ms=5)


@pytest.fixture
def ask_env(monkeypatch, tmp_path):
    """Returns a function installing a provider; wires hits, a temp cache and no retry sleeping."""
    monkeypatch.setattr(rag_ask, "retrieve", lambda q, *, k=5, mode="vector", target="local": ask_hits())
    monkeypatch.setattr(main, "ANSWER_CACHE_PATH", tmp_path / "answers.sqlite")
    monkeypatch.setattr(rag_ask, "RetryingProvider", functools.partial(RetryingProvider, sleep=lambda s: None))

    def install(provider):
        monkeypatch.setattr(main, "_provider", lambda: provider)
        return provider

    return install


def post_ask(body=None):
    return client.post("/ask", json=body if body is not None else {"question": ASK_Q})


def test_ask_answered(ask_env):
    ask_env(FakeProvider(good_answer()))
    r = post_ask()
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "answered" and body["from_cache"] is False and body["reason"] == ""
    assert body["claims"] == [{"text": "सेवा शुल्क रु. १००० लाग्छ", "source_ids": [1]}]
    assert [s["source_url"] for s in body["sources"]] == ["https://example.invalid/1"]
    assert body["sources"][0]["crawl_date"] == "2026-10-01"
    assert body["help_links"] == []


def test_ask_builds_its_prompt_from_answer_v2_by_default(ask_env):
    # 017k-2: no model call, just check which prompt text the provider is handed.
    seen: list[str] = []

    class Recording(FakeProvider):
        def generate(self, prompt):
            seen.append(prompt)
            return super().generate(prompt)

    ask_env(Recording(good_answer()))
    assert post_ask().status_code == 200
    assert seen and "One claim states one fact" in seen[0]


def test_ask_abstained_is_200_with_reason_and_no_answer(ask_env):
    ask_env(FakeProvider(good_answer(abstained=True, reason="स्रोतहरूमा यसबारे जानकारी छैन")))
    r = post_ask()
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "abstained" and body["reason"]
    assert body["claims"] == [] and body["sources"] == []
    assert len(body["help_links"]) == 2  # somewhere to go (CLAUDE.md)


def test_ask_validation_failure_hides_problems_and_rejected_text(ask_env):
    # A reply that parses but cites a source that does not exist: rejected by the grounding checks.
    rejected = json.dumps(
        {"abstained": False, "language": "ne", "abstain_reason": None,
         "claims": [{"text": "REJECTED-SECRET-TEXT", "source_ids": [9], "span": "x"}]}
    )
    prov = ask_env(FakeProvider(rejected))
    r = post_ask()
    assert prov.calls == 2 and r.status_code == 200  # first reply + the one repair (017l)
    assert r.json()["status"] == "abstained" and r.json()["claims"] == []
    assert "REJECTED-SECRET-TEXT" not in r.text
    assert "problems" not in r.json()


def test_ask_response_never_carries_raw_text(monkeypatch, ask_env):
    # Prove raw_text IS set on the result, then that it is nowhere on the wire.
    seen = {}
    real = main.answer_question

    def spy(*a, **k):
        res = real(*a, **k)
        seen["raw"] = res.raw_text
        return res

    monkeypatch.setattr(main, "answer_question", spy)
    ask_env(FakeProvider(good_answer()))
    r = post_ask()
    assert seen["raw"]
    assert "raw_text" not in r.text
    assert '"span"' not in r.text  # a field of the model's reply that no wire model carries
    assert FAKE_MODEL not in r.text  # the model name describes our setup


def test_ask_cached_answer_skips_provider(ask_env):
    first = ask_env(FakeProvider(good_answer()))
    assert post_ask().json()["from_cache"] is False
    assert first.calls == 1
    second = ask_env(FakeProvider(error=AssertionError("provider must not be called")))
    r = post_ask()
    assert r.status_code == 200 and r.json()["from_cache"] is True
    assert second.calls == 0


def test_ask_cache_works_from_two_threads(ask_env):
    # The barrier makes the two requests overlap, so FastAPI must serve them on two different
    # threads. A single shared sqlite connection (check_same_thread=True) would raise
    # sqlite3.ProgrammingError there and the request would come back 500.
    prov = ask_env(FakeProvider(good_answer(), barrier=threading.Barrier(2)))
    questions = [ASK_Q, ASK_Q + " दोस्रो"]  # different questions: both miss the cache
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda q: post_ask({"question": q}), questions))
    assert [r.status_code for r in results] == [200, 200]
    assert len(prov.threads) == 2
    check = AnswerCache(main.ANSWER_CACHE_PATH)
    try:
        assert check.count() == 2  # both puts landed
    finally:
        check.close()


PUBLIC_FORBIDDEN = [".env", "env ", "API key", "api key", "LLM_MODEL", "LLM_API_KEY", "LLM_PROVIDER",
                    "AI Studio", "aistudio", FAKE_MODEL, "Traceback", "__cause__", "SECRET-CAUSE"]


@pytest.mark.parametrize(
    ("kind", "status"),
    [
        (ErrorKind.MISSING_CONFIG, 503),
        (ErrorKind.INVALID_KEY, 503),
        (ErrorKind.MODEL_NOT_FOUND, 503),
        (ErrorKind.REGION_BLOCKED, 503),
        (ErrorKind.UNKNOWN, 503),
        (ErrorKind.QUOTA_EXHAUSTED, 429),
    ],
)
def test_ask_llm_error_kinds_map_and_leak_nothing(ask_env, caplog, kind, status):
    try:
        raise RuntimeError("SECRET-CAUSE question echo")
    except RuntimeError as cause:
        err = LLMError(kind, "detail with SECRET-CAUSE")
        err.__cause__ = cause
    ask_env(FakeProvider(error=err))
    with caplog.at_level(logging.DEBUG):
        r = post_ask()
    assert r.status_code == status
    for fix in FIXES.values():
        assert fix not in r.text
    for bad in PUBLIC_FORBIDDEN:
        assert bad not in r.text
    assert "detail" in r.json()
    assert "SECRET-CAUSE" not in caplog.text  # the cause chain is not logged either
    if kind is ErrorKind.QUOTA_EXHAUSTED:
        assert r.headers["Retry-After"] == str(main.RETRY_AFTER_SECONDS)
        body = r.json()
        assert body["retry_after_seconds"] == main.RETRY_AFTER_SECONDS
        # Retrieval succeeded before the quota ran out, so the citizen gets pages to visit.
        assert [h["source_url"] for h in body["help_links"]] == [
            "https://example.invalid/1", "https://example.invalid/2"]
    else:
        assert "Retry-After" not in r.headers


def test_ask_quota_error_escaping_answer_question_is_still_429(ask_env, monkeypatch):
    # Defensive path: a quota LLMError that gets past answer_question is still a 429.
    def boom(*a, **k):
        raise LLMError(ErrorKind.QUOTA_EXHAUSTED)

    monkeypatch.setattr(main, "answer_question", boom)
    r = post_ask()
    assert r.status_code == 429 and r.json()["help_links"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"question": ASK_Q, "mode": "bogus"},
        {"question": ASK_Q, "k": 0},
        {"question": ASK_Q, "k": 10_000},
        {"question": "   "},
    ],
)
def test_ask_input_validation_is_400(ask_env, body):
    prov = ask_env(FakeProvider(good_answer()))
    r = post_ask(body)
    assert r.status_code == 400 and set(r.json()) == {"detail"}
    assert prov.calls == 0


def test_ask_validation_matches_search(fake_retrieve):
    # Same 400 message as /search for the same bad input.
    s = client.get("/search", params={"q": "x", "mode": "bogus"})
    a = client.post("/ask", json={"question": "x", "mode": "bogus"})
    assert s.status_code == a.status_code == 400
    assert s.json() == a.json()


def test_ask_missing_question_is_422():
    assert client.post("/ask", json={}).status_code == 422


def test_ask_db_and_corpus_errors(ask_env, monkeypatch):
    import psycopg

    ask_env(FakeProvider(good_answer()))

    def down(*a, **k):
        raise psycopg.OperationalError(f"could not connect {FAKE_DB_URL}")

    monkeypatch.setattr(rag_ask, "retrieve", down)
    r = post_ask()
    assert r.status_code == 503
    for part in SECRET_PARTS:
        assert part not in r.text

    def empty(*a, **k):
        raise rag_ask.EmptyCorpusError("empty")

    monkeypatch.setattr(rag_ask, "retrieve", empty)
    r2 = post_ask()
    assert r2.status_code == 503
    assert r2.json() != r.json()  # tellable apart


@pytest.mark.parametrize("exc", [RuntimeError("boom " + FAKE_DB_URL), SystemExit("exit " + FAKE_DB_URL)])
def test_ask_unexpected_errors_are_generic_500(ask_env, monkeypatch, exc):
    ask_env(FakeProvider(good_answer()))

    def boom(*a, **k):
        raise exc

    monkeypatch.setattr(rag_ask, "retrieve", boom)
    r = post_ask()
    assert r.status_code == 500
    assert r.json() == {"detail": main._GENERIC_500}
    for bad in [*SECRET_PARTS, "boom", "exit", "Traceback", "__cause__"]:
        assert bad not in r.text


def test_ask_still_answers_when_cache_cannot_open(ask_env, monkeypatch):
    prov = ask_env(FakeProvider(good_answer()))

    def broken(path):
        raise OSError("disk path /secret/dir")

    monkeypatch.setattr(main, "AnswerCache", broken)
    r = post_ask()
    assert r.status_code == 200 and prov.calls == 1
    assert "/secret/dir" not in r.text


# ---------------------------------------------------------------- review fixes: fixed abstain text, length cap


def test_ask_abstention_serves_fixed_message_never_model_reason(ask_env):
    marker = "MODEL-AUTHORED-REASON"
    ask_env(FakeProvider(good_answer(abstained=True, reason=marker)))
    r = post_ask()
    assert r.status_code == 200
    assert marker not in r.text
    assert r.json()["reason"] == main._ABSTAIN_MESSAGE[main.QueryLanguage.NE]


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        (ASK_Q, main.QueryLanguage.NE),
        ("passport kasari banaune", main.QueryLanguage.RN),
        ("How much is the service fee?", main.QueryLanguage.EN),
    ],
)
def test_ask_abstain_message_matches_language(ask_env, question, lang):
    # A CLEAN model abstention (language field matches what code decided) -> the "not covered" text.
    reply = json.dumps({"abstained": True, "language": lang.value, "claims": [],
                        "abstain_reason": "MODEL-AUTHORED-REASON"})
    ask_env(FakeProvider(reply))
    r = post_ask({"question": question})
    assert r.status_code == 200 and r.json()["status"] == "abstained"
    assert r.json()["lang"] == lang.value
    assert r.json()["reason"] == main._ABSTAIN_MESSAGE[lang]
    assert "MODEL-AUTHORED-REASON" not in r.text
    # rn answers in Devanagari, en in English
    assert (r.json()["reason"].isascii()) == (lang is main.QueryLanguage.EN)


def _failing_answer(lang: str) -> str:
    # An attempted answer whose span is not in any source: the validator rejects it (both attempts,
    # since the fake provider returns the same text for the repair call).
    claim = {"text": "सेवा शुल्क रु. १००० लाग्छ", "source_ids": [1], "span": "यो वाक्य कुनै स्रोतमा छैन"}
    return json.dumps({"abstained": False, "language": lang, "claims": [claim], "abstain_reason": None},
                      ensure_ascii=False)


@pytest.mark.parametrize(
    ("question", "lang"),
    [
        (ASK_Q, main.QueryLanguage.NE),
        ("passport kasari banaune", main.QueryLanguage.RN),
        ("How much is the service fee?", main.QueryLanguage.EN),
    ],
)
def test_ask_validation_failure_serves_unverified_text_and_pages(ask_env, question, lang):
    ask_env(FakeProvider(_failing_answer(lang.value)))
    body = post_ask({"question": question}).json()
    assert body["status"] == "abstained" and body["claims"] == [] and body["sources"] == []
    assert body["reason"] == main._UNVERIFIED_MESSAGE[lang]
    assert body["reason"] != main._ABSTAIN_MESSAGE[lang]
    # "pages below" must be real: the distinct retrieved pages, with titles and crawl dates.
    assert [s["source_url"] for s in body["help_links"]] == [
        "https://example.invalid/1", "https://example.invalid/2"]
    assert all(s["title"] and s["crawl_date"] == "2026-10-01" for s in body["help_links"])
    assert body["reason"].isascii() == (lang is main.QueryLanguage.EN)


def test_ask_overlong_question_refused_before_anything_is_spent(ask_env, monkeypatch):
    prov = ask_env(FakeProvider(good_answer()))
    retrievals = []

    def spy(*a, **k):
        retrievals.append(1)  # retrieval is where embedding happens
        return ask_hits()

    monkeypatch.setattr(rag_ask, "retrieve", spy)
    r = post_ask({"question": "क" * 2001})
    assert r.status_code == 422
    assert prov.calls == 0 and retrievals == []
    assert post_ask({"question": "क" * 2000}).status_code == 200  # the bound itself is allowed
