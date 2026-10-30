"""Offline tests for scripts/ocr_triage_017e.py: row building and reconciliation, with fakes."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from rag.selection import DamageVerdict, select

_SPEC = importlib.util.spec_from_file_location(
    "ocr_triage_017e", Path(__file__).resolve().parent.parent / "scripts" / "ocr_triage_017e.py"
)
triage = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(triage)

# Preeti-as-Unicode: every word opens on a combining mark (the damage signature). 60 words > 50.
DAMAGED = " ".join(["ाकखग"] * 60)
CLEAN = " ".join(["नेपाल"] * 60)


def chunk(url, text, *, site="a.gov.np", title="सेवा", index=0, chash="h1"):
    return {
        "source_url": url, "content_hash": chash, "chunk_index": index, "text": text,
        "title": title, "site": site, "document_type": None, "is_ocr": False,
    }


def facts(site, chash, url):
    return {"kind": "pdf", "pages": 10, "pages_source": "fake", "size_bytes": 5, "class_006": "x/y"}


def test_damaged_document_becomes_one_row_with_pages_and_minutes():
    chunks = [
        chunk("https://a/dmg.pdf", DAMAGED, title="नक्सा", index=0),
        chunk("https://a/dmg.pdf", DAMAGED, title="नक्सा", index=1),
        chunk("https://a/ok.pdf", CLEAN, title="नेपाल", chash="h2"),
    ]
    decisions = select(chunks, verdicts={}, personal_verdicts={}, superseded_verdicts={})
    rows = triage.build_rows(decisions, {}, facts)
    assert [r["source_url"] for r in rows] == ["https://a/dmg.pdf"]  # the clean one is no candidate
    row = rows[0]
    assert (row["chunks_total"], row["chunks_dropped"], row["pages"]) == (2, 2, 10)
    assert row["reasons"] == "damage" and row["verdict"] == "none"
    assert row["damage_share"] == 1.0
    assert row["est_ocr_min"] == 0.6  # 10 pages * 3.3 s = 33 s


def test_reviewed_verdict_is_reported_and_reconciles():
    url = "https://a/dmg.pdf"
    verdicts = {url: DamageVerdict(url, "reocr", "2026-10-21", "real service content")}
    chunks = [chunk(url, DAMAGED), chunk("https://a/other.pdf", DAMAGED, title="नक्सा", chash="h3")]
    decisions = select(chunks, verdicts=verdicts, personal_verdicts={}, superseded_verdicts={})
    rows = triage.build_rows(decisions, verdicts, facts)
    assert {r["source_url"]: r["verdict"] for r in rows} == {url: "reocr", "https://a/other.pdf": "none"}
    lines = triage.reconcile(decisions, rows, verdicts)
    text = "\n".join(lines)
    assert "2 documents, 2 chunks dropped" in text
    assert "reocr=1" in text and "none=1" in text
    assert "documents in both lists: 0" in text and text.rstrip().endswith("OK")


def test_verdict_for_a_document_that_is_not_a_candidate_is_flagged():
    verdicts = {"https://gone/x.pdf": DamageVerdict("https://gone/x.pdf", "drop", "d", "r")}
    decisions = select([chunk("https://a/ok.pdf", CLEAN)], verdicts={}, personal_verdicts={},
                       superseded_verdicts={})
    lines = triage.reconcile(decisions, [], verdicts)
    assert "NOT among the candidates: 1" in "\n".join(lines)


def test_menu_labels_skip_the_search_and_real_titles_search():
    assert triage.is_menu_label("") and triage.is_menu_label(None)
    assert triage.is_menu_label("डाउनलोड") and triage.is_menu_label("3") and triage.is_menu_label("१२")
    assert not triage.is_menu_label("राहदानी कार्यविधि")

    rows = [{"title": "3", "coverage": ""}, {"title": "राहदानी", "coverage": ""}]
    hit = SimpleNamespace(source_url="https://a/p/%E0%A4%95.pdf", title="कार्यविधि", score=0.5)
    triage.add_coverage(rows, lambda title: [hit] * 5)
    assert rows[0]["coverage"].startswith("SKIPPED")
    assert rows[1]["coverage"].count(" || ") == 2  # k=3 hits at most


def test_search_failure_records_only_the_exception_type():
    def boom(_title):
        raise RuntimeError("postgresql://user:secret@host/db")

    rows = [{"title": "राहदानी", "coverage": ""}]
    triage.add_coverage(rows, boom)
    assert rows[0]["coverage"] == "SEARCH_ERROR: RuntimeError"


def test_bucket_and_preview():
    assert triage.bucket("नागरिक बडापत्र", "https://a/x.pdf", None) == "keep"
    assert triage.bucket("समाचार", "https://a/x.pdf", None) == "skip"
    assert triage.bucket("misc", "https://a/x.pdf", None) == "unclassified"
    assert triage.bucket("misc", "https://a/x.pdf", "fees") == "keep"
    assert triage.preview("a  b\n\nc" + "x" * 400) .startswith("a b c")
    assert len(triage.preview("x" * 400)) == 300
