"""Tests for eval/run_retrieval.py and the 014b additions to rag/search.py.

The real bge-m3 model is never loaded. DB tests skip (with a message) when no database is
reachable; they never write to the real database.
"""

import os
from datetime import date

import pytest
from dotenv import load_dotenv

from eval import run_retrieval as rr
from rag import search as s
from tests.conftest import _fail_or_skip

psycopg = pytest.importorskip("psycopg")
load_dotenv()


def hit(cid, url="https://a/1"):
    return s.Hit(cid, 0.5, "text", url, None, date(2026, 1, 1), "office", None, "t", None,
                 False, None, 0, None)


def question(**over):
    row = {"id": "q01", "question": "x?", "lang": "en", "service": "svc", "expect": "answerable",
           "expected_url_substrings": []}
    row.update(over)
    return row


def test_recall_identical_disjoint_partial():
    assert rr.recall_at_k([1, 2, 3], [3, 2, 1], 3) == 1.0  # order does not matter
    assert rr.recall_at_k([1, 2, 3], [4, 5, 6], 3) == 0.0
    assert rr.recall_at_k([1, 2, 3, 4], [1, 2, 8, 9], 4) == 0.5


def test_distinct_documents_counts_source_urls():
    assert rr.distinct_documents([hit(1, "u1"), hit(2, "u2"), hit(3, "u1")]) == 2
    assert rr.distinct_documents([hit(i, "same") for i in range(5)]) == 1


@pytest.mark.parametrize(
    "rows, message",
    [
        ([question(), question()], "duplicate id"),
        ([question(lang="fr")], "lang"),
        ([question(expect="maybe")], "expect"),
        ([{"id": "q1", "question": "x"}], "missing"),
        ([question(question="bad\x00text")], "NUL"),
        ([question(expected_url_substrings=["a\x00b"])], "NUL"),
    ],
)
def test_question_validation_rejects(rows, message):
    with pytest.raises(ValueError, match=message):
        rr.validate_questions(rows)


def test_real_question_file_is_valid():
    # Not a row count: the developer will keep adding questions.
    rows = rr.load_questions(rr.DEFAULT_QUESTIONS)  # parses and validates (ids unique)
    assert rows and len({r["id"] for r in rows}) == len(rows)
    assert any(r["expect"] == "not-in-corpus" for r in rows)


def test_not_in_corpus_is_excluded_from_aggregates():
    good = rr.Result(question(id="a"), [hit(1)], [hit(1)], 0, 0)
    # A question with no real source: its poor recall must not count as a miss.
    bad = rr.Result(question(id="q21", expect="not-in-corpus"), [hit(1)], [hit(9)], 0, 0)
    summary = rr.summarize([good, bad])
    assert summary["n"] == 1
    assert summary["mean_recall"] == 1.0  # the not-in-corpus recall of 0 did not drag it down
    assert summary["single_doc"] == 1


def test_per_language_aggregates_also_exclude_not_in_corpus():
    good = rr.Result(question(id="a", lang="en"), [hit(1)], [hit(1)], 0, 0)
    bad = rr.Result(question(id="n", lang="en", expect="not-in-corpus"),
                    [hit(1)], [hit(9)], 0, 0)
    text = rr.render_report([good, bad], 1, {"load": 0.0, "cached": True, "total": 0.0})
    assert "| lang en | 1 | 100.0% | 1/1 | 1 |" in text  # n=1, the bad row left out


def test_hit_at_k_substrings():
    hits = [hit(1, "https://x.gov.np/passport/apply"), hit(2, "https://y/z")]
    assert rr.hit_at_k(hits, []) is None  # unjudged
    assert rr.hit_at_k(hits, ["passport"]) is True
    assert rr.hit_at_k(hits, ["citizenship", "/z"]) is True
    assert rr.hit_at_k(hits, ["citizenship"]) is False


def test_exact_guard_rejects_index_scan_and_missing_seq_scan():
    index_plan = "Limit\n  ->  Index Scan using idx_chunks_embedding_hnsw on chunks"
    with pytest.raises(RuntimeError, match="HNSW"):
        rr.check_exact_plan(index_plan)
    with pytest.raises(RuntimeError, match="sequential"):
        rr.check_exact_plan("Limit\n  ->  Sort")
    rr.check_exact_plan("Limit\n  ->  Sort\n        ->  Seq Scan on chunks")  # no raise


def test_exact_guard_index_scan_wins_over_seq_scan():
    mixed = ("Limit\n  ->  Index Scan using idx_chunks_embedding_hnsw on chunks\n"
             "  ->  Seq Scan on other")
    with pytest.raises(RuntimeError, match="HNSW"):
        rr.check_exact_plan(mixed)


def test_approx_guard_requires_the_hnsw_index():
    rr.check_approx_plan("Limit\n  ->  Index Scan using idx_chunks_embedding_hnsw on chunks")
    with pytest.raises(RuntimeError, match="approximate"):
        rr.check_approx_plan("Limit\n  ->  Sort\n        ->  Seq Scan on chunks")


def test_report_has_blank_verdicts_and_caps_excerpt():
    long_hit = s.Hit(1, 0.5, "x" * 500, "u", None, date(2026, 1, 1), "office", None, "t",
                     None, True, None, 0, None)
    text = rr.render_report([rr.Result(question(), [long_hit], [long_hit], 0, 0)], 1,
                            {"load": 0.0, "total": 0.0})
    assert "   - verdict:" in text
    assert "unjudged" in text and "OCR" in text
    assert "x" * 201 not in text


def test_timing_header_says_whether_the_model_was_loaded():
    res = [rr.Result(question(), [hit(1)], [hit(1)], 0, 0)]
    cached = rr.render_report(res, 1, {"load": 0.0, "cached": True, "total": 1.0})
    assert "0.00s (cached, model not loaded" in cached
    cold = rr.render_report(res, 1, {"load": 8.93, "cached": False, "total": 14.0})
    assert "model load 8.93s (real" in cold and "query-vector cache" not in cold
    assert "halfvec" in cold  # the limit of the word "exact" is stated


def test_existing_report_is_not_overwritten_without_force(tmp_path, capsys):
    out = tmp_path / "report.md"
    out.write_text("- verdict: relevant\n", encoding="utf-8")
    assert rr.main(["--out", str(out)]) == 1  # refused before any model/DB work
    err = capsys.readouterr().err
    assert "--force" in err and "--out" in err and "report.md" in err
    assert out.read_text(encoding="utf-8") == "- verdict: relevant\n"  # untouched


# --- database-backed -----------------------------------------------------------------
def test_chunks_table_is_empty_on_throwaway_db(conn):
    assert s.chunks_table_is_empty(conn) is True  # migrations applied, no rows


def test_chunks_table_is_not_empty_on_loaded_db():
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        pytest.skip("DATABASE_URL is not set; skipping database tests.")
    try:
        c = psycopg.connect(url, connect_timeout=5)
    except psycopg.Error as exc:
        _fail_or_skip(exc, "Cannot connect to PostgreSQL")
    try:
        c.read_only = True
        if s.chunks_table_is_empty(c):
            pytest.skip("loaded database has no chunks; load it (step 013b) first.")
        assert s.chunks_table_is_empty(c) is False
    finally:
        c.rollback()
        c.close()


def test_keyword_report_says_recall_does_not_apply():
    res = [rr.Result(question(), [hit(1)], None, 0.0, 0.1)]
    text = rr.render_report(res, 1, {"load": 0.0, "cached": True, "mode": "keyword", "total": 1.0})
    assert "keyword" in text and "does not apply" in text and "ts_rank" in text
    assert "halfvec" not in text and "model load not applicable" in text


def test_keyword_plan_guard_requires_the_gin_index():
    rr.check_keyword_plan("Bitmap Index Scan on idx_chunks_text_search_tsv")
    with pytest.raises(RuntimeError):
        rr.check_keyword_plan("Seq Scan on chunks")


# --- hybrid mode (015b-3a) ------------------------------------------------------------
def uhit(n):
    """A hit identified by its (url, chunk_index) fusion key, as fusion and verdicts use it."""
    return s.Hit(n, 0.5, f"text {n}", f"https://a/{n}", None, date(2026, 1, 1), "office", None,
                 "t", None, False, None, 0, None)


def hybrid_result(vector, keyword, k=3, qid="q01"):
    from rag.fuse import fuse

    fused = fuse({"vector": vector, "keyword": keyword}, limit=k)
    return rr.HybridResult(question(id=qid), vector, keyword, fused, 0.0, 0.1, 0.2)


def test_overlap_and_single_leg_counts_on_synthetic_legs():
    vector = [uhit(1), uhit(2), uhit(3), uhit(4)]
    keyword = [uhit(3), uhit(9), uhit(1)]
    assert rr.overlap_count(vector, keyword) == 2  # chunks 1 and 3
    # both-legs chunks (1, 3) first, then best single-leg: vector 2 (rank 2) vs keyword 9 (rank 2)
    res = hybrid_result(vector, keyword, k=4)
    counts = rr.single_leg_counts(res.fused)
    assert counts["vector_only_in_fused_top_k"] + counts["keyword_only_in_fused_top_k"] == 2
    assert counts["keyword_only_in_fused_top_k"] == 1
    assert counts["vector_only_in_fused_top_k"] == 1


def test_unjudged_detection_lists_only_unmarked_hits():
    res = hybrid_result([uhit(1), uhit(2)], [], k=2)
    marks = {("q01", "https://a/1", 0)}  # chunk 1 judged, chunk 2 not
    found = rr.find_unjudged(res, 2, marks)
    assert [(u["source_url"], u["chunk_index"]) for u in found] == [("https://a/2", 0)]
    assert found[0]["found_in"] == ["vector", "fused"] and found[0]["excerpt"] == "text 2"
    # a mark for a different question does not count
    assert len(rr.find_unjudged(res, 2, {("q99", "https://a/1", 0)})) == 2


def test_hybrid_json_has_required_keys_and_survives_empty_keyword_leg(tmp_path):
    # a stop-words-only question: keyword leg is [], result is pure vector order
    res = hybrid_result([uhit(1), uhit(2), uhit(3), uhit(4)], [], k=3)
    data = rr.build_hybrid_json([res], 3, "local", rr.DEFAULT_QUESTIONS, set())
    for key in ("date", "target", "k", "FUSE_FETCH", "RRF_K", "questions_file",
                "embedding_model", "embedding_revision", "n_questions"):
        assert key in data["provenance"]
    assert data["provenance"]["n_questions"] == 1
    q = data["questions"][0]
    for key in ("id", "question", "lang", "service", "expect", "overlap", "vector", "keyword",
                "fused", "keyword_only_in_fused_top_k", "vector_only_in_fused_top_k",
                "unjudged_count"):
        assert key in q
    assert q["overlap"] == 0 and q["keyword"] == []
    assert len(q["vector"]) == 4  # full leg kept, not cut to k
    assert [h["source_url"] for h in q["fused"]] == ["https://a/1", "https://a/2", "https://a/3"]
    assert all(set(h["ranks"]) == {"vector"} for h in q["fused"])
    assert q["vector_only_in_fused_top_k"] == 3 and q["keyword_only_in_fused_top_k"] == 0
    for key in ("rank", "source_url", "chunk_index", "office_name", "title", "is_ocr",
                "excerpt", "rrf_score", "ranks"):
        assert key in q["fused"][0]
    assert "score" in q["vector"][0]
    assert data["unjudged_total"] == 3 == q["unjudged_count"]


def test_hybrid_defaults_to_the_015b_file_and_never_the_014b_one(tmp_path, capsys):
    assert rr.HYBRID_OUT.name == "015b-hybrid.md" and rr.HYBRID_OUT != rr.DEFAULT_OUT
    # explicitly aiming hybrid at the 014b worksheet is refused before any work happens
    assert rr.main(["--mode", "hybrid", "--out", str(rr.DEFAULT_OUT)]) == 1
    assert "never write" in capsys.readouterr().err


def test_hybrid_refuses_to_overwrite_existing_report_or_json(tmp_path, capsys):
    out = tmp_path / "h.md"
    out.write_text("- verdict: relevant\n", encoding="utf-8")
    assert rr.main(["--mode", "hybrid", "--out", str(out)]) == 1
    assert "--force" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == "- verdict: relevant\n"
    out.unlink()  # now only the JSON twin exists: still refused
    (tmp_path / "h.json").write_text("{}", encoding="utf-8")
    assert rr.main(["--mode", "hybrid", "--out", str(out)]) == 1
    assert "h.json" in capsys.readouterr().err


# --- alias mode (015c-2) --------------------------------------------------------------
def alias_result(variants, vector, alias_vector_legs, alias_hybrid_legs, qid="q01",
                 question_text=None, k=3):
    from rag.fuse import fuse

    q = question(id=qid, question=question_text or variants[0])
    return rr.AliasResult(
        q, variants, vector, fuse(alias_vector_legs, limit=k), fuse(alias_hybrid_legs, limit=k),
        {i: 0 for i in range(len(variants))}, 0.0, 0.1, 0.2, 0.3)


def test_alias_json_has_required_keys_and_single_variant_matches_baseline():
    vec = [uhit(1), uhit(2), uhit(3), uhit(4)]
    res = alias_result(["राहदानी शुल्क"], vec, {"vector:0": vec},
                       {"vector:0": vec, "keyword:0": [uhit(9)]})
    data = rr.build_alias_json([res], 3, "local", rr.DEFAULT_QUESTIONS, set())
    for key in ("date", "target", "k", "FUSE_FETCH", "RRF_K", "max_variants", "questions_file",
                "embedding_model", "embedding_revision", "n_questions", "alias_table"):
        assert key in data["provenance"]
    table = data["provenance"]["alias_table"]
    assert table["concepts"] > 0 and table["spellings"] >= table["concepts"] and table["path"]
    for key in ("concept_firing", "concepts_never_matched", "unjudged", "unjudged_total",
                "affected_scored_ids"):
        assert key in data
    q = data["questions"][0]
    for key in ("id", "question", "lang", "service", "expect", "variants", "n_variants",
                "variants_identical_to_baseline", "keyword_leg_sizes", "vector", "alias_vector",
                "alias_hybrid", "concepts_matched", "alias_vector_equals_vector_top_k"):
        assert key in q
    assert q["variants"] == ["राहदानी शुल्क"] and q["variants_identical_to_baseline"] is True
    assert q["alias_vector_equals_vector_top_k"] is True
    assert len(q["vector"]) == 4 and "score" in q["vector"][0]  # baseline kept at full depth
    assert len(q["alias_vector"]) == 3  # fused modes cut to k
    assert {"rrf_score", "ranks"} <= set(q["alias_hybrid"][0])
    assert "vector:0" in q["alias_hybrid"][0]["ranks"]
    assert q["keyword_leg_sizes"] == {"keyword:0": 0}


def test_alias_json_refuses_a_single_variant_that_differs_from_baseline():
    res = alias_result(["x"], [uhit(1), uhit(2)], {"vector:0": [uhit(2), uhit(1)]},
                       {"vector:0": [uhit(1)]}, k=2)
    with pytest.raises(RuntimeError, match="single-variant"):
        rr.build_alias_json([res], 2, "local", rr.DEFAULT_QUESTIONS, set())


def test_alias_json_records_variants_and_concept_firing():
    # a Romanized query that the real alias table expands (no database involved)
    text = "passport fee"
    variants = rr.expand_query(text)
    assert len(variants) > 1 and variants[0] == text
    vec = [uhit(1), uhit(2)]
    res = alias_result(variants, vec, {"vector:0": vec, "vector:1": [uhit(2), uhit(5)]},
                       {"vector:0": vec, "keyword:1": [uhit(5)]}, question_text=text, k=2)
    data = rr.build_alias_json([res], 2, "local", rr.DEFAULT_QUESTIONS, set())
    q = data["questions"][0]
    assert q["variants"] == variants and q["n_variants"] == len(variants)
    assert q["variants_identical_to_baseline"] is False
    assert data["affected_scored_ids"] == ["q01"]
    assert data["concept_firing"]["passport"]["expanded"] == ["q01"]
    assert "passport" not in data["concepts_never_matched"]


def test_unjudged_detection_consults_both_verdict_files(tmp_path):
    import json

    def verdicts(name, url):
        path = tmp_path / name
        path.write_text(json.dumps({"questions": {"q01": {"hits": [
            {"source_url": url, "chunk_index": 0, "mark": "r"}]}}}), encoding="utf-8")
        return path

    a, b = verdicts("a.json", "https://a/1"), verdicts("b.json", "https://a/2")
    marks = rr.load_all_marks([a, b])
    assert marks == {("q01", "https://a/1", 0), ("q01", "https://a/2", 0)}
    vec = [uhit(1), uhit(2), uhit(3)]
    res = alias_result(["x"], vec, {"vector:0": vec}, {"vector:0": vec})
    data = rr.build_alias_json([res], 3, "local", rr.DEFAULT_QUESTIONS, marks)
    # chunks 1 (file a) and 2 (file b) are judged; only chunk 3 is left, seen in all three modes
    assert [u["source_url"] for u in data["unjudged"]] == ["https://a/3"]
    assert data["unjudged"][0]["found_in"] == ["vector", "alias_vector", "alias_hybrid"]
    assert data["unjudged_total"] == 1


def test_alias_defaults_read_both_verdict_files():
    assert [p.name for p in rr.VERDICT_PATHS] == ["014b-model.json", "015b-model.json"]
    assert rr.ALIAS_OUT.name == "015c-alias.md"


@pytest.mark.parametrize("existing", ["md", "json"])
def test_alias_refuses_to_overwrite_either_output_file_independently(tmp_path, capsys, existing):
    out = tmp_path / "a.md"
    victim = tmp_path / f"a.{existing}"
    victim.write_text("keep me", encoding="utf-8")
    assert rr.main(["--mode", "alias", "--out", str(out)]) == 1
    err = capsys.readouterr().err
    assert "--force" in err and victim.name in err
    assert victim.read_text(encoding="utf-8") == "keep me"
    assert [p.name for p in tmp_path.iterdir()] == [victim.name]  # the other file was not created


def test_alias_never_writes_to_the_014b_worksheet(capsys):
    assert rr.main(["--mode", "alias", "--out", str(rr.DEFAULT_OUT)]) == 1
    assert "never write" in capsys.readouterr().err
