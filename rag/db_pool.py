"""Client-side connection pool for the API's READ-ONLY paths (step 017b-6b).

Why: on hosted Neon a new connection + first query costs ~706 ms (TLS + auth) at ~125 ms RTT;
a reused connection pays only the query. A separate module (not rag/search.py) keeps the
psycopg_pool import out of the CLI and eval, which keep using rag.search._connect unchanged.

This is a pool on the DIRECT connection string. Never point it at Neon's -pooler endpoint
(CLAUDE.md): PgBouncer drops session-level settings.
"""

from __future__ import annotations

from psycopg_pool import ConnectionPool

# Free tier, one process: one warm connection, a few for concurrent requests.
MIN_SIZE, MAX_SIZE = 1, 4
# psycopg_pool only trims idle connections ABOVE min_size, so this does NOT retire the one warm
# connection: it can go stale across Neon's 5-minute scale-to-zero. The retry in
# run_read_with_retry is what covers that; this just trims extra connections.
MAX_IDLE_SECONDS = 240
# Waiting for a free connection. Short, so a saturated or dead database surfaces as the existing
# 503 (PoolTimeout is a psycopg.OperationalError) rather than hanging the request.
CHECKOUT_TIMEOUT_SECONDS = 10
CONNECT_TIMEOUT_SECONDS = 15


def run_read_with_retry(pool, work):
    """Run work(conn) on a pooled connection; on a dropped connection retry ONCE on a fresh one.

    READ-ONLY work only: never use this for writes. The pool discards the broken connection, so
    the second checkout is new. PoolTimeout (database saturated or down) is not retried: a second
    wait would only double the delay."""
    import psycopg
    from psycopg_pool import PoolTimeout

    for attempt in (1, 2):
        try:
            with pool.connection() as conn:
                return work(conn)
        except PoolTimeout:
            raise
        except psycopg.OperationalError:
            if attempt == 2:
                raise


def configure_connection(conn) -> None:
    """Run once per NEW physical connection, before it is handed out."""
    from pgvector.psycopg import register_vector

    from rag.search import _VECTOR_REGISTERED

    # Same safety as rag.search._connect: Postgres itself rejects writes on this connection.
    # Must be set before any transaction starts.
    conn.read_only = True
    # Registering asks the server for type OIDs (slow on hosted), so do it once here, then tell
    # vector_search_many it need not repeat it.
    register_vector(conn)
    _VECTOR_REGISTERED.add(conn)
    # The lookup opened a transaction; the pool requires the connection to be idle.
    conn.commit()


def make_pool(target: str) -> ConnectionPool:
    """Build (but do not open) the pool. Call .open() at startup and .close() at shutdown."""
    from db.migrate import get_target_url  # also runs the host guard

    return ConnectionPool(
        get_target_url(target),
        min_size=MIN_SIZE,
        max_size=MAX_SIZE,
        max_idle=MAX_IDLE_SECONDS,
        timeout=CHECKOUT_TIMEOUT_SECONDS,
        configure=configure_connection,
        kwargs={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
        open=False,
    )
