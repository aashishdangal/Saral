"""Tests for db/load_chunks.py (step 013b).

Two kinds:
  * pure-logic tests on small hand-built chunk dicts: no database, no model;
  * one DB-backed test on a throwaway database (saral_test_<random>), following
    tests/test_db_schema.py: skipped if DATABASE_URL is unset or the server is down, FAILING
    loudly on a bad password or missing privilege. The developer's `saral` database is never
    touched.

All names, URLs and text below are fake placeholders, not real offices or facts.
"""

import json
import os
import uuid

import pytest
from dotenv import load_dotenv

from db import load_chunks as lc
from db.migrate import apply_pending
from rag.embed_run import VectorCache, cache_key, embed_text
from rag.embeddings import EMBEDDING_DIM, MODEL_NAME, MODEL_REVISION
from tests.test_db_schema import _fail_or_skip

psycopg = pytest.importorskip("psycopg")
from psycopg.conninfo import conninfo_to_dict, make_conninfo

load_dotenv()


def make_chunk(url="https://example.invalid/a", index=0, text="TEST text", **over):
    chunk = {
        "content_hash": "hash-" + url, "source_url": url, "chunk_index": index, "text": text,
        "token_count": 3, "title": "TEST title", "crawl_date": "2026-10-16T19:08:20+00:00",
        "office_name_ne": "TEST_OFFICE_NE", "office_name_en": "TEST_OFFICE_EN",
        "government_level": "federal", "province": None, "district": None, "local_level": None,
        "document_type": None, "language": "ne", "is_ocr": False, "embed_prefix": None,
        "citation_urls": [url], "site": "example.invalid",
    }
    chunk.update(over)
    return chunk


def fake_vector(seed: int) -> list[float]:
    """A 1024-dim vector with one dominant coordinate, so different seeds are far apart."""
    vec = [0.001] * EMBEDDING_DIM
    vec[seed] = 1.0
    return vec


def make_cache(tmp_path, chunks, dim=EMBEDDING_DIM):
    """One fake vector per DISTINCT embedded string, like the real cache (shared strings
    share a vector)."""
    cache = VectorCache(tmp_path / "cache.sqlite")
    rows = {}
    for chunk in chunks:
        key = cache_key(embed_text(chunk))
        rows.setdefault(key, fake_vector(len(rows))[:dim])
    rows = list(rows.items())
    cache.put_many(rows, MODEL_NAME, MODEL_REVISION)
    return cache


# --- pure logic ------------------------------------------------------------------------------
def test_grouping_makes_one_group_per_document():
    kept = [make_chunk("https://x.invalid/a", 0), make_chunk("https://x.invalid/a", 1),
            make_chunk("https://x.invalid/b", 0)]
    groups = lc.group_documents(kept)
    assert sorted(len(g) for g in groups.values()) == [1, 2]
    assert len(lc.document_rows(kept)) == 2
    assert lc.verify_chunks(kept) == []


def test_hash_to_two_urls_is_caught():
    kept = [make_chunk("https://x.invalid/a", content_hash="same"),
            make_chunk("https://x.invalid/b", content_hash="same")]
    problems = lc.verify_chunks(kept)
    assert any("content_hash" in p and "more than one source_url" in p for p in problems)


def test_url_with_two_hashes_is_caught():
    kept = [make_chunk("https://x.invalid/a", 0, content_hash="h1"),
            make_chunk("https://x.invalid/a", 1, content_hash="h2")]
    assert any("more than one content_hash" in p for p in lc.verify_chunks(kept))


def test_intra_document_disagreement_is_caught():
    kept = [make_chunk(index=0, crawl_date="2026-10-16T00:00:00+00:00"),
            make_chunk(index=1, crawl_date="2026-10-17T00:00:00+00:00")]
    problems = lc.verify_chunks(kept)
    assert any("disagree" in p and "crawl_date" in p for p in problems)


def test_non_contiguous_chunk_index_is_caught():
    kept = [make_chunk(index=0), make_chunk(index=2)]
    assert any("0..n-1" in p for p in lc.verify_chunks(kept))


def test_repeated_chunk_index_is_caught():
    kept = [make_chunk(index=0), make_chunk(index=0)]
    assert any("0..n-1" in p for p in lc.verify_chunks(kept))


def test_nul_in_text_is_caught():
    problems = lc.verify_chunks([make_chunk(text="lost\x00char")])
    assert any("NUL" in p and "(text)" in p for p in problems)


def test_nul_in_another_field_and_in_a_list_is_caught():
    problems = lc.verify_chunks([
        make_chunk("https://x.invalid/a", title="bad\x00title"),
        make_chunk("https://x.invalid/b", citation_urls=["https://x.invalid/b\x00"]),
    ])
    nul = next(p for p in problems if "NUL" in p)
    assert nul.startswith("2 string field(s)")


def test_cache_miss_is_reported(tmp_path):
    chunks = [make_chunk(index=0, text="one"), make_chunk(index=1, text="two")]
    cache = make_cache(tmp_path, chunks[:1])  # only the first chunk has a vector
    problems = lc.check_cache(chunks, cache)
    assert len(problems) == 1 and problems[0].startswith("1 of 2 embedded strings are missing")
    with pytest.raises(lc.LoadError):
        lc.phase_a(chunks, cache)
    cache.close()


def test_wrong_dimension_vector_is_reported(tmp_path):
    chunks = [make_chunk()]
    cache = make_cache(tmp_path, chunks, dim=10)
    assert any("not 1024-dim" in p for p in lc.check_cache(chunks, cache))
    cache.close()


def test_cache_miss_aborts_before_any_database_write(tmp_path, monkeypatch, capsys):
    """main() with --yes must stop in Phase A: a connection attempt would be a write attempt."""
    run = tmp_path / "processed" / "example.invalid" / "run1" / "chunks"
    run.mkdir(parents=True)
    chunk = make_chunk()
    chunk.pop("site")
    (run / "chunks.jsonl").write_text(json.dumps(chunk) + "\n", encoding="utf-8")
    VectorCache(tmp_path / "empty.sqlite").close()  # exists, holds no vectors

    def explode(*args, **kwargs):
        raise AssertionError("tried to connect to the database after a cache miss")

    monkeypatch.setattr(psycopg, "connect", explode)
    code = lc.main(["--yes", "--processed-root", str(tmp_path / "processed"),
                    "--cache", str(tmp_path / "empty.sqlite")])
    assert code == 1
    assert "Phase A FAILED" in capsys.readouterr().err


def test_unparseable_crawl_date_is_caught():
    problems = lc.verify_chunks([make_chunk(crawl_date="not-a-date")])
    assert any("unparseable crawl_date" in p for p in problems)


def test_empty_office_name_ne_is_caught():
    problems = lc.verify_chunks([make_chunk(office_name_ne="  ")])
    assert any("empty office_name_ne" in p for p in problems)


def test_main_refuses_without_yes(capsys):
    assert lc.main([]) == 1
    assert "--yes" in capsys.readouterr().err


def test_citation_urls_collapse_to_null_unless_there_are_other_urls():
    own = "https://x.invalid/a"
    assert lc.normalize_citation_urls(None, own) is None
    assert lc.normalize_citation_urls([], own) is None
    assert lc.normalize_citation_urls([own], own) is None
    other = "https://y.invalid/a"
    assert lc.normalize_citation_urls([other, own], own) == sorted([own, other])


def test_office_name_columns_map_nepali_to_office_name():
    row = lc.document_rows([make_chunk()])[0]
    cols = [c.strip() for c in lc.DOCUMENT_COLUMNS.split(",")]
    assert row[cols.index("office_name")] == "TEST_OFFICE_NE"
    assert row[cols.index("office_name_en")] == "TEST_OFFICE_EN"


# --- database-backed -------------------------------------------------------------------------
@pytest.fixture
def throwaway_db_url():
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


def test_load_through_real_code_path(throwaway_db_url, tmp_path):
    other = "https://y.invalid/a"
    kept = [
        make_chunk("https://x.invalid/a", 0, text="alpha", citation_urls=["https://x.invalid/a", other]),
        make_chunk("https://x.invalid/a", 1, text="beta", citation_urls=["https://x.invalid/a", other]),
        make_chunk("https://x.invalid/b", 0, text="gamma", embed_prefix="TEST prefix"),
    ]
    cache = make_cache(tmp_path, kept)
    with psycopg.connect(throwaway_db_url) as conn:
        timings = lc.write_database(conn, kept, cache)
        assert set(timings) == {"load", "hnsw", "analyze"}

        assert conn.execute("SELECT count(*) FROM documents").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM chunks").fetchone()[0] == 3
        # the HNSW index was dropped for the load and must be back
        assert conn.execute(
            "SELECT 1 FROM pg_indexes WHERE indexname = 'idx_chunks_embedding_hnsw'"
        ).fetchone()
        # stored text is UNCHANGED (no prefix), the model is recorded as model@revision
        text, model, ne, en = conn.execute(
            "SELECT text, embedding_model, office_name, office_name_en FROM chunks "
            "WHERE source_url = 'https://x.invalid/b'"
        ).fetchone()
        assert text == "gamma" and model == lc.EMBEDDING_MODEL
        assert (ne, en) == ("TEST_OFFICE_NE", "TEST_OFFICE_EN")
        # citation_urls: kept when it holds another URL, NULL when it only held source_url
        cited = conn.execute(
            "SELECT citation_urls FROM chunks WHERE source_url = 'https://x.invalid/a' LIMIT 1"
        ).fetchone()[0]
        assert cited == sorted(["https://x.invalid/a", other])
        assert conn.execute(
            "SELECT citation_urls FROM chunks WHERE source_url = 'https://x.invalid/b'"
        ).fetchone()[0] is None

        # nearest neighbour of the third chunk's vector is the third chunk
        from pgvector import HalfVector
        from pgvector.psycopg import register_vector
        register_vector(conn)
        first = conn.execute(
            "SELECT text FROM chunks ORDER BY embedding <=> %s LIMIT 1",
            (HalfVector(fake_vector(2)),),
        ).fetchone()[0]
        assert first == "gamma"

        # a second load is a full reload and reproduces the same counts
        lc.write_database(conn, kept, cache)
        assert conn.execute("SELECT count(*) FROM chunks").fetchone()[0] == 3
    cache.close()


def test_shared_embedded_string_fans_out_to_identical_vectors(throwaway_db_url, tmp_path):
    """Two chunks in DIFFERENT documents with the same embedded string share one cache row but
    each get their own chunk row with the same vector (the 404-chunk case)."""
    kept = [
        make_chunk("https://x.invalid/a", 0, text="same", embed_prefix="P"),
        make_chunk("https://x.invalid/b", 0, text="same", embed_prefix="P"),
    ]
    cache = make_cache(tmp_path, kept)
    assert cache.count() == 1
    with psycopg.connect(throwaway_db_url) as conn:
        lc.write_database(conn, kept, cache)
        rows = conn.execute("SELECT embedding::text FROM chunks ORDER BY id").fetchall()
    cache.close()
    assert len(rows) == 2 and rows[0][0] is not None and rows[0][0] == rows[1][0]


def test_awkward_text_and_nulls_round_trip(throwaway_db_url, tmp_path):
    nasty = 'नमस्ते "quoted" back\\slash\nnew line\ttab \\N'
    kept = [make_chunk(text=nasty, province="", district=None)]
    cache = make_cache(tmp_path, kept)
    with psycopg.connect(throwaway_db_url) as conn:
        lc.write_database(conn, kept, cache)
        text, province, district = conn.execute(
            "SELECT text, province, district FROM chunks"
        ).fetchone()
    cache.close()
    assert text == nasty
    assert province == "" and district is None


def test_failed_reload_keeps_original_rows_and_index(throwaway_db_url, tmp_path, monkeypatch):
    """DROP INDEX and TRUNCATE are inside the transaction, so a reload that dies partway must
    leave the old rows AND the HNSW index exactly as they were."""
    kept = [make_chunk("https://x.invalid/a", 0, text="one"),
            make_chunk("https://x.invalid/b", 0, text="two")]
    cache = make_cache(tmp_path, kept)
    index_sql = "SELECT count(*) FROM pg_indexes WHERE indexname = 'idx_chunks_embedding_hnsw'"
    with psycopg.connect(throwaway_db_url) as conn:
        lc.write_database(conn, kept, cache)

        real = lc.chunk_rows

        def dies_on_second_row(*args, **kwargs):
            for i, row in enumerate(real(*args, **kwargs)):
                if i == 1:
                    raise RuntimeError("simulated failure mid-load")
                yield row

        monkeypatch.setattr(lc, "chunk_rows", dies_on_second_row)
        with pytest.raises(RuntimeError):
            lc.load_rows(conn, kept, cache)
        conn.rollback()
        assert conn.execute("SELECT count(*) FROM documents").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM chunks").fetchone()[0] == 2
        assert conn.execute(index_sql).fetchone()[0] == 1
    cache.close()


def test_missing_migration_columns_stop_before_truncate(throwaway_db_url, tmp_path):
    kept = [make_chunk()]
    cache = make_cache(tmp_path, kept)
    with psycopg.connect(throwaway_db_url) as conn:
        lc.write_database(conn, kept, cache)
        conn.execute("ALTER TABLE chunks DROP COLUMN office_name_en")
        conn.commit()
        with pytest.raises(lc.LoadError, match="db.migrate"):
            lc.load_rows(conn, kept, cache)
        assert conn.execute("SELECT count(*) FROM chunks").fetchone()[0] == 1
    cache.close()


@pytest.mark.parametrize("target", ["local", "hosted"])
def test_rerun_hint_carries_the_target(target):
    # A failed hosted load must never tell the operator to rerun against the local database.
    assert lc.rerun_command(target) == f"python -m db.load_chunks --target {target} --yes"


def test_text_search_is_normalised_and_text_is_byte_identical(throwaway_db_url, tmp_path):
    # Original text carries Devanagari digits and a ZWNJ; display/citation must keep them.
    original = "आ.व. २०८१ क‌ष fee"
    kept = [make_chunk(text=original)]
    cache = make_cache(tmp_path, kept)
    rows = list(lc.chunk_rows(kept, {kept[0]["source_url"]: 1}, cache))
    assert rows[0][2] == original  # the tuple's text slot is untouched
    assert rows[0][-1] == "आ.व. 2081 कष fee"  # text_search is the last CHUNK_COLUMNS entry
    assert lc.CHUNK_COLUMNS.endswith("text_search")
    with psycopg.connect(throwaway_db_url) as conn:
        lc.write_database(conn, kept, cache)
        text, search = conn.execute("SELECT text, text_search FROM chunks").fetchone()
        assert text == original and search == "आ.व. 2081 कष fee"
        # text_search folds Devanagari digits to ASCII, so the generated text_search_tsv
        # (migration 004) is matchable by the ASCII form of the number
        assert conn.execute(
            "SELECT count(*) FROM chunks WHERE text_search_tsv "
            "@@ plainto_tsquery('simple', '2081')"
        ).fetchone()[0] == 1
    cache.close()


# --- Rule 4 leaves explained gaps in chunk_index (017c-3) ---------------------------------
URL = "https://example.invalid/a"


def test_contiguous_document_still_passes_with_nothing_dropped():
    kept = [make_chunk(index=0), make_chunk(index=1), make_chunk(index=2)]
    assert lc.verify_chunks(kept, {}) == []


def test_a_gap_explained_by_a_deliberate_drop_is_not_a_problem():
    # Chunk 1 was raw Preeti and removed by selection; the survivors keep their indices.
    kept = [make_chunk(index=0), make_chunk(index=2)]
    assert lc.verify_chunks(kept, {URL: {1}}) == []


def test_a_gap_nobody_explains_still_fails():
    kept = [make_chunk(index=0), make_chunk(index=3)]
    # Chunk 1 was dropped on purpose, but chunk 2 simply vanished.
    problems = lc.verify_chunks(kept, {URL: {1}})
    assert any("UNEXPLAINED" in p and "0..n-1" in p for p in problems)


def test_a_dropped_set_that_overlaps_a_kept_index_fails():
    kept = [make_chunk(index=0), make_chunk(index=1)]
    assert any("UNEXPLAINED" in p for p in lc.verify_chunks(kept, {URL: {1}}))


def test_dropped_indices_come_from_selection_decisions():
    from rag.selection import Decision

    decisions = [
        Decision(make_chunk(index=0), True),
        Decision(make_chunk(index=1), False, "raw_preeti"),
        Decision(make_chunk(url="https://example.invalid/b", index=0), False, "class", "tender"),
    ]
    assert lc.dropped_indices(decisions) == {URL: {1}, "https://example.invalid/b": {0}}
