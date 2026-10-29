"""Offline tests for eval/score_urls.py: hand-built hits, no DB, no model, no network."""

from __future__ import annotations

import json

import pytest

from eval import score_urls as su


def hit(url, score=0.5, idx=0, cites=None, text=None):
    h = {"source_url": url, "citation_urls": cites, "chunk_index": idx, "score": score}
    if text is not None:
        h["text"] = text
    return h


def q(qid, subs, lang="ne", split="tune", expect="answerable"):
    return {"id": qid, "question": "x", "lang": lang, "split": split, "expect": expect,
            "expected_url_substrings": subs}


def test_match_on_source_url_and_citation_urls():
    assert su.is_relevant(hit("https://a.gov.np/passport/x"), ["passport"])
    assert su.is_relevant(hit("https://a.gov.np/other", cites=["https://b.gov.np/passport"]),
                          ["passport"])
    assert not su.is_relevant(hit("https://a.gov.np/other", cites=["https://b/c"]), ["passport"])
    assert not su.is_relevant(hit("https://a.gov.np/Passport"), ["passport"])  # case-sensitive
    assert not su.is_relevant(hit("https://a.gov.np/x"), [])


def test_metrics_known_answers():
    qs = [q("a", ["P"]), q("b", ["P"]), q("c", ["P"])]
    hits = {
        "a": [hit("P1"), hit("z")],           # rank 1
        "b": [hit("z"), hit("z2"), hit("P")],  # rank 3
        "c": [hit("z"), hit("y")],            # miss
    }
    s = su.score(qs, hits, k=3)["summary"]["overall"]
    assert (s["n"], s["hit_at_k"], s["p_at_1"]) == (3, 2, 1)
    assert s["mrr"] == pytest.approx((1 + 1 / 3 + 0) / 3)


def test_k_cuts_the_list():
    s = su.score([q("a", ["P"])], {"a": [hit("z"), hit("P")]}, k=1)["summary"]["overall"]
    assert s["hit_at_k"] == 0


def test_not_in_corpus_and_unlabelled_excluded_and_counted():
    qs = [q("a", ["P"]), q("u", []), q("n", [], expect="not-in-corpus")]
    hits = {"a": [hit("P")], "u": [hit("z")], "n": [hit("z", score=0.31234)]}
    s = su.score(qs, hits)["summary"]
    assert s["n_scored"] == 1 and s["overall"]["n"] == 1
    assert s["unlabelled_ids"] == ["u"]
    assert s["not_in_corpus"] == [{"id": "n", "top1_score": 0.3123}]


def test_zero_scored_does_not_crash():
    result = su.score([q("u", []), q("v", [])], {"u": [hit("z")]})
    s = result["summary"]
    assert s["n_scored"] == 0 and s["overall"]["mrr"] is None
    line = su.summary_line(s, "vector")
    assert "0 scored, 2 unlabelled" in line
    assert "0/0" not in line and "0/0" not in su.render_md(result, "vector")


def test_breakdowns_by_lang_and_split():
    qs = [q("a", ["P"], lang="ne", split="tune"), q("b", ["P"], lang="en", split="holdout")]
    s = su.score(qs, {"a": [hit("P")], "b": [hit("z")]})["summary"]
    assert s["by_lang"]["ne"]["hit_at_k"] == 1 and s["by_lang"]["en"]["hit_at_k"] == 0
    assert s["by_split"]["tune"]["n"] == 1 and s["by_split"]["holdout"]["hit_at_k"] == 0


def test_diversity_counts_all_questions_with_hits():
    qs = [q("a", ["P"]), q("u", []), q("n", [], expect="not-in-corpus"), q("e", ["P"])]
    hits = {
        "a": [hit("d1"), hit("d1", idx=1), hit("d1", idx=2), hit("d2")],  # max 3
        "u": [hit("d1"), hit("d2")],                                      # max 1
        "n": [hit("d1"), hit("d1", idx=1)],                               # max 2
        "e": [],                                                          # no hits: ignored
    }
    d = su.score(qs, hits)["summary"]["diversity"]
    assert d["n_questions"] == 3
    assert d["mean_max_per_document"] == pytest.approx(2.0)
    assert d["crowded_ge_3"] == 1


def test_main_refuses_overwrite_and_writes_no_text(tmp_path, monkeypatch):
    qfile = tmp_path / "q.jsonl"
    qfile.write_text(json.dumps({**q("a", ["P"]), "service": "s"}) + "\n", encoding="utf-8")
    secret = "PERSONAL DATA SHOULD NOT APPEAR"
    monkeypatch.setattr(su, "retrieve_all",
                        lambda *a, **kw: {"a": [hit("P", text=secret)]})
    monkeypatch.setattr("rag.search.check_k", lambda k: k)
    out = tmp_path / "out"
    argv = ["--questions", str(qfile), "--out-dir", str(out)]
    assert su.main(argv) == 0
    raw = (out / "017-vector.json").read_text(encoding="utf-8")
    assert secret not in raw and '"text"' not in raw
    assert secret not in (out / "017-vector.md").read_text(encoding="utf-8")
    assert su.main(argv) == 1  # refuses to overwrite
    assert su.main(argv + ["--force"]) == 0


@pytest.mark.parametrize("mode", ["vector", "alias"])
def test_exact_flag_reaches_retrieve_and_uses_separate_report_names(tmp_path, monkeypatch, mode):
    import rag.ask

    seen = []

    def fake_retrieve(question, **kw):
        seen.append(kw)
        return [hit("P")]

    monkeypatch.setattr(rag.ask, "retrieve", fake_retrieve)
    monkeypatch.setattr("rag.search.check_k", lambda k: k)
    qfile = tmp_path / "q.jsonl"
    qfile.write_text(json.dumps({**q("a", ["P"]), "service": "s"}) + "\n", encoding="utf-8")
    out = tmp_path / "out"
    base = ["--questions", str(qfile), "--out-dir", str(out), "--mode", mode]
    assert su.main(base) == 0
    assert "exact" not in seen[-1]  # default call is unchanged
    assert su.main(base + ["--exact"]) == 0
    assert seen[-1]["exact"] is True and seen[-1]["mode"] == mode
    assert (out / f"017-{mode}.json").exists() and (out / f"017-{mode}-exact.json").exists()
