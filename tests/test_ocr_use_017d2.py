"""Offline tests for step 017d-2: re-gating, using gated OCR text in chunks, lifting `reocr`.

No Tesseract, no data/, no model. Texts are generic filler, not government facts.
"""

from __future__ import annotations

import json

from processing import chunk, chunk_run, ocr_run
from processing.chunk import gap_marker
from processing.dedup_run import ocr_page_usage, pages_text
from rag.selection import (
    RULE_DAMAGE,
    VERDICT_DROP,
    VERDICT_REOCR,
    DamageVerdict,
    ocr_recovered,
    recovered_reocr,
    reocr_queue,
    select,
    unaccounted_reocr,
)
from tests.test_chunk import make_plan, plan_entry, tag_for, words
from tests.test_ocr_reviewed import CLEAN_NEPALI, SHA_A, Workspace

GARBAGE = "\n".join(["FI We adel BT Weert AIST"] * 10)


def page(n: int, text: str, gate: str | None, confidence: float | None = 90.0) -> dict:
    out = {
        "page": n, "status": "ok", "text": text, "mean_confidence": confidence,
        "char_count": len(text),
    }  # fmt: skip
    if gate is not None:
        out["gate"] = {"gate": gate, "reasons": [], "measures": {}}
    return out


def gated_record(*pages: dict) -> dict:
    counts = {g: sum(1 for p in pages if p["gate"]["gate"] == g) for g in ("pass", "fail", "empty")}
    return {"pages": list(pages), "gate_summary": counts}


# ------------------------------------------------------------------ 1. the re-gate path -------


def test_regate_rewrites_only_the_gate_fields_from_stored_text_and_confidence():
    old = {
        "body_sha256": SHA_A, "url": "u", "ocr": {"engine": "tesseract"}, "complete": True,
        "work_list": {"source": "ocr_triage_reviewed.toml"},
        "pages": [
            {**page(1, CLEAN_NEPALI, "pass")},
            {**page(2, GARBAGE, "pass", confidence=45.0)},  # passed before the 4th measure existed
        ],
        "gate_summary": {"pass": 2},
    }  # fmt: skip
    new = ocr_run.regate_record(old)
    assert [p["gate"]["gate"] for p in new["pages"]] == ["pass", "fail"]
    assert new["gate_summary"]["failed_pages"] == [2]
    assert new["gate_thresholds"]["min_mean_confidence"] == 70.0
    assert new["gate_provenance"] == {"regated_from_stored_text": True}
    # Everything that is not a gate field is byte-for-byte what it was.
    assert [p["text"] for p in new["pages"]] == [p["text"] for p in old["pages"]]
    for key in ("body_sha256", "url", "ocr", "complete", "work_list"):
        assert new[key] == old[key]


def test_regate_reviewed_rewrites_files_and_index_without_any_ocr(tmp_path, monkeypatch):
    ws = Workspace(tmp_path, monkeypatch)
    ws.page_texts = [CLEAN_NEPALI, GARBAGE, ""]
    ws.add(SHA_A)
    ws.run()
    path = ws.out_dir / "ocr" / f"{SHA_A}.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    # Real Tesseract is unsure of garbage; the fake gave every page 90, so lower page 2 by hand.
    stored["pages"][1]["mean_confidence"] = 40.0
    path.write_text(json.dumps(stored, ensure_ascii=False), encoding="utf-8")
    ws.calls.clear()
    monkeypatch.setattr(ocr_run, "ocr_pdf", lambda *a: (_ for _ in ()).throw(AssertionError("OCR")))

    pairs = ocr_run.regate_reviewed(ws.verdicts(), ws.out_root, ws.raw)

    assert len(pairs) == 1 and ws.calls == []
    record = ws.record(SHA_A)
    assert [p["gate"]["gate"] for p in record["pages"]][1] == "fail"
    index_row = json.loads((ws.out_dir / "ocr" / "index.jsonl").read_text("utf-8").splitlines()[0])
    assert index_row["gate_summary"]["fail"] == 1 and "pages" not in index_row
    assert not list((ws.out_dir / "ocr").glob("*.tmp"))  # atomic write left no temp file


# -------------------------------------------------------- 2. only pass pages become text --------


def test_pages_text_uses_only_pass_pages_of_a_gated_record():
    record = gated_record(page(1, "alpha", "pass"), page(2, "junk", "fail"), page(3, "", "empty"),
                          page(4, "omega", "pass"))  # fmt: skip
    marker = gap_marker(2, 3)
    assert pages_text(record) == f"alpha\n\n{marker}\n\nomega"
    assert ocr_page_usage(record) == {"pages_used": 2, "skipped_fail": 1, "skipped_empty": 1}


def test_gap_markers_cover_each_run_including_leading_and_trailing():
    record = gated_record(page(1, "x", "fail"), page(2, "a", "pass"), page(3, "b", "pass"),
                          page(4, "j", "fail"), page(5, "c", "pass"), page(6, "j", "fail"))  # fmt: skip
    assert pages_text(record) == "\n\n".join(
        [gap_marker(1, 1), "a\nb", gap_marker(4, 4), "c", gap_marker(6, 6)]
    )
    assert "[पृष्ठ 1 हटाइयो / pages 1 omitted" in pages_text(record)


def test_no_gap_in_a_gated_record_leaves_text_unchanged():
    record = gated_record(page(1, "alpha", "pass"), page(2, "beta", "pass"))
    assert pages_text(record) == "alpha\nbeta"


def test_no_chunk_spans_a_gap_marker(monkeypatch):
    monkeypatch.setattr(chunk, "TARGET_TOKENS", 200)  # big: greedy packing would span the gap
    monkeypatch.setattr(chunk, "OVERLAP_TOKENS", 10)
    monkeypatch.setattr(chunk, "MAX_TOKENS", 400)
    monkeypatch.setattr(chunk, "ATOM_LIMIT", 390)
    left = "\n".join(f"LEFT{i} शुल्क" for i in range(5))
    right = "\n".join(f"RIGHT{i} विवरण" for i in range(5))
    record = gated_record(page(1, left, "pass"), page(2, "junk", "fail"), page(3, right, "pass"))
    text = pages_text(record)
    chunks = chunk.chunk_text(text, words)
    assert len(chunks) >= 2
    for c in chunks:
        assert not ("LEFT" in c.text and "RIGHT" in c.text)
    marked = [c for c in chunks if "omitted: unreadable OCR" in c.text]
    assert len(marked) == 1 and "RIGHT" not in marked[0].text
    assert chunks[marked[0].index + 1].overlap_chars == 0
    # The round-trip invariant still holds.
    assert "".join(c.text[c.overlap_chars:] for c in chunks) == text


def test_an_ungated_009_record_still_uses_every_page_and_has_no_usage():
    record = {"pages": [page(1, "alpha", None), page(2, "beta", None)]}
    assert pages_text(record) == "alpha\nbeta" and ocr_page_usage(record) is None


def test_a_page_without_a_verdict_in_a_gated_record_is_left_out():
    record = {"pages": [page(1, "alpha", "pass"), page(2, "beta", None)],
              "gate_summary": {"pass": 1, "fail": 0, "empty": 0}}  # fmt: skip
    assert pages_text(record) == f"alpha\n\n{gap_marker(2, 2)}"  # left out, and visibly so


def test_chunks_of_a_gated_record_carry_the_usage_and_others_do_not(monkeypatch):
    monkeypatch.setattr(chunk, "TARGET_TOKENS", 20)
    monkeypatch.setattr(chunk, "OVERLAP_TOKENS", 4)
    monkeypatch.setattr(chunk, "MAX_TOKENS", 40)
    monkeypatch.setattr(chunk, "ATOM_LIMIT", 36)
    text = "\n".join(" ".join(f"शब्द{i}x{j}" for j in range(7)) for i in range(30))
    plan = make_plan({
        "a": plan_entry("https://x.test/a", authoritative_text="ocr"),
        "b": plan_entry("https://x.test/b"),
    })  # fmt: skip
    tags = {"a": tag_for("a", "https://x.test/a", is_ocr=True), "b": tag_for("b", "https://x.test/b")}
    usage = {"a": {"pages_used": 3, "skipped_fail": 1, "skipped_empty": 0}}
    rows, *_ = chunk.chunk_all(plan, tags, {"a": text, "b": text}, words, usage)
    a_rows = [r for r in rows if r["content_hash"] == "a"]
    assert a_rows and all(r["ocr_gate"] == usage["a"] and r["is_ocr"] is True for r in a_rows)
    assert all("ocr_gate" not in r for r in rows if r["content_hash"] == "b")


def test_ocr_gate_usage_reads_only_included_ocr_records(tmp_path):
    ocr_dir = tmp_path / "ocr"
    ocr_dir.mkdir()
    record = gated_record(page(1, "alpha", "pass"), page(2, "junk", "fail"))
    (ocr_dir / "a.json").write_text(json.dumps(record), encoding="utf-8")
    plan = make_plan({
        "a": plan_entry("https://x.test/a", authoritative_text="ocr"),
        "b": plan_entry("https://x.test/b"),  # a text-layer record: no file needed, not read
        "c": plan_entry("https://x.test/c", authoritative_text="ocr", include_in_chunking=False),
    })  # fmt: skip
    assert chunk_run.ocr_gate_usage(plan, ocr_dir) == {
        "a": {"pages_used": 1, "skipped_fail": 1, "skipped_empty": 0}
    }


# ------------------------------------------------------------- 3. lifting `reocr` -------------

URL = "https://a.gov.np/recovered-form"
CLEAN = " ".join(["नेपाल"] * 60)
DAMAGED = " ".join(["िनम"] * 30 + ["नेपाल"] * 30)
EVIDENCE = {"pages_used": 2, "skipped_fail": 1, "skipped_empty": 0}


def doc(text: str, *, ocr_gate=None, is_ocr=False, n=2, url=URL, title="सापटी माग फारम"):
    extra = {"is_ocr": is_ocr, **({"ocr_gate": ocr_gate} if ocr_gate else {})}
    return [
        {
            "site": "a.gov.np", "source_url": url, "content_hash": "h", "chunk_index": i,
            "title": title, "citation_urls": [url], "text": text, **extra,
        }
        for i in range(n)
    ]  # fmt: skip


def verdicts(kind: str, url: str = URL) -> dict:
    return {url: DamageVerdict(url, kind, "2026-10-21", "reason")}


def test_reocr_is_lifted_when_the_chunks_come_from_a_gated_ocr_record_that_reads_clean():
    decisions = select(doc(CLEAN, ocr_gate=EVIDENCE, is_ocr=True, n=3), verdicts=verdicts("reocr"))
    assert all(d.kept for d in decisions)
    assert reocr_queue(decisions) == []
    assert recovered_reocr(decisions) == [
        {"source_url": URL, "title": "सापटी माग फारम", "chunks": 3}
    ]


def test_reocr_still_drops_and_queues_when_the_text_layer_is_what_we_have():
    decisions = select(doc(DAMAGED), verdicts=verdicts("reocr"))
    assert not any(d.kept for d in decisions)
    assert [e["chunks"] for e in reocr_queue(decisions)] == [2]
    assert recovered_reocr(decisions) == []


def test_damaged_ocr_still_drops_and_stays_queued():
    decisions = select(doc(DAMAGED, ocr_gate=EVIDENCE, is_ocr=True), verdicts=verdicts("reocr"))
    assert not any(d.kept for d in decisions)
    assert {d.rule for d in decisions} == {RULE_DAMAGE}
    assert [e["chunks"] for e in reocr_queue(decisions)] == [2]  # not recovered


def test_no_pass_page_used_is_no_evidence():
    nothing = {"pages_used": 0, "skipped_fail": 3, "skipped_empty": 0}
    assert not ocr_recovered(doc(CLEAN, ocr_gate=nothing, is_ocr=True)[0])
    assert not ocr_recovered(doc(CLEAN, is_ocr=True)[0])  # 009-style OCR chunk: no gate record
    assert not ocr_recovered(doc(CLEAN, ocr_gate=EVIDENCE, is_ocr=False)[0])
    assert ocr_recovered(doc(CLEAN, ocr_gate=EVIDENCE, is_ocr=True)[0])
    decisions = select(doc(CLEAN, ocr_gate=nothing, is_ocr=True), verdicts=verdicts("reocr"))
    assert recovered_reocr(decisions) == []  # kept as clean text, but not claimed as recovered


def test_every_reocr_verdict_is_recovered_or_queued_else_named():
    other = "https://a.gov.np/vanished"
    both = {**verdicts("reocr"), **verdicts("reocr", other), **verdicts("drop", "https://a/d")}
    decisions = select(doc(CLEAN, ocr_gate=EVIDENCE, is_ocr=True), verdicts=both)
    assert unaccounted_reocr(decisions, both) == [other]  # URL has no chunk at all
    queued = select(doc(DAMAGED), verdicts=verdicts("reocr"))
    assert unaccounted_reocr(queued, verdicts("reocr")) == []


def test_drop_verdicts_are_untouched_even_with_gate_evidence():
    decisions = select(doc(DAMAGED, ocr_gate=EVIDENCE, is_ocr=True), verdicts=verdicts("drop"))
    assert not any(d.kept for d in decisions)
    assert {d.verdict for d in decisions} == {VERDICT_DROP}
    assert reocr_queue(decisions) == [] and recovered_reocr(decisions) == []
    assert VERDICT_REOCR == "reocr"
