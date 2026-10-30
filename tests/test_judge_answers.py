"""Tests for eval/judge_answers.py (step 016c). Offline: chunk fetch and retrieval are fakes, and
there is no Postgres. All text here is synthetic (TODO_VERIFY), not real government content."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from eval import judge_answers as ja

RAW_OK = json.dumps({"abstained": False, "claims": [
    {"text": "rejected claim A", "source_ids": [2], "span": "span A"},
    {"text": "rejected claim B", "source_ids": [1], "span": "span B"}]})


def src(n):
    return {"source_id": n, "source_url": f"https://example.invalid/{n}", "chunk_index": n,
            "office_name": f"office {n} TODO_VERIFY", "title": "t", "crawl_date": "2026-10-17"}


def report():
    return [
        {"id": "q01", "question": "served question", "status": "answered", "reason": "",
         "problem_codes": [], "claims": [
             {"text": "claim one", "source_ids": [1], "span": "span one"},
             {"text": "claim two", "source_ids": [1, 2], "span": "span two"}],
         "sources": [src(1), src(2)]},
        {"id": "q02", "question": "refused question", "status": "abstained",
         "reason": "sources do not cover this", "problem_codes": [], "claims": [], "sources": []},
        {"id": "q03", "question": "rejected question", "status": "abstained", "reason": "rejected",
         "problem_codes": ["span_not_in_cited"], "claims": [], "sources": [], "rejected_raw": RAW_OK},
        {"id": "q04", "question": "garbled question", "status": "abstained", "reason": "rejected",
         "problem_codes": ["x"], "claims": [], "sources": [], "rejected_raw": "not json at all"},
    ]


def fake_fetch(url, idx):
    return {"text": f"FULLTEXT-{idx}", "is_ocr": False, "office_name": "off", "crawl_date": "2026-10-17"}


def fake_retrieve(question, **kw):
    return [SimpleNamespace(source_url=f"https://hit.invalid/{i}", chunk_index=i, office_name="o",
                            text=f"HITTEXT-{i}", crawl_date=date(2026, 1, 1)) for i in (1, 2)]


def sheet(counts=ja.RUN_COUNTS, rows=None, retrieve_fn=fake_retrieve):
    return ja.build_worksheet(rows or report(), fetch_chunk=fake_fetch, retrieve_fn=retrieve_fn,
                              counts=counts)


# ---- worksheet


def test_served_claim_shows_full_chunk_for_each_cited_source():
    text = sheet()
    assert "### q01 claim 1" in text and "### q01 claim 2" in text
    assert "span one" in text and "FULLTEXT-1" in text and "FULLTEXT-2" in text
    assert "https://example.invalid/2" in text and "is_ocr: False" in text


def test_rejected_row_is_parsed_and_shows_re_retrieved_hits():
    text = sheet()
    assert "rejected claim A" in text and "rejected claim B" in text
    assert "FULLTEXT-1" in text and "https://hit.invalid/2" in text


def test_unparseable_rejected_raw_is_reported_and_does_not_stop_the_sheet():
    text = sheet()
    assert "### q04" in text and "could not be parsed" in text
    assert "### q02" in text  # the section after it still got built


def test_refusal_row_shows_reason_and_hits_but_rejected_row_is_not_a_refusal():
    text = sheet()
    assert "sources do not cover this" in text
    assert "## 3. Partial-coverage refusals (1)" in text


def test_retrieval_failure_is_one_line_and_does_not_leak_message():
    def boom(*a, **k):
        raise RuntimeError("SECRET-DSN-MESSAGE")

    text = sheet(retrieve_fn=boom)
    assert "re-retrieval failed (RuntimeError)" in text and "SECRET-DSN-MESSAGE" not in text


def test_header_records_counts_and_warns_only_on_drift():
    ok = sheet(counts=ja.RUN_COUNTS)
    assert "- documents: 8495" in ok and "- chunks: 30894" in ok and "WARNING" not in ok
    moved = sheet(counts=(8500, 31000))
    assert "WARNING" in moved and "8500" in moved and "31000" in moved


def test_chunk_containing_backticks_cannot_break_the_fence():
    fenced = ja._fence("a ``` b")
    assert fenced.startswith("````") and fenced.endswith("````")


# ---- template


def test_template_has_one_null_entry_per_claim_and_refusal():
    t = ja.build_template(report())
    assert [(e["question_id"], e["claim_index"]) for e in t["claims"]] == [("q01", 1), ("q01", 2)]
    assert [e["question_id"] for e in t["refusals"]] == ["q02"]
    assert len(t["rejected_claims"]) == 2  # q03 parses to two claims; q04 contributes none
    entries = t["claims"] + t["rejected_claims"] + t["refusals"]
    assert all(e["verdict"] is None and e["note"] == "" for e in entries)
    prov = t["provenance"]
    assert prov["human_verified"] is False and prov["judged_by"] == "TODO_VERIFY"
    assert set(prov["scale"]) == {"g", "p", "u", "w", "x"}


def test_template_refuses_to_overwrite_without_force(tmp_path):
    path = tmp_path / "v.json"
    path.write_text("HAND WRITTEN", encoding="utf-8")
    with pytest.raises(FileExistsError):
        ja.write_template(report(), path)
    assert path.read_text(encoding="utf-8") == "HAND WRITTEN"
    ja.write_template(report(), path, force=True)
    assert json.loads(path.read_text(encoding="utf-8"))["claims"]


# ---- validation and scoring


def filled(**over):
    t = ja.build_template(report())
    verdicts = {("q01", 1): "g", ("q01", 2): "u"}
    for e in t["claims"]:
        e["verdict"] = verdicts[(e["question_id"], e["claim_index"])]
    for e, v in zip(t["rejected_claims"], ["w", "p"], strict=True):
        e["verdict"] = v
    t["refusals"][0]["verdict"] = "m"
    t.update(over)
    return t


def test_complete_valid_file_validates():
    ja.validate(report(), filled())


def test_unknown_verdict_code_rejected():
    t = filled()
    t["claims"][0]["verdict"] = "z"
    with pytest.raises(ja.VerdictError, match="unknown verdict 'z'"):
        ja.validate(report(), t)


def test_missing_claim_rejected():
    t = filled()
    del t["claims"][1]
    with pytest.raises(ja.VerdictError, match="no entry for"):
        ja.validate(report(), t)


def test_extra_claim_rejected():
    t = filled()
    t["claims"].append({"question_id": "q01", "claim_index": 9, "verdict": "g", "note": ""})
    with pytest.raises(ja.VerdictError, match="not in the report"):
        ja.validate(report(), t)


def test_duplicate_entry_rejected():
    t = filled()
    t["claims"].append(dict(t["claims"][0]))
    with pytest.raises(ja.VerdictError, match="duplicate"):
        ja.validate(report(), t)


def test_unhashable_question_id_is_a_reported_error():
    t = filled()
    t["claims"][0]["question_id"] = ["q01"]
    with pytest.raises(ja.VerdictError, match="malformed entry"):
        ja.validate(report(), t)


def test_unhashable_verdict_is_a_reported_error():
    t = filled()
    t["claims"][0]["verdict"] = ["g"]
    with pytest.raises(ja.VerdictError, match="unknown verdict"):
        ja.validate(report(), t)


def test_top_level_non_object_is_a_reported_error():
    with pytest.raises(ja.VerdictError, match="must be an object"):
        ja.validate(report(), [1, 2])


def test_wrong_scale_for_refusal_rejected():
    t = filled()
    t["refusals"][0]["verdict"] = "g"  # a claim code is not a refusal code
    with pytest.raises(ja.VerdictError, match="unknown verdict"):
        ja.validate(report(), t)


def test_null_is_unjudged_and_marked_incomplete_not_a_pass():
    text = ja.score(report(), ja.build_template(report()))
    assert "not yet judged: 2" in text and "INCOMPLETE" in text and "UNGROUNDED (u): 0" in text


def test_score_arithmetic():
    text = ja.score(report(), filled())
    assert "g: 1" in text and "u: 1" in text and "p: 0" in text
    assert "UNGROUNDED (u): 1" in text and "RECOMBINED (w): 0" in text
    assert "Questions with a u, w or x claim: q01" in text
    assert "Rejected claims: 2 (g=0, p=1, u=0, w=1, x=0, not yet judged=0)" in text
    assert "missed m=1" in text and "Questions with a missed refusal: q02" in text
    assert "INCOMPLETE" not in text


def test_x_is_accepted_for_served_and_rejected_claims_but_not_for_refusals():
    t = filled()
    t["claims"][0]["verdict"] = "x"
    t["rejected_claims"][0]["verdict"] = "x"
    ja.validate(report(), t)
    t["refusals"][0]["verdict"] = "x"
    with pytest.raises(ja.VerdictError, match="unknown verdict 'x'"):
        ja.validate(report(), t)


def test_x_counts_in_combined_headline_but_not_in_u_alone():
    t = filled()  # q01: g, u
    t["claims"][0]["verdict"] = "x"  # now q01: x, u
    text = ja.score(report(), t)
    assert "UNGROUNDED (u): 1" in text and "OFF-TARGET (x): 1" in text
    assert "SHOULD NOT HAVE BEEN SERVED (u + x): 2" in text
    # x alone (no u) must still trip the combined number and list the question
    t["claims"][1]["verdict"] = "g"
    text = ja.score(report(), t)
    assert "UNGROUNDED (u): 0" in text and "SHOULD NOT HAVE BEEN SERVED (u + x): 1" in text
    assert "Questions with a u, w or x claim: q01" in text


def test_old_four_code_file_without_x_still_scores():
    # A file written before x existed simply never uses it; its scale block may lack x.
    t = filled()
    for k in ("x",):
        t["provenance"]["scale"].pop(k, None)
    assert "SHOULD NOT HAVE BEEN SERVED (u + x): 1" in ja.score(report(), t)


# ---- CLI wiring (no DB)


def test_cli_template_then_score_round_trip(tmp_path, capsys):
    rep, ver = tmp_path / "r.jsonl", tmp_path / "v.json"
    rep.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in report()) + "\n", encoding="utf-8")
    assert ja.main(["--template", "--report", str(rep), "--verdicts", str(ver)]) == 0
    assert ja.main(["--template", "--report", str(rep), "--verdicts", str(ver)]) == 1  # guard
    assert ja.main(["--score", "--report", str(rep), "--verdicts", str(ver)]) == 0
    assert "INCOMPLETE" in capsys.readouterr().out


def test_cli_worksheet_uses_injected_store(tmp_path, capsys):
    rep, out = tmp_path / "r.jsonl", tmp_path / "w.md"
    rep.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in report()) + "\n", encoding="utf-8")
    store = SimpleNamespace(counts=lambda: (1, 2), fetch_chunk=fake_fetch)
    code = ja.main(["--worksheet", "--report", str(rep), "--out", str(out)], store=store,
                   retrieve_fn=fake_retrieve)
    assert code == 0 and "WARNING" in out.read_text(encoding="utf-8")
    assert "WARNING" in capsys.readouterr().out


def test_hit_text_is_the_fallback_when_the_chunk_lookup_misses():
    text = ja.build_worksheet(report(), fetch_chunk=lambda u, i: None, retrieve_fn=fake_retrieve,
                              counts=ja.RUN_COUNTS)
    assert "HITTEXT-1" in text and "CHUNK NOT FOUND" in text


# ---- 017b-7a: the judge re-retrieves the way the row was answered

def _calls_for(rows):
    seen = []

    def spy(question, **kw):
        seen.append(kw)
        return fake_retrieve(question)

    ja.build_worksheet(rows, fetch_chunk=fake_fetch, retrieve_fn=spy, counts=ja.RUN_COUNTS)
    return seen


def test_judge_re_retrieves_with_the_rows_recorded_mode_and_k():
    rows = [dict(r, mode="alias", k=7) for r in report()]
    seen = _calls_for(rows)
    assert seen and all(kw["mode"] == "alias" and kw["k"] == 7 for kw in seen)


def test_row_without_mode_falls_back_to_vector():
    seen = _calls_for(report())  # old 016b-style rows: no mode, no k
    assert seen and all(kw["mode"] == "vector" and kw["k"] == ja.REFUSAL_K for kw in seen)


def test_run_counts_flag_sets_expected_counts(tmp_path, capsys):
    rep, out = tmp_path / "r.jsonl", tmp_path / "w.md"
    rep.write_text("\n".join(json.dumps(r) for r in report()) + "\n", encoding="utf-8")
    store = SimpleNamespace(counts=lambda: (1, 2), fetch_chunk=fake_fetch)
    args = ["--worksheet", "--report", str(rep), "--out", str(out), "--run-counts", "1,2"]
    assert ja.main(args, store=store, retrieve_fn=fake_retrieve) == 0
    assert "WARNING" not in out.read_text(encoding="utf-8")
    assert "WARNING" not in capsys.readouterr().out


def test_worksheet_title_names_report_and_uses_row_k():
    rows = report()
    for r in rows:
        r["k"] = 7
    text = ja.build_worksheet(rows, fetch_chunk=fake_fetch, retrieve_fn=fake_retrieve,
                              counts=ja.RUN_COUNTS, report_name="x.jsonl")
    assert text.startswith("# Answer-quality worksheet: x.jsonl\n")
    assert "016c" not in text.splitlines()[0]
    assert "Top-7 hits" in text and "Top-5 hits" not in text


@pytest.mark.parametrize("bad", ["12", "a,b", "1,2,3", "", "0,5", "5,-1"])
def test_malformed_run_counts_exits_cleanly(bad, capsys):
    with pytest.raises(SystemExit) as exc:
        # "=" form so argparse does not read a leading/embedded dash as a flag
        ja.main(["--score", f"--run-counts={bad}"])
    assert exc.value.code == 2
    assert "Traceback" not in capsys.readouterr().err
