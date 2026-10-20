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
