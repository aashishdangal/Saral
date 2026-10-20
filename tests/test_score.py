"""Tests for eval/score.py: synthetic verdicts and results, no database."""

import json

import pytest

from eval import score


def hit(n):
    return {"source_url": f"http://x/{n}", "chunk_index": 0}


def fhit(n, legs=("vector", "keyword")):
    return {**hit(n), "ranks": {leg: 1 for leg in legs}}


def question(qid="q1", expect="answerable", vector=(), keyword=(), fused=(), overlap=0):
    return {"id": qid, "expect": expect, "lang": "en", "overlap": overlap,
            "vector": [hit(n) for n in vector], "keyword": [hit(n) for n in keyword],
            "fused": [fhit(n) if not isinstance(n, tuple) else fhit(*n) for n in fused]}


def marks_for(qid, **by_doc):
    """marks_for("q1", d1="r") -> {("q1", "http://x/1", 0): "r"}"""
    return {(qid, f"http://x/{name[1:]}", 0): m for name, m in by_doc.items()}


def test_hit_counts_r_only_and_ignores_p():
    assert score.metrics([["p", "p", "n", "p", "p"]])["hit"] == 0
    assert score.metrics([["p", "n", "r", "n", "n"]])["hit"] == 1


def test_precision_at_1_only_looks_at_rank_1():
    assert score.metrics([["n", "r", "r", "r", "r"]])["p1"] == 0
    assert score.metrics([["r", "n", "n", "n", "n"]])["p1"] == 1
    assert score.metrics([["p", "r", "n", "n", "n"]])["p1"] == 0


def test_mrr_zero_without_r_and_one_third_for_third():
    assert score.metrics([["p", "n", "n", "p", "n"]])["mrr"] == 0
    assert score.metrics([["n", "p", "r", "r", "n"]])["mrr"] == pytest.approx(1 / 3)


def test_not_in_corpus_excluded_from_every_mean():
    qs = [question("q1", vector=[1]), question("q2", expect="not-in-corpus", vector=[2])]
    marks = {**marks_for("q1", d1="r"), **marks_for("q2", d2="r")}
    m = score.mode_metrics(score.scored(qs), "vector", marks)
    assert (m["n"], m["hit"], m["p1"]) == (1, 1, 1)


def test_conflicting_marks_across_files_raise(tmp_path):
    def write(name, mark):
        p = tmp_path / name
        p.write_text(json.dumps({"questions": {"q1": {"hits": [
            {"source_url": "http://x/1", "chunk_index": 0, "mark": mark}]}}}), encoding="utf-8")
        return p

    a, b, c = write("a.json", "r"), write("b.json", "p"), write("c.json", "r")
    with pytest.raises(ValueError, match="q1"):
        score.load_verdicts([a, b])
    assert score.load_verdicts([a, c]) == {("q1", "http://x/1", 0): "r"}  # agreeing is fine


def test_unmarked_hit_is_reported_not_counted_as_a_miss():
    q = question(vector=[1, 2], fused=[1, 2])
    marks = marks_for("q1", d1="n")  # d2 never judged
    m = score.mode_metrics([q], "vector", marks)
    assert m["unmarked"] == 1 and m["undetermined"] == 1
    assert "UNMARKED" in score.coverage_lines([q], marks)[0]
    assert "INCOMPLETE" in "\n".join(score.headline([q], marks))
    # Once everything is judged the warning disappears.
    full = marks_for("q1", d1="n", d2="n")
    assert score.mode_metrics([q], "vector", full)["undetermined"] == 0
    assert "INCOMPLETE" not in "\n".join(score.headline([q], full))


def test_regression_and_rescue_detection():
    lost = question("q1", vector=[1], fused=[2])
    rescued = question("q2", vector=[3], fused=[4])
    marks = {**marks_for("q1", d1="r", d2="n"), **marks_for("q2", d3="n", d4="r")}
    assert score.regressions([lost, rescued], marks) == (["q1"], ["q2"])


def test_same_chunk_gets_its_own_mark_per_question():
    # One chunk (http://x/1, 0) judged r for q1 but n for q2: relevance is per question, so the
    # join key must include the question id. Dropping it would make this 2/2 or 0/2.
    qs = [question("q1", vector=[1]), question("q2", vector=[1])]
    marks = {("q1", "http://x/1", 0): "r", ("q2", "http://x/1", 0): "n"}
    assert score.top_marks(qs[0], "vector", marks) == ["r"]
    assert score.top_marks(qs[1], "vector", marks) == ["n"]
    m = score.mode_metrics(qs, "vector", marks)
    assert (m["hit"], m["n"]) == (1, 2)


def test_prose_reads_constants_from_provenance_and_does_not_say_hurt():
    qs = [question("q1", vector=[1], fused=[2]), question("q2", vector=[3], fused=[3])]
    marks = {**marks_for("q1", d1="r", d2="n"), **marks_for("q2", d3="r")}
    prov = {"RRF_K": 7, "FUSE_FETCH": 11}
    text = " ".join(score.verdict_prose(qs, marks, prov))
    assert "RRF_K=7 / FUSE_FETCH=11" in text
    assert "is not better than" in text and "hurt" not in text
    assert "precision@1 down" in text and "hit@5 down" in text


def test_keyword_only_contribution_counts_marks():
    q = question(fused=[(1, ("keyword",)), (2, ("vector", "keyword")), (3, ("keyword",))])
    marks = marks_for("q1", d1="r", d2="p", d3="n")
    dist = score.keyword_contribution([q], marks)
    assert dist["keyword-only"] == {"r": 1, "n": 1}
    assert dist["both"] == {"p": 1}
