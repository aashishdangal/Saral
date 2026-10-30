"""Offline tests for step 017d-1: the reviewed-verdict work list and the per-page readability gate.

No Tesseract, no data/: `ocr_pdf` is faked and every PDF is a stub that is never opened.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from processing import ocr_gate, ocr_run
from processing.extract_run import ExtractionError

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
DOMAIN, RUN = "example.test", "2026-01-01T000000Z"

CLEAN_NEPALI = (
    "नागरिकता प्रमाणपत्र पाउनका लागि आवेदन दिनुपर्छ\n"
    "आवश्यक कागजात र शुल्क सम्बन्धित कार्यालयमा बुझाउनुहोस्\n"
    "कार्यालय समय बिहान दश बजेदेखि साँझ पाँच बजेसम्म हुन्छ"
)
# Preeti typed text that was never converted: what a legacy-font text layer looks like.
RAW_PREETI = "\n".join(["g]kfn ;/sf/ cWofkg ljefu k|zf;g sfof{no ;]jf k|fKt"] * 8)
NUMBER_SOUP = "\n".join(["123 4567 890 12.5 3,400 77 8.9 1,000 2,500 45 6.7"] * 8)


def toml_entry(sha: str, url: str, verdict: str = "ocr", **overrides) -> str:
    fields = {
        "url": url,
        "content_hash": sha,
        "title": "t",
        "pages": 2,
        "rule": "damage",
        "verdict": verdict,
        "reason": "r",
    }
    fields.update(overrides)
    lines = ["[[document]]"] + [
        f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in fields.items() if v is not None
    ]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------- the gate -------


def test_a_clean_nepali_page_passes():
    result = ocr_gate.judge_page(CLEAN_NEPALI)
    assert result["gate"] == "pass" and result["reasons"] == []
    assert result["measures"]["letter_share"] > 0.8


def test_a_raw_preeti_page_fails_with_the_reason_and_the_measures():
    result = ocr_gate.judge_page(RAW_PREETI)
    assert result["gate"] == "fail"
    assert "raw_preeti_lines" in result["reasons"]
    assert result["measures"]["preeti_lines"] >= 5  # the measured values travel with the verdict


def test_a_number_soup_page_fails_on_letter_share():
    result = ocr_gate.judge_page(NUMBER_SOUP)
    assert result["gate"] == "fail" and result["reasons"] == ["low_letter_share"]
    assert result["measures"]["letter_share"] < ocr_gate.MIN_LETTER_SHARE


def test_wrong_unicode_damage_fails_the_page():
    # Every word opens on a combining mark: the 008b damage signature, 25 words > the page floor.
    damaged = " ".join(["ाकखग"] * 25)
    result = ocr_gate.judge_page(damaged)
    assert result["gate"] == "fail" and "wrong_unicode_damage" in result["reasons"]


def test_a_page_with_almost_no_text_is_empty_not_failed():
    assert ocr_gate.judge_page("")["gate"] == "empty"
    assert ocr_gate.judge_page("  - 3 \n")["gate"] == "empty"


def test_a_page_whose_ocr_failed_fails_with_that_reason():
    result = ocr_gate.judge_page("", status="failed")
    assert result["gate"] == "fail" and result["reasons"] == ["ocr_failed"]


def test_latin_letter_garbage_fails_on_tesseracts_low_confidence():
    # Garbage made of Latin LETTERS has a high letter share and is not Preeti-shaped, so the three
    # older measures pass it (asserted below, so the test fails if they ever start catching it
    # and this one stops proving the new measure). Real Tesseract is unsure of such text; the
    # confidence below is a plausible value for it, not a measured one.
    garbage = "\n".join(["FI We adel BT Weert AIST"] * 10)
    assert ocr_gate.judge_page(garbage)["gate"] == "pass"  # confidence unknown: not judged on it
    result = ocr_gate.judge_page(garbage, mean_confidence=45.0)
    assert result["gate"] == "fail" and result["reasons"] == ["low_confidence"]
    assert result["measures"]["mean_confidence"] == 45.0


def test_confidence_boundary_just_below_the_cut_fails_just_above_passes():
    below = ocr_gate.judge_page(CLEAN_NEPALI, mean_confidence=ocr_gate.MIN_MEAN_CONFIDENCE - 0.01)
    at_cut = ocr_gate.judge_page(CLEAN_NEPALI, mean_confidence=ocr_gate.MIN_MEAN_CONFIDENCE)
    assert below["reasons"] == ["low_confidence"] and at_cut["gate"] == "pass"


def test_letter_share_boundary_just_below_fails_just_above_passes():
    def page(letters: int, digits: int) -> str:
        return "a" * letters + "1" * digits  # 100 non-space chars, a single (unjudged) line

    below = page(49, 51)  # 0.49 < MIN_LETTER_SHARE
    above = page(51, 49)  # 0.51 >= MIN_LETTER_SHARE
    assert ocr_gate.letter_share(below) < ocr_gate.MIN_LETTER_SHARE <= ocr_gate.letter_share(above)
    assert ocr_gate.judge_page(below)["reasons"] == ["low_letter_share"]
    assert ocr_gate.judge_page(above)["gate"] == "pass"


def test_letter_share_counts_matras_as_letters_and_digits_as_not():
    assert ocr_gate.letter_share("नेपाल") == 1.0
    assert ocr_gate.letter_share("१२३") == 0.0  # Devanagari digits are not letters
    assert ocr_gate.letter_share("ab 12") == 0.5
    assert ocr_gate.letter_share("   ") is None


# ------------------------------------------------------------------- verdict file validation ----


def write_toml(tmp_path: Path, *entries: str) -> Path:
    path = tmp_path / "v.toml"
    path.write_text("\n".join(entries), encoding="utf-8")
    return path


def test_load_reviewed_returns_the_file_hash_and_all_entries(tmp_path):
    path = write_toml(tmp_path, toml_entry(SHA_A, "u1"), toml_entry(SHA_B, "u2", "skip"))
    file_sha, entries = ocr_run.load_reviewed(path)
    assert file_sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert [e["verdict"] for e in entries] == ["ocr", "skip"]


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ([toml_entry(SHA_A, "u", "maybe")], "unknown verdict"),
        ([toml_entry(SHA_A, "u", reason=None)], "missing keys"),
        ([toml_entry(SHA_A, "u", extra="x")], "unknown keys"),
        ([toml_entry(SHA_A, "u"), toml_entry(SHA_A, "u")], "duplicate"),
        ([toml_entry("xyz", "u")], "content_hash"),
        ([], "no \\[\\[document\\]\\]"),
    ],
)
def test_strict_validation_rejects_a_bad_verdict_file(tmp_path, entries, message):
    with pytest.raises(ExtractionError, match=message):
        ocr_run.load_reviewed(write_toml(tmp_path, *entries))


def test_a_broken_toml_is_an_error(tmp_path):
    path = tmp_path / "v.toml"
    path.write_text("[[document]\nbroken", encoding="utf-8")
    with pytest.raises(ExtractionError, match="cannot read"):
        ocr_run.load_reviewed(path)


# -------------------------------------------------------------------------- the run -------------


class Workspace:
    def __init__(self, tmp_path: Path, monkeypatch):
        self.run_dir = tmp_path / "raw" / DOMAIN / RUN
        self.raw = tmp_path / "raw"
        self.out_root = tmp_path / "processed"
        self.out_dir = self.out_root / DOMAIN / RUN
        (self.out_dir / "text").mkdir(parents=True)
        self.run_dir.mkdir(parents=True)
        self.tmp = tmp_path
        self.calls: list[str] = []
        self.entries: list[str] = []
        self.page_texts = [CLEAN_NEPALI, RAW_PREETI, ""]
        monkeypatch.setattr(ocr_run, "check_toolchain", lambda: "tesseract v0.test")
        monkeypatch.setattr(ocr_run, "ocr_dpi", lambda: 300)
        monkeypatch.setattr(ocr_run, "ocr_pdf", self.fake_ocr_pdf)

    def fake_ocr_pdf(self, path: Path, dpi: int) -> list[dict]:
        self.calls.append(path.stem)
        return [
            {
                "page": n, "status": "ok", "error": None, "text_source": "ocr", "text": text,
                "char_count": len(text), "word_count": len(text.split()),
                "mean_confidence": 90.0 if text else None,
                "low_confidence_share": 0.0 if text else None, "low_confidence_words": 0,
            }
            for n, text in enumerate(self.page_texts, 1)
        ]  # fmt: skip

    def add(self, sha: str, verdict: str = "ocr", *, with_pdf: bool = True) -> str:
        url = f"https://example.test/{sha[:4]}.pdf"
        if with_pdf:
            (self.run_dir / f"{sha}.pdf").write_bytes(b"%PDF-fake")
        source = {
            "url": url, "title_hint": "बडापत्र", "kind": "pdf",
            "stored_file": f"{sha}.pdf", "page_count": 3,
        }  # fmt: skip
        (self.out_dir / "text" / f"{sha}.json").write_text(json.dumps(source), encoding="utf-8")
        self.entries.append(toml_entry(sha, url, verdict, pages=3))
        return url

    def verdicts(self) -> Path:
        return write_toml(self.tmp, *self.entries)

    def run(self, **kwargs) -> list[dict]:
        return ocr_run.run_reviewed(
            self.verdicts(), out_root=self.out_root, raw_root_dir=self.raw, **kwargs
        )

    def record(self, sha: str) -> dict:
        return json.loads((self.out_dir / "ocr" / f"{sha}.json").read_text(encoding="utf-8"))


@pytest.fixture
def ws(tmp_path, monkeypatch) -> Workspace:
    workspace = Workspace(tmp_path, monkeypatch)
    workspace.add(SHA_A)
    workspace.add(SHA_B, "skip")
    return workspace


def test_only_approved_ocr_entries_are_processed(ws):
    records = ws.run()
    assert ws.calls == [SHA_A]  # SHA_B is verdict "skip": never touched, never even resolved
    assert [r["body_sha256"] for r in records] == [SHA_A]
    assert not (ws.out_dir / "ocr" / f"{SHA_B}.json").exists()


def test_the_record_is_ocr_flagged_carries_page_gates_and_the_verdict_file_hash(ws):
    ws.run()
    record = ws.record(SHA_A)
    assert record["text_source"] == "ocr" and record["tables_recovered"] is False
    assert [p["gate"]["gate"] for p in record["pages"]] == ["pass", "fail", "empty"]
    assert record["pages"][1]["gate"]["reasons"] == ["raw_preeti_lines"]  # nothing silently dropped
    assert record["pages"][1]["text"] == RAW_PREETI  # the failed page is kept, not deleted
    assert record["gate_summary"]["pass"] == 1 and record["gate_summary"]["failed_pages"] == [2]
    provenance = record["work_list"]
    assert provenance["source"] == "ocr_triage_reviewed.toml"
    assert provenance["sha256"] == hashlib.sha256(ws.verdicts().read_bytes()).hexdigest()
    assert provenance["content_hash"] == SHA_A


def test_the_run_creates_a_merged_index_and_keeps_existing_rows(ws):
    ocr_dir = ws.out_dir / "ocr"
    ocr_dir.mkdir()
    old_row = {"body_sha256": SHA_C, "text_source": "ocr"}
    (ocr_dir / "index.jsonl").write_text(json.dumps(old_row) + "\n", encoding="utf-8")
    ws.run()
    rows = [json.loads(x) for x in (ocr_dir / "index.jsonl").read_text("utf-8").splitlines()]
    assert [r["body_sha256"] for r in rows] == [SHA_A, SHA_C]
    assert "pages" not in rows[0] and rows[0]["gate_summary"]["fail"] == 1


def test_a_second_run_skips_finished_work_and_force_redoes_it(ws):
    ws.run()
    ws.calls.clear()
    before = (ws.out_dir / "ocr" / f"{SHA_A}.json").read_bytes()
    ws.run()
    assert ws.calls == []
    assert (ws.out_dir / "ocr" / f"{SHA_A}.json").read_bytes() == before  # no needless rewrite
    ws.run(force=True)
    assert ws.calls == [SHA_A]


def test_a_changed_verdict_file_restamps_provenance_without_re_ocr(ws):
    ws.run()
    ws.calls.clear()
    old_hash = ws.record(SHA_A)["work_list"]["sha256"]
    ws.add(SHA_C, "skip")  # any edit changes the file hash
    ws.run()
    assert ws.calls == []
    assert ws.record(SHA_A)["work_list"]["sha256"] != old_hash


def test_an_unresolvable_entry_fails_loudly_before_any_ocr(ws):
    ws.add("d" * 64, with_pdf=False)  # 007b record exists, raw PDF does not
    with pytest.raises(ExtractionError, match="raw file"):
        ws.run()
    assert ws.calls == []


def test_an_entry_with_no_007b_record_fails_loudly(ws):
    ws.entries.append(toml_entry("e" * 64, "https://example.test/none.pdf"))
    with pytest.raises(ExtractionError, match="matches 0"):
        ws.run()


def test_the_url_picks_the_right_record_when_the_same_hash_is_under_two_sites(ws):
    other = ws.out_root / "other.test" / RUN / "text"
    other.mkdir(parents=True)
    (other / f"{SHA_A}.json").write_text(
        json.dumps({"url": "https://other.test/x.pdf", "kind": "pdf"}), encoding="utf-8"
    )
    ws.run()  # resolves to example.test only
    assert ws.calls == [SHA_A]


def test_a_008c_mode_run_does_not_delete_reviewed_records(ws):
    ws.run()
    # Make the 008c-mode run find nothing routed ocr but a different document.
    (ws.out_dir / "quality").mkdir()
    ws.add(SHA_C, "skip")
    (ws.out_dir / "text" / f"{SHA_C}.json").write_text(
        json.dumps({"kind": "pdf", "stored_file": f"{SHA_C}.pdf", "page_count": 3}),
        encoding="utf-8",
    )
    (ws.run_dir / f"{SHA_C}.pdf").write_bytes(b"%PDF-fake")
    routes = {SHA_C: {"url": "u", "title_hint": "t", "route": "ocr", "reasons": ["x"]}}
    (ws.out_dir / "quality" / "routes.json").write_text(json.dumps(routes), encoding="utf-8")
    ocr_run.run(ws.run_dir, out_root=ws.out_root, raw_root_dir=ws.raw)
    assert (ws.out_dir / "ocr" / f"{SHA_A}.json").is_file()  # survived
    index = (ws.out_dir / "ocr" / "index.jsonl").read_text("utf-8")
    assert SHA_A in index and SHA_C in index


def _empty_routes(ws) -> None:
    (ws.out_dir / "quality").mkdir()
    (ws.out_dir / "quality" / "routes.json").write_text("{}", encoding="utf-8")


def test_008c_mode_with_only_reviewed_records_and_no_routes_is_not_an_error(ws):
    ws.run()
    _empty_routes(ws)
    ocr_run.run(ws.run_dir, out_root=ws.out_root, raw_root_dir=ws.raw)
    assert (ws.out_dir / "ocr" / f"{SHA_A}.json").is_file()  # kept, and no spurious guard error


def test_008c_mode_with_empty_routes_still_refuses_when_008c_records_exist(ws):
    ws.run()
    _empty_routes(ws)
    ocr_dir = ws.out_dir / "ocr"
    # A record that is NOT from reviewed mode, listed in the index like a real 008c-mode one.
    (ocr_dir / f"{SHA_C}.json").write_text(json.dumps({"body_sha256": SHA_C}), encoding="utf-8")
    with (ocr_dir / "index.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"body_sha256": SHA_C}) + "\n")
    with pytest.raises(ExtractionError, match="1 OCR records from 008c-mode"):
        ocr_run.run(ws.run_dir, out_root=ws.out_root, raw_root_dir=ws.raw)
    assert (ocr_dir / f"{SHA_C}.json").is_file() and (ocr_dir / f"{SHA_A}.json").is_file()


def test_the_real_verdict_file_is_valid_and_has_twenty_ocr_entries():
    _, entries = ocr_run.load_reviewed(ocr_run.REVIEWED_PATH)
    assert sum(1 for e in entries if e["verdict"] == "ocr") == 20
