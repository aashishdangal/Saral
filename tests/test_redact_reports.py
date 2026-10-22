"""Tests for scripts/redact_reports.py (step 017f). No Postgres: chunks are injected."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from scripts import redact_reports as rr

ROSTER = "https://example.test/roster.pdf"
PLAIN = "https://example.test/guide.pdf"
THREE_PASSPORTS = "A PA1234567 B PA2345678 C PA3456789"

CHUNKS = [
    (ROSTER, THREE_PASSPORTS),
    (ROSTER, "names only, same document, no number"),
    (PLAIN, "one stray PA1234567 in prose and PA7654321 twice"),  # only 2 tokens
    (PLAIN, "how to apply"),
]


def _hit(url: str, excerpt: str) -> dict:
    return {"rank": 1, "source_url": url, "chunk_index": 3, "office_name": "O",
            "title": "T", "is_ocr": True, "excerpt": excerpt, "score": 0.5}


def _report() -> dict:
    return {
        "provenance": {"date": "2026-10-20", "k": 5},
        "unjudged": [{"question_id": "q1", "source_url": ROSTER, "chunk_index": 1,
                      "found_in": ["vector"], "excerpt": "names only"}],
        "questions": [{"id": "q1", "overlap": 2,
                       "vector": [_hit(ROSTER, "names only"), _hit(PLAIN, "how to apply")],
                       "fused": [_hit(PLAIN, "fee info")]}],
    }


def test_roster_detection_needs_three_tokens_and_returns_whole_documents():
    assert rr.find_roster_urls(CHUNKS) == {ROSTER}


def test_json_redacts_only_roster_urls_and_nothing_else():
    original = _report()
    data = copy.deepcopy(original)
    n = rr.redact_json_data(data, {ROSTER})
    assert n == 2  # the question hit and the unjudged entry
    hit = data["questions"][0]["vector"][0]
    assert hit["excerpt"] == rr.MARKER
    # Every other field of the redacted hit is unchanged.
    assert {k: v for k, v in hit.items() if k != "excerpt"} == \
        {k: v for k, v in original["questions"][0]["vector"][0].items() if k != "excerpt"}
    # Non-roster excerpts and provenance are untouched.
    assert data["questions"][0]["vector"][1] == original["questions"][0]["vector"][1]
    assert data["questions"][0]["fused"] == original["questions"][0]["fused"]
    assert data["provenance"] == original["provenance"]


def test_json_text_keeps_nepali_unescaped_and_indent_two():
    data = _report()
    data["questions"][0]["fused"][0]["excerpt"] = "नेपाल"
    out, _ = rr.redact_json_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", {ROSTER})
    assert "नेपाल" in out
    assert out.startswith('{\n  "provenance"')


def test_markdown_replaces_excerpt_line_and_keeps_prefix():
    md = "\n".join([
        "1. [rrf 0.01; vector 1] Office | 4",
        f"   - {ROSTER} (chunk 2) | crawled 2026-10-16 | OCR (text may be unreliable)",
        "   - Some Name F PA1234567",
        "   - verdict:",
        "2. [rrf 0.01; vector 2] Office | 4",
        f"   - {PLAIN} (chunk 0) | crawled 2026-10-16",
        "   - how to apply",
        "   - verdict:",
        "",
    ])
    out, n = rr.redact_markdown_text(md, {ROSTER})
    lines = out.split("\n")
    assert n == 1
    assert lines[2] == "   - " + rr.MARKER
    assert lines[3] == "   - verdict:"  # position and following lines preserved
    assert lines[6] == "   - how to apply"  # non-roster excerpt left alone
    assert out.endswith("\n") and len(lines) == len(md.split("\n"))


def test_dry_run_writes_nothing_and_default_writes(tmp_path: Path, capsys):
    path = tmp_path / "r.json"
    text = json.dumps(_report(), ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")

    def source():
        return CHUNKS

    rr.main([str(path), "--dry-run"], chunk_source=source)
    assert path.read_text(encoding="utf-8") == text
    assert "would redact 2" in capsys.readouterr().out

    rr.main([str(path)], chunk_source=source)
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["questions"][0]["vector"][0]["excerpt"] == rr.MARKER
    assert not rr.PASSPORT_RE.search(path.read_text(encoding="utf-8"))
