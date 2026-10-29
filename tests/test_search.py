"""Tests for rag/search.py (step 014a). The real bge-m3 model is never loaded here.

Pure-logic tests use a fake backend. The two DB tests run READ-ONLY against DATABASE_URL (the
loaded local database): no writes, EXPLAIN without ANALYZE. They skip when DATABASE_URL is
unset, when the server is unreachable, or when the chunks table is empty.
"""

import dataclasses
import math
import os

import pytest
from dotenv import load_dotenv

from rag import search as s
from rag.embed_run import VectorCache, cache_key
from rag.embeddings import EMBEDDING_DIM, MODEL_NAME
from tests.conftest import _fail_or_skip

psycopg = pytest.importorskip("psycopg")

load_dotenv()


class FakeBackend:
    model_name = MODEL_NAME
    device = "fake"

    def __init__(self, dim=EMBEDDING_DIM):
        self.dim = dim
        self.seen: list[list[str]] = []

    def embed(self, texts, batch_size=None):
        self.seen.append(list(texts))
        out = []
        for _ in texts:
            v = [0.0] * self.dim
            v[0] = 1.0  # a unit vector
            out.append(v)
        return out


def test_embed_query_passes_raw_text_without_prefix():
    backend = FakeBackend()
    s.embed_query("  passport kasari banaune ", backend=backend)
    assert backend.seen == [["  passport kasari banaune "]]  # unchanged, not even stripped


def test_embed_query_wrong_dimension_raises():
    with pytest.raises(ValueError, match="dims"):
        s.embed_query("q", backend=FakeBackend(dim=8))


def test_similarity_is_one_minus_distance_and_orders_descending():
    assert s.distance_to_similarity(0.0) == 1.0
    assert math.isclose(s.distance_to_similarity(0.25), 0.75)
    sims = [s.distance_to_similarity(d) for d in (0.1, 0.2, 0.5)]  # ascending distance
    assert sims == sorted(sims, reverse=True)


def test_query_cache_round_trip_skips_backend(tmp_path):
    cache = VectorCache(tmp_path / "q.sqlite")
    backend = FakeBackend()
    first = s.embed_query("hello", backend=backend, cache=cache)
    second = s.embed_query("hello", backend=backend, cache=cache)
    assert first == second
    assert len(backend.seen) == 1  # the second call was a cache hit
    assert s.embed_query("hello", backend=None, cache=cache) == first  # no model needed
    cache.close()


def test_cache_row_from_other_model_is_a_miss(tmp_path):
    cache = VectorCache(tmp_path / "q.sqlite")
    stale = [0.5] * EMBEDDING_DIM
    cache.put_many([(cache_key("hello"), stale)], "other/model", "rev0")
    backend = FakeBackend()
    vec = s.embed_query("hello", backend=backend, cache=cache)
    assert vec != stale and len(backend.seen) == 1
    cache.close()


class DetBackend(FakeBackend):
    """Deterministic and text-dependent, so batch vs single can be compared."""

    def embed(self, texts, batch_size=None):
        self.seen.append(list(texts))
        return [[float(len(t) + i % 7) for i in range(self.dim)] for t in texts]


def test_embed_queries_one_call_with_only_uncached(tmp_path):
    cache = VectorCache(tmp_path / "q.sqlite")
    backend = DetBackend()
    s.embed_query("a", backend=backend, cache=cache)
    backend.seen.clear()
    vecs = s.embed_queries(["a", "bb", "ccc"], backend=backend, cache=cache)
    assert backend.seen == [["bb", "ccc"]]  # one call, uncached only
    assert vecs[0] == DetBackend().embed(["a"])[0]
    assert len(vecs) == 3
    cache.close()


def test_embed_queries_fully_cached_needs_no_backend(tmp_path):
    cache = VectorCache(tmp_path / "q.sqlite")
    first = s.embed_queries(["a", "bb"], backend=DetBackend(), cache=cache)
    assert s.embed_queries(["a", "bb"], backend=None, cache=cache) == first
    cache.close()


def test_embed_queries_batch_equals_per_text():
    texts = ["a", "bb", "ccc"]
    batched = s.embed_queries(texts, backend=DetBackend())
    assert batched == [s.embed_query(t, backend=DetBackend()) for t in texts]


def test_retrieve_does_not_load_backend_when_all_cached(tmp_path, monkeypatch):
    from rag import ask

    cache = VectorCache(tmp_path / "q.sqlite")
    s.embed_queries(["q"], backend=DetBackend(), cache=cache)
    cache.close()
    monkeypatch.setattr(ask, "QUERY_CACHE_PATH", tmp_path / "q.sqlite")
    import rag.embeddings as emb

    monkeypatch.setattr(emb, "get_backend", lambda *a, **k: pytest.fail("backend loaded"))

    class Stop(Exception):
        pass

    def stop(_target):
        raise Stop

    monkeypatch.setattr(ask, "_connect", stop)
    with pytest.raises(Stop):  # got past embedding without a backend
        ask.retrieve("q", mode="vector")


@pytest.mark.slow
@pytest.mark.skipif(os.getenv("SARAL_RUN_MODEL_TESTS") != "1",
                    reason="needs the real model; set SARAL_RUN_MODEL_TESTS=1")
def test_real_model_batch_matches_single():
    from rag.embeddings import get_backend

    b = get_backend("cpu")
    texts = ["passport kasari banaune", "राहदानी", "citizenship fee"]
    batch = b.embed(texts)
    for t, v in zip(texts, batch):
        w = b.embed([t])[0]
        dot = sum(x * y for x, y in zip(v, w))
        cos = dot / (math.sqrt(sum(x * x for x in v)) * math.sqrt(sum(y * y for y in w)))
        assert cos >= 0.9999


@pytest.mark.parametrize("k", [0, -1, 1001, 5.5, "5", None, True])
def test_bad_k_rejected_before_sql(k):
    class NoSql:
        def __getattr__(self, name):
            raise AssertionError("SQL must not be reached")

    with pytest.raises(ValueError):
        s.vector_search(NoSql(), [0.0] * EMBEDDING_DIM, k)


def test_hit_has_every_citation_field():
    names = {f.name for f in dataclasses.fields(s.Hit)}
    assert names == {
        "chunk_id", "score", "text", "source_url", "citation_urls", "crawl_date",
        "office_name", "office_name_en", "title", "document_type", "is_ocr", "language",
        "chunk_index", "token_count",
    }
    assert dataclasses.is_dataclass(s.Hit) and s.Hit.__dataclass_params__.frozen


# --- DB-backed, read-only ---------------------------------------------------------------
@pytest.fixture
def ro_conn():
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set; skipping database tests.")
    try:
        c = psycopg.connect(url, connect_timeout=5)
    except psycopg.Error as exc:
        _fail_or_skip(exc, "Cannot connect to PostgreSQL")
    c.read_only = True
    try:
        if not c.execute("SELECT EXISTS (SELECT 1 FROM chunks)").fetchone()[0]:
            pytest.skip("chunks table is empty; load it (step 013b) to run these tests.")
        yield c
    finally:
        c.rollback()
        c.close()


def test_real_query_uses_the_hnsw_index(ro_conn):
    from pgvector import HalfVector
    from pgvector.psycopg import register_vector

    register_vector(ro_conn)
    vec = [0.0] * EMBEDDING_DIM
    vec[0] = 1.0
    # EXPLAIN (no ANALYZE) of the very SQL vector_search runs; nothing is executed.
    plan = "\n".join(
        r[0] for r in ro_conn.execute("EXPLAIN " + s.SEARCH_SQL, (HalfVector(vec), 5))
    )
    assert "Index Scan using idx_chunks_embedding_hnsw" in plan, plan


def test_a_chunks_own_vector_returns_that_chunk_first(ro_conn):
    from pgvector.psycopg import register_vector

    register_vector(ro_conn)
    cid, emb = ro_conn.execute(
        "SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL LIMIT 1"
    ).fetchone()
    hits = s.vector_search(ro_conn, [float(x) for x in emb.to_list()], 3)
    # Duplicated texts share a vector, so another chunk may tie at rank 1; accept a tie.
    assert math.isclose(hits[0].score, 1.0, abs_tol=1e-3)
    assert cid in {h.chunk_id for h in hits if math.isclose(h.score, 1.0, abs_tol=1e-3)}
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


# --- keyword search (step 015a) ---------------------------------------------------------
class NoSql:
    def __getattr__(self, name):
        raise AssertionError("SQL must not be reached")


def test_keyword_search_with_only_stop_words_returns_empty_without_sql():
    assert s.keyword_search(NoSql(), "what is the of", 5) == []
    assert s.keyword_search(NoSql(), "", 5) == []


@pytest.mark.parametrize("k", [0, -1, 1001, True, "5"])
def test_keyword_search_rejects_bad_k_before_sql(k):
    with pytest.raises(ValueError):
        s.keyword_search(NoSql(), "passport", k)


def test_keyword_query_binds_every_term_and_never_embeds_text():
    sql, params = s.build_keyword_query(["a", "b"], 5)
    assert sql.count("plainto_tsquery('simple', %s)") == 4  # two terms, WHERE and rank
    assert sql.count("%s") == len(params)  # placeholders and params stay in step
    assert params == ("a", "b", "a", "b", 5)
    assert "text_search_tsv @@" in sql and "ts_rank(text_search_tsv," in sql
    assert " || " in sql and " && " in s.build_keyword_query(["a", "b"], 5, "and")[0]
    with pytest.raises(ValueError):
        s.build_keyword_query(["a"], 5, "xor")


def test_keyword_sql_reads_the_stored_tsvector_not_a_rebuilt_one():
    # The whole point of migration 004: ranking must read the stored column. If to_tsvector
    # creeps back in, ts_rank re-parses every matching row and the speed-up is lost.
    assert "to_tsvector" not in s._KEYWORD_SQL
    assert "text_search_tsv" in s._KEYWORD_SQL
    assert s.KEYWORD_INDEX == "idx_chunks_text_search_tsv"


def test_keyword_query_uses_the_new_gin_index(ro_conn):
    # EXPLAIN (no ANALYZE) of the very SQL keyword_search runs. A keyword query that quietly
    # seq-scans every chunk is the failure mode this guards, as 014a did for HNSW.
    plan = s.explain_keyword(ro_conn, "passport fee", 5)
    assert "Bitmap Index Scan on idx_chunks_text_search_tsv" in plan, plan


def test_keyword_search_returns_fully_populated_hits(ro_conn):
    hits = s.keyword_search(ro_conn, "राहदानी शुल्क", 5)
    assert len(hits) == 5
    for h in hits:
        assert isinstance(h, s.Hit)
        assert h.text and h.source_url and h.crawl_date and h.office_name
        assert h.score > 0 and isinstance(h.chunk_id, int)
        assert h.chunk_index is not None and isinstance(h.is_ocr, bool)
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


def test_devanagari_digit_query_matches_ascii_folded_text(ro_conn):
    # "२०८१" and "2081" must retrieve the same thing: the query is folded like the documents.
    a = s.keyword_search(ro_conn, "२०८१", 5)
    b = s.keyword_search(ro_conn, "2081", 5)
    assert a and [h.chunk_id for h in a] == [h.chunk_id for h in b]


# --- hybrid search (step 015b-2) ---------------------------------------------------------
def test_hybrid_search_smoke(ro_conn):
    from rag.fuse import fusion_key

    # Any real vector will do: this checks the plumbing, not relevance.
    vec = [0.0] * EMBEDDING_DIM
    vec[0] = 1.0
    question = "राहदानी शुल्क"
    fused = s.hybrid_search(ro_conn, question, 5, vec=vec)
    assert 1 <= len(fused) <= 5
    union = {fusion_key(h) for h in s.vector_search(ro_conn, vec, 30)} | {
        fusion_key(h) for h in s.keyword_search(ro_conn, question, 30)
    }
    for f in fused:
        assert isinstance(f, s.FusedHit)
        assert f.ranks and set(f.ranks) <= {"vector", "keyword"}
        assert fusion_key(f.hit) in union


# --- alias variant search (step 015c-2): synthetic legs, no database ---------------------
def _vhit(n):
    import datetime

    return s.Hit(n, 0.5, f"t{n}", f"https://a/{n}", None, datetime.date(2026, 1, 1),
                 "office", None, "t", None, False, None, 0, None)


def _patch_legs(monkeypatch, vector_by_vec, keyword_by_text):
    """Replace the two DB calls: vector_search keyed on the vector's first value, keyword_search
    on the variant text. variant_search then only exercises its own leg-building logic."""
    calls = {"vector": [], "keyword": []}

    def fake_vector(conn, vec, k, **kw):
        calls["vector"].append((vec[0], k))
        return vector_by_vec[vec[0]]

    def fake_keyword(conn, query, k, **kw):
        calls["keyword"].append((query, k))
        return keyword_by_text.get(query, [])

    monkeypatch.setattr(s, "vector_search", fake_vector)
    monkeypatch.setattr(s, "vector_search_many", lambda conn, vecs, k, **kw: [
        fake_vector(conn, v, k, **kw) for v in vecs])
    monkeypatch.setattr(s, "keyword_search", fake_keyword)
    return calls


def test_variant_search_names_one_leg_per_variant_and_skips_empty_keyword_leg(monkeypatch):
    calls = _patch_legs(
        monkeypatch,
        {0.0: [_vhit(1), _vhit(2)], 1.0: [_vhit(2), _vhit(3)]},
        {"orig": [], "variant": [_vhit(3), _vhit(4)]},  # keyword:0 is empty -> skipped
    )
    fused = s.variant_search(None, "orig", 10, vecs={0: [0.0], 1: [1.0]}, include_keyword=True,
                             variants=["orig", "variant"])
    legs = {leg for f in fused for leg in f.ranks}
    assert legs == {"vector:0", "vector:1", "keyword:1"}  # no keyword:0, nothing named "vector"
    assert fused[0].hit.chunk_id == 2  # in both vector legs, so it leads
    # every leg is fetched at max(fetch, k): 30 by default, not the final k
    assert all(depth == 30 for _, depth in calls["vector"] + calls["keyword"])


def _scored(n, score):
    import dataclasses

    return dataclasses.replace(_vhit(n), score=score)


def test_variant_search_vector_only_uses_max_score_fusion(monkeypatch):
    # chunk 1: rank 1 in one leg only (0.9); chunks 2 and 3: mediocre in both legs. RRF would
    # put 2 or 3 first (agreement); max-score must put 1 first.
    _patch_legs(
        monkeypatch,
        {0.0: [_scored(1, 0.9), _scored(2, 0.5), _scored(3, 0.4)],
         1.0: [_scored(4, 0.6), _scored(3, 0.45), _scored(2, 0.44)]},
        {},
    )
    fused = s.variant_search(None, "q", 4, vecs={0: [0.0], 1: [1.0]}, include_keyword=False,
                             variants=["q", "v"])
    assert [f.hit.chunk_id for f in fused] == [1, 4, 2, 3]
    assert fused[0].rrf_score == 0.9


def test_variant_search_with_keyword_leg_still_uses_rrf(monkeypatch):
    spy = []
    real = s.fuse
    monkeypatch.setattr(s, "fuse", lambda legs, **kw: spy.append(sorted(legs)) or real(legs, **kw))
    monkeypatch.setattr(s, "fuse_max_score", lambda *a, **k: pytest.fail("keyword path"))
    _patch_legs(monkeypatch, {0.0: [_vhit(1)]}, {"q": [_vhit(2)]})
    s.variant_search(None, "q", 5, vecs={0: [0.0]}, include_keyword=True, variants=["q"])
    assert spy == [["keyword:0", "vector:0"]]


def test_variant_search_without_keyword_makes_no_keyword_legs(monkeypatch):
    calls = _patch_legs(monkeypatch, {0.0: [_vhit(1)], 1.0: [_vhit(2)]}, {"orig": [_vhit(9)]})
    fused = s.variant_search(None, "orig", 5, vecs={0: [0.0], 1: [1.0]}, include_keyword=False,
                             variants=["orig", "v"])
    assert {leg for f in fused for leg in f.ranks} == {"vector:0", "vector:1"}
    assert calls["keyword"] == []


class _RecordingConn:
    """Records every SQL string; returns no rows. Lets us read the SET without a database."""

    def __init__(self):
        self.sql = []

    def transaction(self):
        import contextlib

        return contextlib.nullcontext()

    def pipeline(self):
        import contextlib

        return contextlib.nullcontext()

    def execute(self, sql, params=None):
        self.sql.append(sql)

        class _R:
            def fetchall(self):
                return []

        return _R()


# Literals on purpose: a silent revert of the constant to 40 must fail here.
@pytest.mark.parametrize("k,expected", [(5, 1000), (30, 1000), (500, 1000), (1000, 1000)])
def test_vector_search_ef_search_uses_constant_and_twice_k(monkeypatch, k, expected):
    monkeypatch.setattr("pgvector.psycopg.register_vector", lambda conn: None)
    conn = _RecordingConn()
    s.vector_search(conn, [0.0] * EMBEDDING_DIM, k)
    assert f"SELECT set_config('hnsw.ef_search', '{expected}', true)" in conn.sql
    assert not any("enable_indexscan" in q for q in conn.sql)  # default stays approximate
    conn2 = _RecordingConn()
    s.vector_search(conn2, [0.0] * EMBEDDING_DIM, k, exact=True)
    assert "SELECT set_config('enable_indexscan', 'off', true)" in conn2.sql
    assert "SELECT set_config('enable_bitmapscan', 'off', true)" in conn2.sql


def test_vector_search_many_sends_one_setting_then_every_query(monkeypatch):
    monkeypatch.setattr("pgvector.psycopg.register_vector", lambda conn: None)
    conn = _RecordingConn()
    out = s.vector_search_many(conn, [[0.0] * EMBEDDING_DIM] * 3, 5)
    assert out == [[], [], []]
    assert [q.startswith("SELECT set_config") for q in conn.sql] == [True, False, False, False]


def test_ef_search_is_set_in_the_same_transaction_as_the_query(ro_conn):
    """DB-gated: the setting is visible to statements in the pipeline, and then gone."""
    import psycopg

    before = ro_conn.execute("SHOW hnsw.ef_search").fetchone()[0]
    ro_conn.rollback()  # leave the connection idle, as vector_search expects to find it
    seen = []
    with ro_conn.transaction(), ro_conn.pipeline():
        ro_conn.execute("SELECT set_config('hnsw.ef_search', '400', true)")
        seen.append(ro_conn.execute("SELECT current_setting('hnsw.ef_search')"))
    assert seen[0].fetchone()[0] == "400"
    assert ro_conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
    # and the real function leaves the connection reusable with the default restored
    s.vector_search(ro_conn, [1.0] + [0.0] * (EMBEDDING_DIM - 1), 5)
    assert ro_conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
    assert ro_conn.execute("SHOW hnsw.ef_search").fetchone()[0] == before


def test_variant_search_passes_exact_to_every_vector_leg(monkeypatch):
    seen = []

    def fake_vector(conn, vec, k, **kw):
        seen.append(kw.get("exact", False))
        return [_vhit(1)]

    monkeypatch.setattr(s, "vector_search_many", lambda conn, vecs, k, **kw: [
        fake_vector(conn, v, k, **kw) for v in vecs])
    s.variant_search(None, "q", 5, vecs={0: [0.0], 1: [1.0]}, include_keyword=False,
                     variants=["q", "v"], exact=True)
    s.variant_search(None, "q", 5, vecs={0: [0.0]}, include_keyword=False, variants=["q"])
    assert seen == [True, True, False]


def test_single_variant_equals_plain_vector_order(monkeypatch):
    # the guarantee for already-Devanagari queries: one vector leg fuses to itself exactly
    hits = [_vhit(n) for n in (5, 3, 9, 1)]
    _patch_legs(monkeypatch, {0.0: hits}, {})
    fused = s.variant_search(None, "q", 3, vecs={0: [0.0]}, include_keyword=False,
                             variants=["q"])
    assert [f.hit.chunk_id for f in fused] == [5, 3, 9]


def test_variant_search_validates_k_and_vecs_indexes(monkeypatch):
    _patch_legs(monkeypatch, {0.0: []}, {})
    with pytest.raises(ValueError):
        s.variant_search(None, "q", 0, vecs={0: [0.0]}, include_keyword=False, variants=["q"])
    with pytest.raises(ValueError, match="outside"):
        s.variant_search(None, "q", 3, vecs={2: [0.0]}, include_keyword=False, variants=["q"])
