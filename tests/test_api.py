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
    assert fake_retrieve == [("x", 5, "vector")]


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
