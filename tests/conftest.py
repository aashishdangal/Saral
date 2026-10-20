"""Shared database test helpers.

Canonical home for the connection-failure rule and the throwaway-database fixture. These are
copies of the originals in tests/test_db_schema.py (left untouched; migrating that module and
tests/test_load_chunks.py is a separate chore). A same-named fixture in a test module shadows
the one here, so nothing existing changes behaviour.

Rule: an unreachable server SKIPS (PostgreSQL simply is not running); a server that answers
and rejects us FAILS loudly (a broken DATABASE_URL must not silently disable the suite).
"""

import os
import uuid

import pytest
from dotenv import load_dotenv

from db.migrate import apply_pending

psycopg = pytest.importorskip("psycopg")
from psycopg.conninfo import conninfo_to_dict, make_conninfo

load_dotenv()

# Server-reported problems that mean the environment is BROKEN, not merely absent.
BROKEN_ENV_SQLSTATES = {
    "28P01": "invalid password",
    "28000": "invalid authorization",
    "3D000": "database in DATABASE_URL does not exist",
    "42501": "insufficient privilege (cannot CREATE DATABASE?)",
}


def _classify_connection_failure(exc) -> str:
    """"fail" if the server answered with a sqlstate, "skip" if it never answered."""
    return "fail" if getattr(exc, "sqlstate", None) else "skip"


def _fail_or_skip(exc, what: str):
    reason = f"{what}: {str(exc).splitlines()[0]}"
    if _classify_connection_failure(exc) == "fail":
        hint = BROKEN_ENV_SQLSTATES.get(exc.sqlstate, "server rejected the request")
        pytest.fail(f"{reason} [{exc.sqlstate}: {hint}] - fix DATABASE_URL / role.", pytrace=False)
    pytest.skip(f"{reason} (PostgreSQL not reachable; skipping database tests)")


@pytest.fixture(scope="module")
def test_db_url():
    """Create a throwaway database with the migrations applied; drop it afterwards."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set; skipping database tests.")
    name = f"saral_test_{uuid.uuid4().hex[:10]}"
    try:
        admin = psycopg.connect(url, autocommit=True, connect_timeout=5)
    except psycopg.Error as exc:
        _fail_or_skip(exc, "Cannot connect to PostgreSQL")
    try:
        try:
            admin.execute(f'CREATE DATABASE "{name}"')
        except psycopg.Error as exc:
            _fail_or_skip(exc, "Cannot create a throwaway database")
        try:
            test_url = make_conninfo(url, dbname=name)
            assert conninfo_to_dict(test_url)["dbname"] == name  # never the real database
            with psycopg.connect(test_url) as setup:
                apply_pending(setup)
            yield test_url
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        admin.close()


@pytest.fixture
def conn(test_db_url):
    """A fresh connection per test; whatever the test did is rolled back afterwards."""
    c = psycopg.connect(test_db_url)
    try:
        yield c
    finally:
        c.rollback()
        c.close()
