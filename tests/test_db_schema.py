"""Tests for the documents/chunks schema (db/migrations/001_initial_schema.sql) and the
migration runner.

Approach: a throwaway DATABASE (saral_test_<random>), created from the server that
DATABASE_URL points at and dropped in teardown. We chose a separate database over a
temporary schema because the migration creates extensions and indexes, which are
database-level things; a separate database isolates all of it, and the developer's own
`saral` database is never touched.

Each test gets its own connection and everything it does is rolled back in teardown, so one
failing test cannot leave an aborted transaction that breaks the tests after it. Statements
that are expected to fail run inside `conn.transaction()` (a savepoint) so the connection
stays usable afterwards.

If DATABASE_URL is unset or the server is unreachable, the DB tests are skipped, so the
suite still passes on a machine without PostgreSQL. If the server answers but rejects us
(wrong password, missing database, no privilege) they FAIL loudly instead.
"""

import os
import uuid
from datetime import UTC, datetime

import pytest
from dotenv import load_dotenv

from db import migrate
from db.check_db import size_level
from db.migrate import MigrationChecksumError, apply_pending, file_checksum

psycopg = pytest.importorskip("psycopg")
from psycopg import errors
from psycopg.conninfo import conninfo_to_dict, make_conninfo

load_dotenv()

LEVELS = ["federal", "provincial", "district", "local"]
# Fields CLAUDE.md says every document must store (plus our own surrogate key etc.).
REQUIRED_DOCUMENT_COLUMNS = {
    "source_url", "crawl_date", "content_hash", "office_name", "government_level",
    "province", "district", "local_level", "document_type", "language", "is_ocr",
}


# Server-reported problems that mean the environment is BROKEN, not merely absent.
BROKEN_ENV_SQLSTATES = {
    "28P01": "invalid password",
    "28000": "invalid authorization",
    "3D000": "database in DATABASE_URL does not exist",
    "42501": "insufficient privilege (cannot CREATE DATABASE?)",
}


def _classify_connection_failure(exc) -> str:
    """Return "fail" or "skip" for an exception raised while setting up the test database.

    Why: a wrong password used to skip all DB tests while pytest stayed green, so a broken
    DATABASE_URL silently disabled the whole schema suite. We use the sqlstate (stable,
    reported by the server) rather than message text.
    - No sqlstate: the server never answered (refused / timeout / DNS) -> "skip", PostgreSQL
      is simply not running right now.
    - Any sqlstate: the server answered and said no. The known cases are listed above; an
      unknown code is also treated as broken, since a reachable server that errors is
      something the developer should see.
    """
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
        # From here on the database exists, so it must always be dropped (see finally).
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


class _FakeError(Exception):
    """Stand-in for a psycopg error carrying only a sqlstate (no database needed)."""

    def __init__(self, sqlstate):
        super().__init__("fake")
        self.sqlstate = sqlstate


@pytest.mark.parametrize("sqlstate", list(BROKEN_ENV_SQLSTATES))
def test_classify_broken_environment_fails(sqlstate):
    assert _classify_connection_failure(_FakeError(sqlstate)) == "fail"


@pytest.mark.parametrize("sqlstate", [None, ""])
def test_classify_unreachable_server_skips(sqlstate):
    assert _classify_connection_failure(_FakeError(sqlstate)) == "skip"


def test_classify_real_psycopg_error_without_sqlstate_skips():
    # A connection-level error built the way psycopg builds it when nothing answered.
    assert _classify_connection_failure(psycopg.OperationalError("connection refused")) == "skip"


def test_size_levels_warn_does_not_fail_but_limit_does():
    assert size_level(799, 800, 1024) == "PASS"
    assert size_level(800, 800, 1024) == "WARN"  # WARN -> exit code stays 0
    assert size_level(1024, 800, 1024) == "FAIL"


def test_size_defaults_match_neon_free_plan():
    # 1 GB per project; a 309 MB database must be a plain PASS on either target.
    from db.check_db import DEFAULT_LIMIT_MB, DEFAULT_WARN_MB

    assert (DEFAULT_WARN_MB, DEFAULT_LIMIT_MB) == (800, 1024)
    assert size_level(308.6, DEFAULT_WARN_MB, DEFAULT_LIMIT_MB) == "PASS"


def _insert_document(conn, url="https://example.invalid/a", **overrides):
    # All values are fake placeholders, not real offices or facts.
    values = {
        "source_url": url, "crawl_date": datetime.now(UTC), "content_hash": "hash",
        "office_name": "TEST_OFFICE", "government_level": "federal", "province": None,
        "document_type": "TEST_TYPE", "language": "ne",
    }
    values.update(overrides)
    cols = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    return conn.execute(
        f"INSERT INTO documents ({cols}) VALUES ({marks}) RETURNING id", list(values.values())
    ).fetchone()[0]


def _insert_chunk(conn, doc_id, index=0, text="TEST", embedding=None, **overrides):
    values = {
        "document_id": doc_id, "chunk_index": index, "text": text, "embedding": embedding,
        "government_level": "federal", "language": "ne",
        "source_url": "https://example.invalid/a", "crawl_date": datetime.now(UTC),
        "office_name": "TEST_OFFICE",
    }
    values.update(overrides)
    cols = ", ".join(values)
    marks = ", ".join("%s::halfvec" if k == "embedding" else "%s" for k in values)
    return conn.execute(
        f"INSERT INTO chunks ({cols}) VALUES ({marks}) RETURNING id", list(values.values())
    ).fetchone()[0]


def _vec(*leading):
    """A 1024-dim vector string starting with `leading`, zero elsewhere."""
    return "[" + ",".join(str(x) for x in (list(leading) + [0] * 1024)[:1024]) + "]"


def test_documents_has_all_mandated_columns(conn):
    cols = {
        r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='documents'"
        )
    }
    assert REQUIRED_DOCUMENT_COLUMNS <= cols
    assert "updated_at" not in cols  # dropped: nothing would ever update it


def test_chunks_carry_ocr_flag_and_document_type(conn):
    cols = {
        r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='chunks'"
        )
    }
    assert {"is_ocr", "document_type"} <= cols


@pytest.mark.parametrize("level", LEVELS)
def test_valid_government_levels_accepted(conn, level):
    # Passes if no exception is raised: the CHECK accepts the value. Provincial needs a
    # province (separate constraint), so give one to every level.
    _insert_document(conn, url=f"https://example.invalid/{level}", government_level=level,
                     province="TEST_PROVINCE")


def test_invalid_government_level_rejected(conn):
    with pytest.raises(errors.CheckViolation), conn.transaction():
        _insert_document(conn, government_level="galactic")


@pytest.mark.parametrize("language", ["ne", "en", "mixed"])
def test_valid_languages_accepted(conn, language):
    _insert_document(conn, language=language)  # passes if no exception is raised


@pytest.mark.parametrize("bad", [{"language": "unknown"}, {"office_name": ""}])
def test_document_check_constraints_reject_junk(conn, bad):
    with pytest.raises(errors.CheckViolation), conn.transaction():
        _insert_document(conn, **bad)


def test_provincial_document_requires_province(conn):
    with pytest.raises(errors.CheckViolation), conn.transaction():
        _insert_document(conn, government_level="provincial", province=None)
    _insert_document(conn, government_level="provincial", province="TEST_PROVINCE")


def test_chunk_check_constraints_reject_junk(conn):
    doc_id = _insert_document(conn)
    for bad in ({"language": "unknown"}, {"office_name": ""},
                {"government_level": "provincial", "province": None}):
        with pytest.raises(errors.CheckViolation), conn.transaction():
            _insert_chunk(conn, doc_id, **bad)


def test_document_type_may_be_null(conn):
    # NULL means "not yet classified". Passes if no exception is raised.
    _insert_document(conn, document_type=None)


def test_office_name_not_null(conn):
    with pytest.raises(errors.NotNullViolation), conn.transaction():
        _insert_document(conn, office_name=None)


def test_source_url_unique(conn):
    _insert_document(conn, url="https://example.invalid/dup")
    with pytest.raises(errors.UniqueViolation), conn.transaction():
        _insert_document(conn, url="https://example.invalid/dup")


def test_chunk_index_unique_per_document(conn):
    doc_id = _insert_document(conn)
    _insert_chunk(conn, doc_id, 0)
    with pytest.raises(errors.UniqueViolation), conn.transaction():
        _insert_chunk(conn, doc_id, 0)
    _insert_chunk(conn, doc_id, 1)  # a different index is fine


def test_content_hash_is_not_unique(conn):
    # Dedup policy is step 010's decision, so two URLs may share a hash for now.
    # Passes if no exception is raised.
    _insert_document(conn, url="https://example.invalid/h1")
    _insert_document(conn, url="https://example.invalid/h2")


def test_delete_document_cascades_to_chunks(conn):
    doc_id = _insert_document(conn)
    _insert_chunk(conn, doc_id)
    conn.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
    n = conn.execute("SELECT count(*) FROM chunks WHERE document_id = %s", (doc_id,)).fetchone()[0]
    assert n == 0


def test_embedding_accepts_1024_and_rejects_wrong_dimension(conn):
    doc_id = _insert_document(conn)
    _insert_chunk(conn, doc_id, 0, embedding=_vec(0.5))
    with pytest.raises(psycopg.Error), conn.transaction():
        _insert_chunk(conn, doc_id, 1, embedding="[" + ",".join(["0.5"] * 10) + "]")


def test_vector_search_returns_nearest_first(conn):
    # Behaviour, not index definitions: cosine distance (<=>) must order nearest first.
    doc_id = _insert_document(conn)
    ids = {
        "near": _insert_chunk(conn, doc_id, 0, embedding=_vec(1, 0)),
        "middle": _insert_chunk(conn, doc_id, 1, embedding=_vec(1, 1)),
        "far": _insert_chunk(conn, doc_id, 2, embedding=_vec(0, 1)),
    }
    rows = conn.execute(
        "SELECT id FROM chunks ORDER BY embedding <=> %s::halfvec", (_vec(1, 0),)
    ).fetchall()
    assert [r[0] for r in rows] == [ids["near"], ids["middle"], ids["far"]]


def test_text_search_tsv_is_generated_and_indexed(conn):
    # Migration 004: the tsvector is derived by Postgres from text_search, never written.
    doc_id = _insert_document(conn)
    chunk_id = _insert_chunk(conn, doc_id, 0)
    conn.execute("UPDATE chunks SET text_search = 'passport fee' WHERE id = %s", (chunk_id,))
    got = conn.execute(
        "SELECT text_search_tsv @@ plainto_tsquery('simple', 'passport') "
        "FROM chunks WHERE id = %s", (chunk_id,)
    ).fetchone()[0]
    assert got is True  # the generated column followed the UPDATE
    indexes = {r[0] for r in conn.execute("SELECT indexname FROM pg_indexes WHERE tablename='chunks'")}
    assert "idx_chunks_text_search_tsv" in indexes
    assert "idx_chunks_text_search_fts" not in indexes  # dropped by 004
    with pytest.raises(errors.GeneratedAlways), conn.transaction():
        conn.execute("UPDATE chunks SET text_search_tsv = to_tsvector('x') WHERE id = %s", (chunk_id,))


def test_simple_fulltext_search_matches_devanagari(conn):
    # Behaviour of the 'simple' config on Nepali text (config behaviour only, not an index).
    doc_id = _insert_document(conn)
    _insert_chunk(conn, doc_id, 0, text="नेपाल सरकार सेवा प्रवाह")
    _insert_chunk(conn, doc_id, 1, text="TEST unrelated text")
    rows = conn.execute(
        "SELECT chunk_index FROM chunks "
        "WHERE to_tsvector('simple', text) @@ plainto_tsquery('simple', 'सरकार')"
    ).fetchall()
    assert [r[0] for r in rows] == [0]


def test_devanagari_round_trips_unchanged(conn):
    text = "नेपाल सरकार सेवा प्रवाह ०१२३"
    doc_id = _insert_document(conn)
    chunk_id = _insert_chunk(conn, doc_id, text=text)
    got = conn.execute("SELECT text FROM chunks WHERE id = %s", (chunk_id,)).fetchone()[0]
    assert got == text


# --- migration runner -------------------------------------------------------------------


def test_migrations_are_recorded_and_rerun_is_noop(conn):
    assert apply_pending(conn) == []
    row = conn.execute("SELECT checksum FROM schema_migrations").fetchone()
    assert row is not None and len(row[0]) == 64  # SHA-256 hex


def _table_exists(conn, name):
    return conn.execute("SELECT to_regclass(%s)", (name,)).fetchone()[0] is not None


def test_failed_migration_rolls_back_everything(conn, tmp_path):
    # The runner's headline property: a failure leaves no partial objects and no record.
    (tmp_path / "900_bad.sql").write_text(
        "CREATE TABLE rollback_probe (id int);\nSELECT 1/0;\n", encoding="utf-8"
    )
    with pytest.raises(psycopg.Error):
        apply_pending(conn, tmp_path)
    assert not _table_exists(conn, "rollback_probe")
    n = conn.execute(
        "SELECT count(*) FROM schema_migrations WHERE filename = '900_bad.sql'"
    ).fetchone()[0]
    assert n == 0


def test_edited_applied_migration_is_detected(conn, tmp_path):
    path = tmp_path / "901_probe.sql"
    path.write_text("CREATE TABLE IF NOT EXISTS checksum_probe (id int);\n", encoding="utf-8")
    assert apply_pending(conn, tmp_path) == ["901_probe.sql"]
    assert apply_pending(conn, tmp_path) == []  # unchanged file: fine

    path.write_text("CREATE TABLE IF NOT EXISTS checksum_probe (id int, x int);\n", encoding="utf-8")
    with pytest.raises(MigrationChecksumError, match="901_probe.sql"):
        apply_pending(conn, tmp_path)
    conn.execute("DELETE FROM schema_migrations WHERE filename = '901_probe.sql'")
    conn.execute("DROP TABLE checksum_probe")
    conn.commit()


def test_checksum_ignores_line_ending_differences(tmp_path):
    lf, crlf = tmp_path / "a.sql", tmp_path / "b.sql"
    lf.write_bytes(b"SELECT 1;\nSELECT 2;\n")
    crlf.write_bytes(b"SELECT 1;\r\nSELECT 2;\r\n")
    assert file_checksum(lf) == file_checksum(crlf)


# --- target selection: pure logic, no database, no network -----------------------------------
# These guard rails exist because load_chunks TRUNCATEs and Neon's free plan has no restore.
NEON_DIRECT = "ep-fake-host-a1b2c3d4.ap-southeast-1.aws.neon.tech"
NEON_POOLER = "ep-fake-host-a1b2c3d4-pooler.ap-southeast-1.aws.neon.tech"


def _url(host: str, password: str = "SUPERSECRETPW") -> str:
    return f"postgresql://someuser:{password}@{host}/neondb?sslmode=require"


@pytest.fixture
def no_dotenv(monkeypatch):
    # get_database_url() calls load_dotenv(); stop it pulling in the developer's real .env.
    monkeypatch.setattr(migrate, "load_dotenv", lambda *a, **k: None)


def test_target_env_var_mapping():
    assert migrate.TARGET_ENV_VARS == {"local": "DATABASE_URL", "hosted": "HOSTED_DATABASE_URL"}


def test_get_target_url_reads_the_mapped_variable(monkeypatch, no_dotenv):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u@localhost/local_db")
    monkeypatch.setenv("HOSTED_DATABASE_URL", _url(NEON_DIRECT))
    assert migrate.get_target_url("local") == "postgresql://u@localhost/local_db"
    assert migrate.get_target_url("hosted") == _url(NEON_DIRECT)


def test_get_database_url_names_the_unset_variable(monkeypatch, no_dotenv):
    monkeypatch.delenv("HOSTED_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="HOSTED_DATABASE_URL is not set"):
        migrate.get_database_url("HOSTED_DATABASE_URL")


def test_get_database_url_default_is_still_database_url(monkeypatch, no_dotenv):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u@localhost/x")
    assert migrate.get_database_url() == "postgresql://u@localhost/x"


def test_guard_accepts_neon_direct_host_for_hosted():
    migrate.check_target_host(_url(NEON_DIRECT), "hosted")  # must not raise


def test_guard_refuses_pooler_host_for_hosted():
    with pytest.raises(SystemExit, match="pooler"):
        migrate.check_target_host(_url(NEON_POOLER), "hosted")


def test_guard_refuses_localhost_for_hosted():
    with pytest.raises(SystemExit, match="neon.tech"):
        migrate.check_target_host(_url("localhost"), "hosted")


def test_guard_refuses_neon_host_for_local():
    # The wipe-the-wrong-database case: local target but the URL points at Neon.
    with pytest.raises(SystemExit, match="Neon"):
        migrate.check_target_host(_url(NEON_DIRECT), "local")


def test_guard_accepts_localhost_for_local():
    migrate.check_target_host(_url("localhost"), "local")  # must not raise


@pytest.mark.parametrize("host", [NEON_DIRECT, NEON_POOLER, "localhost"])
@pytest.mark.parametrize("target", ["local", "hosted"])
def test_guard_message_never_contains_the_password(host, target):
    try:
        migrate.check_target_host(_url(host), target)
    except SystemExit as exc:
        message = str(exc.code)
        assert "SUPERSECRETPW" not in message
        assert "someuser" not in message
        assert host in message  # it does name the host, so the operator can see what was wrong


def test_guard_handles_unparsable_url_without_echoing_it():
    with pytest.raises(SystemExit) as info:
        migrate.check_target_host("not a url SUPERSECRETPW", "hosted")
    assert "SUPERSECRETPW" not in str(info.value.code)
