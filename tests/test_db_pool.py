"""Connection reuse in the API (step 017b-6b). Everything but the last test runs offline."""

from __future__ import annotations

import contextlib
import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from api import main
from rag import ask
from rag.search import Hit
from tests.conftest import _fail_or_skip


def _hit() -> Hit:
    import datetime

    return Hit(1, 0.9, "t", "https://example.invalid/a", None, datetime.date(2026, 1, 1),
               "office", None, None, None, False, "ne", 0, 5)


class FakePool:
    """Stands in for ConnectionPool: counts checkouts, hands out a marker connection."""

    def __init__(self):
        self.checkouts = 0

    @contextlib.contextmanager
    def connection(self):
        self.checkouts += 1
        yield object()


@pytest.fixture
def offline_retrieve(monkeypatch):
    """No embedding model, no cache file, no database: retrieve() reaches only the search."""

    class _Cache:
        def close(self):
            pass

    monkeypatch.setattr(ask, "VectorCache", lambda path: _Cache())
    monkeypatch.setattr(ask, "_needs_backend", lambda t, c: False)
    monkeypatch.setattr(ask, "embed_queries", lambda texts, backend=None, cache=None: [[0.0]] * len(texts))

    def boom(target):
        raise AssertionError("_connect must not be used when a pool is given")

    monkeypatch.setattr(ask, "_connect", boom)


def test_pooled_retrieve_uses_the_pool_not_connect(monkeypatch, offline_retrieve):
    monkeypatch.setattr(ask, "vector_search", lambda conn, vec, k, exact=False: [_hit()])
    pool = FakePool()
    assert ask.retrieve("q", mode="vector", pool=pool) == [_hit()]
    assert pool.checkouts == 1


def test_retry_once_then_success(monkeypatch, offline_retrieve):
    calls = []

    def flaky(conn, vec, k, exact=False):
        calls.append(1)
        if len(calls) == 1:
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        return [_hit()]

    monkeypatch.setattr(ask, "vector_search", flaky)
    pool = FakePool()
    assert ask.retrieve("q", mode="vector", pool=pool) == [_hit()]
    assert pool.checkouts == 2  # a fresh checkout for the second attempt


def test_second_failure_propagates_after_exactly_two_attempts(monkeypatch, offline_retrieve):
    def dead(conn, vec, k, exact=False):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr(ask, "vector_search", dead)
    pool = FakePool()
    with pytest.raises(psycopg.OperationalError):
        ask.retrieve("q", mode="vector", pool=pool)
    assert pool.checkouts == 2


def test_pool_timeout_is_not_retried(monkeypatch, offline_retrieve):
    from psycopg_pool import PoolTimeout

    class Busy(FakePool):
        @contextlib.contextmanager
        def connection(self):
            self.checkouts += 1
            raise PoolTimeout("busy")
            yield  # pragma: no cover

    pool = Busy()
    with pytest.raises(PoolTimeout):
        ask.retrieve("q", mode="vector", pool=pool)
    assert pool.checkouts == 1


def test_api_returns_the_existing_503_when_both_attempts_fail(monkeypatch, offline_retrieve):
    def dead(conn, vec, k, exact=False):
        raise psycopg.OperationalError("secret-host-name")

    monkeypatch.setattr(ask, "vector_search", dead)
    monkeypatch.setattr(main, "_pool", FakePool())
    r = TestClient(main.app, raise_server_exceptions=False).get("/search", params={"q": "x", "mode": "vector"})
    assert r.status_code == 503
    assert r.json() == {"detail": main._UNAVAILABLE}


def test_health_retries_once_on_a_stale_pooled_connection(monkeypatch):
    attempts = []

    class Conn:
        def execute(self, sql):
            attempts.append(1)
            if len(attempts) == 1:
                raise psycopg.OperationalError("server closed the connection unexpectedly")
            return self

        def fetchone(self):
            return (7,)

    class Pool(FakePool):
        @contextlib.contextmanager
        def connection(self):
            self.checkouts += 1
            yield Conn()

    pool = Pool()
    monkeypatch.setattr(main, "_pool", pool)
    r = TestClient(main.app, raise_server_exceptions=False).get("/health")
    assert r.status_code == 200
    assert pool.checkouts == 2


def test_report_write_path_is_never_retried(monkeypatch):
    calls = []

    def failing(report):
        calls.append(1)
        raise psycopg.OperationalError("down")

    monkeypatch.setattr(main, "_store_report", failing)
    monkeypatch.setattr(main, "_report_retry_after", lambda key: 0)
    r = TestClient(main.app, raise_server_exceptions=False).post(
        "/report", json={"reason": "outdated", "details": "x", "page": "/x", "lang": "en"}
    )
    assert r.status_code == 503
    assert len(calls) == 1  # one attempt: writes are never retried


@pytest.mark.parametrize("hits_found, expect_check", [([_hit()], False), ([], True)])
def test_emptiness_is_checked_only_on_zero_hits(monkeypatch, offline_retrieve, hits_found, expect_check):
    checked = []
    monkeypatch.setattr(ask, "vector_search", lambda conn, vec, k, exact=False: hits_found)
    monkeypatch.setattr(ask, "chunks_table_is_empty", lambda conn: checked.append(1) or True)
    if expect_check:
        with pytest.raises(ask.EmptyCorpusError):
            ask.retrieve("q", mode="vector", pool=FakePool())
    else:
        ask.retrieve("q", mode="vector", pool=FakePool())
    assert bool(checked) is expect_check


def test_zero_hits_on_a_non_empty_table_returns_empty_list(monkeypatch, offline_retrieve):
    monkeypatch.setattr(ask, "vector_search", lambda conn, vec, k, exact=False: [])
    monkeypatch.setattr(ask, "chunks_table_is_empty", lambda conn: False)
    assert ask.retrieve("q", mode="vector", pool=FakePool()) == []


def test_lifespan_opens_and_closes_the_pool(monkeypatch):
    events = []

    class Spy:
        def open(self, wait=True):
            events.append(("open", wait))

        def close(self):
            events.append("close")

    monkeypatch.setattr(main, "_make_pool", lambda: Spy())
    with TestClient(main.app):
        assert main._pool is not None
        assert events == [("open", False)]
    assert events == [("open", False), "close"]
    assert main._pool is None


def test_lifespan_survives_pool_creation_failure(monkeypatch):
    def broken():
        raise SystemExit("host guard message")

    monkeypatch.setattr(main, "_make_pool", broken)
    with TestClient(main.app):
        assert main._pool is None  # falls back to per-request connections


def test_pooled_connection_is_read_only_and_survives_a_closed_connection():
    """Needs the local Postgres (DATABASE_URL); skipped otherwise."""
    from psycopg_pool import ConnectionPool

    from rag.db_pool import configure_connection

    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set; skipping database tests.")
    try:
        pool = ConnectionPool(url, min_size=1, max_size=2, configure=configure_connection,
                              kwargs={"connect_timeout": 5}, open=False)
        pool.open(wait=True, timeout=10)
    except Exception as exc:  # noqa: BLE001
        _fail_or_skip(exc, "Cannot connect to PostgreSQL")
    try:
        with pool.connection() as conn, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("CREATE TABLE saral_pool_should_not_exist (i int)")
        # Kill the physical connection behind the pool, then retrieve through the retry path.
        with pool.connection() as conn:
            conn.close()
        calls = []

        def first_use(conn, *a, **k):
            calls.append(1)
            return conn.execute("SELECT 1").fetchone()[0]

        for attempt in (1, 2):
            try:
                with pool.connection() as conn:
                    assert first_use(conn) == 1
                break
            except psycopg.OperationalError:
                if attempt == 2:
                    raise
        assert calls
    finally:
        pool.close()
