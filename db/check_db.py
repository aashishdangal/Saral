"""Database health and verification report.

    python -m db.check_db [--target local|hosted] [--max-mb 800] [--limit-mb 1024]

Prints PASS/WARN/FAIL lines; exits 1 only if something FAILs (WARN does not fail).
Never prints the DATABASE_URL or password.

Size levels: below --max-mb is PASS, from --max-mb up to --limit-mb is WARN, at or above
--limit-mb is FAIL. The 800/1024 MB defaults (Neon's 1 GB free limit) apply to both targets.
Going over the warning level must not make the script exit non-zero (that would train us
to ignore it). Use --max-mb / --limit-mb to set a different budget.
"""

from __future__ import annotations

import argparse
import sys

from db.migrate import TARGET_ENV_VARS, get_target_url

MB = 1024 * 1024
# 1 GB (1024 MB) is Neon's free-plan per-project limit. Warning at 800 MB leaves the same
# ~20% headroom the old 400/500 pair (Supabase's 500 MB cap) did. Applied to BOTH targets:
# local mirrors what gets uploaded to hosted, so it is measured against the same budget.
DEFAULT_WARN_MB = 800
DEFAULT_LIMIT_MB = 1024

EXPECTED_TABLES = ["documents", "chunks", "schema_migrations"]
EXPECTED_INDEXES = [
    "idx_documents_content_hash",
    "chunks_document_id_chunk_index_key",
    "idx_chunks_text_search_fts",
    "idx_chunks_embedding_hnsw",
    "idx_chunks_location",
    "idx_chunks_local_level",
]

_failures = 0


def report(level: str, message: str) -> None:
    """level is PASS, WARN or FAIL. Only FAIL affects the exit code."""
    global _failures
    if level == "FAIL":
        _failures += 1
    print(f"{level:5} {message}")


def ok(condition: bool, message: str) -> None:
    report("PASS" if condition else "FAIL", message)


def size_level(total_mb: float, warn_mb: float, limit_mb: float) -> str:
    if total_mb >= limit_mb:
        return "FAIL"
    return "WARN" if total_mb >= warn_mb else "PASS"


def check_size(conn, warn_mb: float, limit_mb: float) -> None:
    total_mb = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0] / MB
    level = size_level(total_mb, warn_mb, limit_mb)
    note = {
        "PASS": "",
        "WARN": f" - over the {warn_mb:g} MB budget (hosted limit {limit_mb:g} MB)",
        "FAIL": f" - OVER the {limit_mb:g} MB limit",
    }[level]
    report(level, f"database size {total_mb:.1f} MB (warn at {warn_mb:g}, limit {limit_mb:g}){note}")
    # Table totals include their indexes and TOAST, which is what counts against the quota.
    print("      largest tables (including indexes):")
    for name, size in conn.execute(
        """SELECT c.relname, pg_total_relation_size(c.oid)
           FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE c.relkind = 'r' AND n.nspname = 'public'
           ORDER BY 2 DESC LIMIT 5"""
    ).fetchall():
        print(f"        {name}: {size / MB:.2f} MB")
    # Index size is what most often blows a small budget (HNSW and GIN are large).
    print("      largest indexes:")
    for name, table, size in conn.execute(
        """SELECT i.relname, t.relname, pg_relation_size(i.oid)
           FROM pg_index x
           JOIN pg_class i ON i.oid = x.indexrelid
           JOIN pg_class t ON t.oid = x.indrelid
           JOIN pg_namespace n ON n.oid = t.relnamespace
           WHERE n.nspname = 'public'
           ORDER BY 3 DESC LIMIT 8"""
    ).fetchall():
        print(f"        {name} (on {table}): {size / MB:.2f} MB")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Saral database health and size report.")
    parser.add_argument("--max-mb", type=float, default=DEFAULT_WARN_MB,
                        help="size budget in MB; at or above this the report WARNs")
    parser.add_argument("--limit-mb", type=float, default=DEFAULT_LIMIT_MB,
                        help="hard limit in MB; at or above this the report FAILs")
    parser.add_argument("--target", choices=sorted(TARGET_ENV_VARS), default="local",
                        help="which database to check (default: local)")
    args = parser.parse_args(argv)

    import psycopg
    from pgvector import HalfVector
    from pgvector.psycopg import register_vector

    url = get_target_url(args.target)  # host guard runs first; messages never show the URL
    print(f"Target: {args.target}")
    try:
        conn = psycopg.connect(url)
    except psycopg.OperationalError as exc:
        report("FAIL", f"connect: {str(exc).splitlines()[0]}")
        return 1

    with conn:
        db, user = conn.execute("SELECT current_database(), current_user").fetchone()
        report("PASS", f"connected to database '{db}' as user '{user}'")

        ver = conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
        ok(ver is not None, f"pgvector {ver[0]}" if ver else "pgvector extension missing")
        trgm = conn.execute("SELECT 1 FROM pg_extension WHERE extname='pg_trgm'").fetchone()
        ok(trgm is not None, "pg_trgm extension present")

        tables = {
            r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        }
        for t in EXPECTED_TABLES:
            ok(t in tables, f"table {t}")
        indexes = {
            r[0] for r in conn.execute("SELECT indexname FROM pg_indexes WHERE schemaname='public'")
        }
        for i in EXPECTED_INDEXES:
            ok(i in indexes, f"index {i}")

        # Real round trip through the Python adapter, in a temp table so nothing is kept.
        try:
            register_vector(conn)
            conn.execute("CREATE TEMP TABLE _rt (v halfvec(1024))")
            conn.execute("INSERT INTO _rt VALUES (%s)", (HalfVector([0.5] * 1024),))
            got = conn.execute("SELECT v FROM _rt").fetchone()[0]
            ok(len(got.to_list()) == 1024, "halfvec(1024) round trip through adapter")
        except psycopg.Error as exc:
            report("FAIL", f"halfvec round trip: {exc}")

        check_size(conn, args.max_mb, args.limit_mb)

    print("No failures." if _failures == 0 else f"{_failures} check(s) FAILED.")
    return 0 if _failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
