"""Offline tests for processing/ocr.py and ocr_run.py (step 009).

Every fixture is a literal string or a PDF generated in tmp_path: no data/ and no government
files, and the suite does not need the Tesseract binary. Tesseract's output is imitated with
literal TSV text. The ONE exception is the last test, which runs the real binary on a small
generated image and is skipped when Tesseract or the Nepali language data is unavailable.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw, ImageFont

from processing import ocr, ocr_run
from processing.extract_run import ExtractionError
from processing.ocr import (
    LOW_CONFIDENCE_BELOW,
    OcrError,
    build_record,
    failed_page_record,
    normalise_text,
    ocr_dpi,
    ocr_pdf,
    page_record,
    parse_tsv,
    record_is_current,
    render_page,
    strip_zero_width,
    tessdata_dir,
)

# --------------------------------------------------------------------------- fixtures -----------

HEADER = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)


def row(level, block, par, line, word, conf, text) -> str:
    """One TSV row in Tesseract's layout (positions are irrelevant to us)."""
    return f"{level}\t1\t{block}\t{par}\t{line}\t{word}\t0\t0\t10\t10\t{conf}\t{text}"


def tsv_of(*rows: str, newline: str = "\r\r\n") -> str:
    """Windows Tesseract really writes `\\r\\r\\n`; that is the default so the parser is tested on it."""
    return newline.join([HEADER, *rows]) + newline


# Two lines in one paragraph, then a second paragraph. Box rows (levels 1-4) carry conf -1 and no text.
BOXES = [row(1, 0, 0, 0, 0, -1, ""), row(4, 1, 1, 1, 0, -1, "")]
TSV = tsv_of(
    *BOXES,
    row(5, 1, 1, 1, 1, 96.0, "नेपाल"),
    row(5, 1, 1, 1, 2, 90.0, "सरकार"),
    row(5, 1, 1, 2, 1, 40.0, "नागरिक"),
    row(5, 1, 2, 1, 1, 60.0, "बडापत्र"),
)


def fake_pages(count: int = 2) -> list[dict]:
    return [page_record(n, TSV) for n in range(1, count + 1)]


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch):
    # The config helpers call load_dotenv(); a developer's real .env must not change test results.
    monkeypatch.setattr(ocr, "load_dotenv", lambda *a, **k: False)


# --------------------------------------------------------------------------- normalisation ------


def test_crlf_and_lone_cr_become_newlines_and_lines_are_stripped():
    assert normalise_text("एक  \r\nदुई\rतीन \n") == "एक\nदुई\nतीन"


def test_zero_width_joiners_are_removed():
    assert strip_zero_width("अतिरिक्ताङ्\u200c") == "अतिरिक्ताङ्"
    assert strip_zero_width("क्\u200dष") == "क्ष"
    assert normalise_text("अतिरिक्ताङ्\u200c") == "अतिरिक्ताङ्"


# Built with chr() so the invisible and combining characters are visible in this file.
ZWNJ, ZWJ, NUKTA, COMBINING_ACUTE = chr(0x200C), chr(0x200D), chr(0x93C), chr(0x301)
NA, NNNA = chr(0x928), chr(0x929)  # NA + NUKTA is the decomposed form of NNNA


def test_text_is_nfc_normalised():
    assert normalise_text("e" + COMBINING_ACUTE) == chr(0xE9)
    assert normalise_text(NA + NUKTA) == NNNA  # the nukta composes under NFC
    assert unicodedata.is_normalized("NFC", normalise_text(NA + NUKTA))


def test_joiners_are_stripped_before_nfc_so_a_pair_they_separated_composes():
    # If NFC ran first it would see ZWJ between the base and the nukta and compose nothing.
    assert normalise_text(NA + ZWJ + NUKTA) == NNNA


def test_clean_text_is_unchanged_and_normalise_is_idempotent():
    text = "राहदानी बनाउन\n\nनेपाल सरकार"
    assert normalise_text(text) == text
    assert normalise_text(normalise_text("a\r\nb\u200c")) == normalise_text("a\r\nb\u200c")


# --------------------------------------------------------------------------- TSV parsing --------


def test_parse_tsv_keeps_only_level_5_words_with_a_real_confidence():
    words = parse_tsv(TSV)
    assert [w["text"] for w in words] == ["नेपाल", "सरकार", "नागरिक", "बडापत्र"]
    assert [w["conf"] for w in words] == [96.0, 90.0, 40.0, 60.0]


def test_minus_one_confidences_and_empty_text_are_not_words():
    tsv = tsv_of(
        *BOXES,
        row(5, 1, 1, 1, 1, -1, "ghost"),  # no confidence: not counted, text not trusted
        row(5, 1, 1, 1, 2, 80, ""),  # no text
        row(5, 1, 1, 1, 3, 80, "\u200c"),  # only a zero-width joiner: empty after cleanup
        row(5, 1, 1, 1, 4, 80, "real"),
    )
    assert [w["text"] for w in parse_tsv(tsv)] == ["real"]


def test_parse_tsv_handles_plain_newlines_and_keeps_quote_characters():
    tsv = tsv_of(row(5, 1, 1, 1, 1, 91, '"quoted"'), newline="\n")
    assert [w["text"] for w in parse_tsv(tsv)] == ['"quoted"']


def test_a_truncated_row_raises_instead_of_shortening_the_page():
    with pytest.raises(OcrError, match="malformed TSV row"):
        parse_tsv(tsv_of("5\t1\t1\t1\t1\t1\t0\t0"))


@pytest.mark.parametrize("output", ["", "\r\r\n", "not tsv at all", "5\t1\t1"])
def test_output_without_a_tsv_header_is_an_error_not_an_empty_page(output):
    # Empty stdout must not read as "a page with no words" (it would erase the text layer).
    with pytest.raises(OcrError):
        parse_tsv(output)


def test_a_header_only_page_is_a_legitimate_empty_page():
    assert parse_tsv(tsv_of()) == []


def test_a_non_numeric_confidence_raises():
    with pytest.raises(OcrError, match="confidence"):
        parse_tsv(tsv_of(row(5, 1, 1, 1, 1, "high", "word")))


# --------------------------------------------------------------------------- page records -------


def test_page_text_uses_spaces_newlines_and_blank_lines_by_structure():
    # words 1+2 share a line, word 3 is the next line, word 4 starts a new paragraph.
    assert page_record(1, TSV)["text"] == "नेपाल सरकार\nनागरिक\n\nबडापत्र"


def test_page_confidence_is_the_mean_over_words_and_60_is_not_low():
    record = page_record(7, TSV)
    assert record["page"] == 7
    assert record["word_count"] == 4
    assert record["mean_confidence"] == 71.5  # (96 + 90 + 40 + 60) / 4
    # Only the 40 is below 60; a word at exactly 60 is not low.
    assert record["low_confidence_words"] == 1
    assert record["low_confidence_share"] == 0.25
    assert LOW_CONFIDENCE_BELOW == 60


def test_page_records_are_flagged_as_ocr_text():
    assert page_record(1, TSV)["text_source"] == "ocr"
    assert failed_page_record(1, RuntimeError("x"))["text_source"] == "ocr"


def test_a_page_with_no_words_has_no_confidence_rather_than_zero():
    record = page_record(1, tsv_of(*BOXES))
    assert (record["text"], record["char_count"], record["word_count"]) == ("", 0, 0)
    assert record["mean_confidence"] is None
    assert record["low_confidence_share"] is None
    assert record["status"] == "ok"


def test_failed_page_record_has_empty_text_and_the_reason():
    record = failed_page_record(3, OcrError("tesseract exited with 1: boom"))
    assert record["status"] == "failed"
    assert record["text"] == "" and record["char_count"] == 0
    assert "OcrError" in record["error"] and "boom" in record["error"]
    assert record["mean_confidence"] is None


# --------------------------------------------------------------------------- document record -----


def make_record(pages, **overrides) -> dict:
    args = {
        "body_sha256": "a" * 64,
        "url": "https://example.test/x.pdf",
        "title_hint": "नागरिक बडापत्र",
        "kind": "pdf",
        "reasons": ["unicode_damage_partial"],
        "pages": pages,
        "engine": "tesseract v0.test",
        "dpi": 300,
    }
    return build_record(**{**args, **overrides})


def test_the_record_says_unmissably_that_it_is_ocr_and_has_no_tables():
    record = make_record(fake_pages())
    assert record["text_source"] == "ocr"
    assert record["supersedes_text_layer"] is True
    assert record["tables_recovered"] is False
    assert record["tables_recovered_reason"] == "ocr_flattens_tables"
    assert record["ocr"] == {
        "engine": "tesseract v0.test",
        "languages": "nep+eng",
        "dpi": 300,
        "page_segmentation_mode": 3,
        "low_confidence_below": 60,
    }
    assert (record["body_sha256"], record["kind"]) == ("a" * 64, "pdf")
    assert record["routed_because"] == ["unicode_damage_partial"]


def test_record_aggregates_are_weighted_by_words():
    big = page_record(1, tsv_of(*[row(5, 1, 1, 1, i, 100, "w") for i in range(1, 4)]))
    small = page_record(2, tsv_of(row(5, 1, 1, 1, 1, 40, "w")))
    record = make_record([big, small])
    assert record["word_count"] == 4
    assert record["mean_confidence"] == 85.0  # (3*100 + 40) / 4, not (100 + 40) / 2
    assert record["low_confidence_share"] == 0.25
    assert record["char_count"] == big["char_count"] + small["char_count"]
    assert record["complete"] is True and record["failed_pages"] == []


def test_a_failed_page_makes_the_record_incomplete_but_is_kept():
    pages = [page_record(1, TSV), failed_page_record(2, RuntimeError("boom")), page_record(3, TSV)]
    record = make_record(pages)
    assert record["complete"] is False
    assert record["failed_pages"] == [2]
    assert record["page_count"] == 3
    assert record["word_count"] == 8  # the failed page contributes nothing, and nothing invented


def test_a_document_with_no_words_has_no_confidence():
    record = make_record([page_record(1, tsv_of(*BOXES))])
    assert record["mean_confidence"] is None and record["low_confidence_share"] is None


def test_pages_that_ocr_to_no_words_are_flagged_but_not_failed():
    pages = [page_record(1, TSV), page_record(2, tsv_of(*BOXES)), page_record(3, TSV)]
    record = make_record(pages)
    assert record["empty_pages"] == [2]
    assert record["complete"] is True  # a blank page is legitimate; a human decides
    assert make_record(fake_pages())["empty_pages"] == []


def test_a_record_with_no_pages_is_never_complete():
    assert make_record([])["complete"] is False


# --------------------------------------------------------------------------- resume test --------


def current(record, **overrides) -> bool:
    args = {"body_sha256": "a" * 64, "page_count": 2, "engine": "tesseract v0.test", "dpi": 300}
    return record_is_current(record, **{**args, **overrides})


def test_a_complete_record_with_the_same_settings_is_current():
    assert current(make_record(fake_pages(2))) is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"engine": "tesseract v9"},
        {"dpi": 200},
        {"page_count": 3},
        {"body_sha256": "b" * 64},
    ],
)
def test_a_record_made_with_other_settings_is_not_current(overrides):
    assert current(make_record(fake_pages(2)), **overrides) is False


def test_an_incomplete_or_foreign_record_is_not_current():
    incomplete = make_record([page_record(1, TSV), failed_page_record(2, RuntimeError("x"))])
    assert current(incomplete) is False
    assert current(None) is False
    assert current({"body_sha256": "a" * 64}) is False
    assert current({**make_record(fake_pages(2)), "record_version": 0}) is False


# --------------------------------------------------------------------------- configuration -------


def test_tessdata_defaults_to_models_tessdata_in_the_repo_and_can_be_overridden(
    monkeypatch, tmp_path
):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    default = tessdata_dir()
    assert default.parts[-2:] == ("models", "tessdata")
    assert default.is_absolute()
    monkeypatch.setenv("TESSDATA_PREFIX", "")  # .env.example ships it empty
    assert tessdata_dir() == default
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    assert tessdata_dir() == tmp_path


def test_a_relative_tessdata_prefix_is_resolved_against_the_repo_root(monkeypatch):
    monkeypatch.setenv("TESSDATA_PREFIX", "models/other")
    assert tessdata_dir().is_absolute()
    assert tessdata_dir().parts[-2:] == ("models", "other")


def test_the_old_prefixed_names_are_not_read(monkeypatch, tmp_path):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    monkeypatch.delenv("OCR_DPI", raising=False)
    monkeypatch.setenv("SARAL_TESSDATA_DIR", str(tmp_path))
    monkeypatch.setenv("SARAL_OCR_DPI", "200")
    assert tessdata_dir() != tmp_path
    assert ocr_dpi() == 300


def test_config_helpers_load_dotenv_so_a_value_in_dot_env_works(monkeypatch):
    calls = []
    monkeypatch.setattr(ocr, "load_dotenv", lambda *a, **k: calls.append(1))
    tessdata_dir()
    ocr_dpi()
    assert len(calls) == 2


def test_dpi_defaults_to_300_and_is_validated(monkeypatch):
    monkeypatch.delenv("OCR_DPI", raising=False)
    assert ocr_dpi() == 300
    monkeypatch.setenv("OCR_DPI", "")  # .env.example ships it empty
    assert ocr_dpi() == 300
    monkeypatch.setenv("OCR_DPI", "200")
    assert ocr_dpi() == 200
    for bad in ("abc", "10", "5000"):
        monkeypatch.setenv("OCR_DPI", bad)
        with pytest.raises(OcrError, match="OCR_DPI"):
            ocr_dpi()


# --------------------------------------------------------------------------- the Tesseract call -


def test_run_tesseract_builds_the_command_and_sets_the_prefix_on_the_child_only(
    monkeypatch, tmp_path
):
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(command=command, **kwargs)
        return SimpleNamespace(returncode=0, stdout=TSV.encode("utf-8"), stderr=b"")

    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    monkeypatch.setattr(ocr.subprocess, "run", fake_run)

    assert ocr.run_tesseract(b"PNGBYTES", 300) == TSV

    assert seen["command"] == [
        "tesseract", "stdin", "stdout",
        "-l", "nep+eng",
        "--psm", "3",
        "--dpi", "300",
        "-c", "tessedit_create_tsv=1",
    ]  # fmt: skip
    assert seen["input"] == b"PNGBYTES"
    assert seen["check"] is False and seen["timeout"] == ocr.PAGE_TIMEOUT_SECONDS
    # The child gets the resolved folder...
    assert seen["env"]["TESSDATA_PREFIX"] == str(tessdata_dir())
    # ...and our own process environment was not modified to do it.
    assert "TESSDATA_PREFIX" not in os.environ


def test_a_nonzero_exit_or_a_missing_binary_is_an_ocr_error(monkeypatch):
    bad = SimpleNamespace(returncode=1, stdout=b"", stderr=b"Failed loading language 'nep'")
    monkeypatch.setattr(ocr.subprocess, "run", lambda *a, **k: bad)
    with pytest.raises(OcrError, match="Failed loading language"):
        ocr.run_tesseract(b"x", 300)

    def not_installed(*a, **k):
        raise FileNotFoundError("tesseract")

    monkeypatch.setattr(ocr.subprocess, "run", not_installed)
    with pytest.raises(OcrError, match="could not run tesseract"):
        ocr.run_tesseract(b"x", 300)


# --------------------------------------------------------------------------- PDF rendering -------


def blank_pdf(path: Path, pages: int) -> Path:
    """A generated PDF of blank 200x100 pt pages; pdfium needs no Tesseract."""
    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(200, 100)
    pdf.save(str(path))
    pdf.close()
    return path


def test_render_page_returns_a_png_at_the_requested_dpi(tmp_path):
    path = blank_pdf(tmp_path / "blank.pdf", 1)
    pdf = pdfium.PdfDocument(str(path))
    try:
        png = render_page(pdf, 0, 144)
    finally:
        pdf.close()
    image = Image.open(io.BytesIO(png))
    assert image.format == "PNG"
    assert image.size == (400, 200)  # 200 x 100 pt at 144 DPI (= 2 px per point)


def test_a_page_that_fails_is_recorded_and_the_other_pages_are_kept(tmp_path, monkeypatch):
    calls = []

    def flaky(png: bytes, dpi: int) -> str:
        calls.append(dpi)
        if len(calls) == 2:
            raise OcrError("tesseract exited with 1: boom")
        return TSV

    monkeypatch.setattr(ocr, "run_tesseract", flaky)
    seen = []
    pages = ocr_pdf(blank_pdf(tmp_path / "three.pdf", 3), 72, on_page=seen.append)
    assert [p["status"] for p in pages] == ["ok", "failed", "ok"]
    assert [p["page"] for p in pages] == [1, 2, 3]
    assert "boom" in pages[1]["error"] and pages[1]["text"] == ""
    assert pages[0]["text"] == pages[2]["text"] != ""
    assert calls == [72, 72, 72]  # the DPI reaches Tesseract unchanged
    assert seen == pages  # progress callback saw every page, failed or not


def test_a_page_whose_output_is_malformed_is_a_failure_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "run_tesseract", lambda png, dpi: "5\t1\t1")
    pages = ocr_pdf(blank_pdf(tmp_path / "one.pdf", 1), 72)
    assert pages[0]["status"] == "failed" and "malformed" in pages[0]["error"]


def test_a_pdf_with_no_pages_is_an_error_not_an_empty_complete_document(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "run_tesseract", lambda png, dpi: TSV)
    # pdfium itself refuses to open a 0-page file (PdfiumError); our own no-pages check is the
    # backstop should a pdfium version ever open one. Either way it must not return [].
    with pytest.raises((OcrError, pdfium.PdfiumError)):
        ocr_pdf(blank_pdf(tmp_path / "zero.pdf", 0), 72)


def test_empty_tesseract_output_makes_the_page_a_failure_not_a_blank_ok_page(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "run_tesseract", lambda png, dpi: "")
    pages = ocr_pdf(blank_pdf(tmp_path / "one.pdf", 1), 72)
    assert pages[0]["status"] == "failed" and "TSV header" in pages[0]["error"]


# --------------------------------------------------------------------------- the CLI run ---------

SHA_A, SHA_B, SHA_USABLE = "a" * 64, "b" * 64, "c" * 64
DOMAIN, RUN = "example.test", "2026-01-01T000000Z"


class Workspace:
    """A tiny raw run + processed tree under tmp_path, shaped like 007b's and 008c's output."""

    def __init__(self, tmp_path: Path, monkeypatch):
        self.run_dir = tmp_path / "raw" / DOMAIN / RUN
        self.out_root = tmp_path / "processed"
        self.out_dir = self.out_root / DOMAIN / RUN
        self.run_dir.mkdir(parents=True)
        (self.out_dir / "text").mkdir(parents=True)
        (self.out_dir / "quality").mkdir()
        self.calls: list[str] = []
        self.fail_page_for: set[str] = set()
        self.empty_page_for: set[str] = set()
        self.engine = "tesseract v0.test"
        monkeypatch.setattr(ocr_run, "check_toolchain", lambda: self.engine)
        monkeypatch.setattr(ocr_run, "ocr_dpi", lambda: 300)
        monkeypatch.setattr(ocr_run, "ocr_pdf", self.fake_ocr_pdf)

    def fake_ocr_pdf(self, path: Path, dpi: int) -> list[dict]:
        sha = path.stem
        self.calls.append(sha)
        pages = [page_record(1, TSV), page_record(2, TSV)]
        if sha in self.fail_page_for:
            pages[1] = failed_page_record(2, OcrError("boom"))
        if sha in self.empty_page_for:
            pages[1] = page_record(2, tsv_of(*BOXES))  # OCR'd fine, found no words
        return pages

    def add_document(self, sha: str, route: str, title: str = "नागरिक बडापत्र") -> None:
        (self.run_dir / f"{sha}.pdf").write_bytes(b"%PDF-fake")  # never opened: ocr_pdf is faked
        source = {"kind": "pdf", "stored_file": f"{sha}.pdf", "page_count": 2}
        (self.out_dir / "text" / f"{sha}.json").write_text(json.dumps(source), encoding="utf-8")
        routes_path = self.out_dir / "quality" / "routes.json"
        routes = json.loads(routes_path.read_text(encoding="utf-8")) if routes_path.exists() else {}
        routes[sha] = {
            "url": f"https://example.test/{sha[:4]}.pdf",
            "title_hint": title,
            "route": route,
            "reasons": ["unicode_damage_partial"],
        }
        routes_path.write_text(json.dumps(routes, ensure_ascii=False), encoding="utf-8")

    def run(self, **kwargs) -> list[dict]:
        return ocr_run.run(
            self.run_dir,
            out_root=self.out_root,
            raw_root_dir=self.run_dir.parent.parent,
            **kwargs,
        )

    def read(self, name: str) -> str:
        return (self.out_dir / "ocr" / name).read_text(encoding="utf-8")


@pytest.fixture
def ws(tmp_path, monkeypatch) -> Workspace:
    workspace = Workspace(tmp_path, monkeypatch)
    workspace.add_document(SHA_A, "ocr")
    workspace.add_document(SHA_B, "ocr", title="राहदानी ऐन")
    workspace.add_document(SHA_USABLE, "usable")
    return workspace


def test_only_documents_routed_ocr_are_processed_and_a_record_plus_index_is_written(ws):
    records = ws.run()
    assert ws.calls == [SHA_A, SHA_B]  # the `usable` document is never touched
    assert [r["body_sha256"] for r in records] == [SHA_A, SHA_B]
    saved = json.loads(ws.read(f"{SHA_A}.json"))
    assert saved["text_source"] == "ocr" and saved["tables_recovered"] is False
    assert saved["title_hint"] == "नागरिक बडापत्र"  # Nepali survives the UTF-8 round trip
    assert not (ws.out_dir / "ocr" / f"{SHA_USABLE}.json").exists()
    index = [json.loads(line) for line in ws.read("index.jsonl").splitlines()]
    assert [e["body_sha256"] for e in index] == [SHA_A, SHA_B]
    assert all("pages" not in e and e["text_source"] == "ocr" for e in index)


def test_a_second_run_skips_finished_documents_and_force_redoes_them(ws):
    ws.run()
    ws.calls.clear()
    ws.run()
    assert ws.calls == []  # nothing OCR'd again
    ws.run(force=True)
    assert ws.calls == [SHA_A, SHA_B]


def test_output_is_byte_identical_across_runs_and_forced_reruns(ws):
    ws.run()
    first = {name: ws.read(name) for name in (f"{SHA_A}.json", f"{SHA_B}.json", "index.jsonl")}
    ws.run()
    ws.run(force=True)
    assert {name: ws.read(name) for name in first} == first
    assert "\r" not in "".join(first.values())


def test_changed_engine_or_dpi_invalidates_finished_work(ws, monkeypatch):
    ws.run()
    ws.calls.clear()
    ws.engine = (
        "tesseract v9.9"  # an upgraded engine: the old text no longer matches its provenance
    )
    ws.run()
    assert ws.calls == [SHA_A, SHA_B]
    ws.calls.clear()
    monkeypatch.setattr(ocr_run, "ocr_dpi", lambda: 200)
    ws.run()
    assert ws.calls == [SHA_A, SHA_B]


def test_a_failed_page_is_recorded_the_run_continues_and_the_document_is_retried(ws):
    ws.fail_page_for = {SHA_A}
    records = ws.run()
    assert ws.calls == [SHA_A, SHA_B]  # B was still OCR'd after A had a failed page
    assert [r["complete"] for r in records] == [False, True]
    saved = json.loads(ws.read(f"{SHA_A}.json"))
    assert saved["failed_pages"] == [2] and saved["pages"][0]["status"] == "ok"
    ws.calls.clear()
    ws.fail_page_for = set()
    records = ws.run()
    assert ws.calls == [SHA_A]  # only the incomplete document is redone
    assert all(r["complete"] for r in records)


def test_a_crash_midway_keeps_the_documents_already_finished(ws, monkeypatch):
    def boom(path, dpi):
        if path.stem == SHA_B:
            raise RuntimeError("disk on fire")
        return ws.fake_ocr_pdf(path, dpi)

    monkeypatch.setattr(ocr_run, "ocr_pdf", boom)
    with pytest.raises(ExtractionError, match="disk on fire"):
        ws.run()
    assert json.loads(ws.read(f"{SHA_A}.json"))["complete"] is True  # A survived B's crash
    assert not (ws.out_dir / "ocr" / f"{SHA_B}.json").exists()


def test_a_record_no_longer_routed_to_ocr_is_deleted(ws):
    ws.run()
    routes_path = ws.out_dir / "quality" / "routes.json"
    routes = json.loads(routes_path.read_text(encoding="utf-8"))
    routes[SHA_B]["route"] = "usable"
    routes_path.write_text(json.dumps(routes), encoding="utf-8")
    ws.run()
    assert not (ws.out_dir / "ocr" / f"{SHA_B}.json").exists()
    assert (ws.out_dir / "ocr" / f"{SHA_A}.json").exists()


def test_deleted_stale_records_are_named_in_the_output(ws, capsys):
    ws.run()
    routes_path = ws.out_dir / "quality" / "routes.json"
    routes = json.loads(routes_path.read_text(encoding="utf-8"))
    routes[SHA_B]["route"] = "usable"
    routes_path.write_text(json.dumps(routes), encoding="utf-8")
    capsys.readouterr()
    ws.run()
    out = capsys.readouterr().out
    assert f"deleting stale OCR record {SHA_B}" in out and "राहदानी ऐन" in out


@pytest.mark.parametrize("damaged", ["{}", ""])
def test_an_empty_or_truncated_routes_file_does_not_delete_finished_work(ws, damaged):
    ws.run()
    (ws.out_dir / "quality" / "routes.json").write_text(damaged, encoding="utf-8")
    with pytest.raises(ExtractionError):  # "" is unparsable JSON, "{}" parses to no documents
        ws.run()
    assert (ws.out_dir / "ocr" / f"{SHA_A}.json").exists()
    assert (ws.out_dir / "ocr" / f"{SHA_B}.json").exists()


def test_empty_routes_with_nothing_previously_done_is_just_an_empty_run(ws):
    (ws.out_dir / "quality" / "routes.json").write_text("{}", encoding="utf-8")
    assert ws.run() == []
    assert ws.read("index.jsonl") == ""


def test_a_skipped_record_gets_the_current_url_title_and_reasons(ws):
    ws.run()
    ws.calls.clear()
    routes_path = ws.out_dir / "quality" / "routes.json"
    routes = json.loads(routes_path.read_text(encoding="utf-8"))
    routes[SHA_A].update(url="https://example.test/moved.pdf", title_hint="नयाँ शीर्षक")
    routes[SHA_A]["reasons"] = ["junk_text_layer"]
    routes_path.write_text(json.dumps(routes, ensure_ascii=False), encoding="utf-8")
    before = json.loads(ws.read(f"{SHA_A}.json"))

    ws.run()

    assert ws.calls == []  # still not OCR'd again
    saved = json.loads(ws.read(f"{SHA_A}.json"))
    assert saved["url"] == "https://example.test/moved.pdf"
    assert saved["title_hint"] == "नयाँ शीर्षक"
    assert saved["routed_because"] == ["junk_text_layer"]
    assert saved["pages"] == before["pages"]  # the OCR text itself is never touched


def test_a_record_from_an_earlier_build_is_upgraded_without_re_ocr(ws):
    ws.run()
    ws.calls.clear()
    path = ws.out_dir / "ocr" / f"{SHA_A}.json"
    legacy = json.loads(path.read_text(encoding="utf-8"))
    del legacy["empty_pages"], legacy["tables_recovered_reason"]
    path.write_text(json.dumps(legacy, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ws.run()

    assert ws.calls == []
    upgraded = json.loads(path.read_text(encoding="utf-8"))
    assert upgraded["tables_recovered_reason"] == "ocr_flattens_tables"
    assert upgraded["empty_pages"] == []


def test_missing_routes_names_step_008c(ws):
    (ws.out_dir / "quality" / "routes.json").unlink()
    with pytest.raises(ExtractionError, match="008c"):
        ws.run()


def test_missing_007b_record_names_step_007b(ws):
    (ws.out_dir / "text" / f"{SHA_A}.json").unlink()
    with pytest.raises(ExtractionError, match="007b"):
        ws.run()


def test_missing_toolchain_fails_before_any_work(ws, monkeypatch):
    def missing():
        raise OcrError("tesseract is not usable")

    monkeypatch.setattr(ocr_run, "check_toolchain", missing)
    with pytest.raises(ExtractionError, match="tesseract is not usable"):
        ws.run()
    assert ws.calls == []


def test_refuses_to_write_inside_the_raw_run_directory(ws):
    with pytest.raises(ExtractionError, match="raw run directory"):
        # out_root = tmp/raw puts out_dir on the raw run itself.
        ocr_run.run(
            ws.run_dir,
            out_root=ws.run_dir.parent.parent,
            raw_root_dir=ws.run_dir.parent.parent,
        )


def test_report_states_the_caveats_and_lists_failures_and_empty_pages(ws, capsys):
    ws.fail_page_for = {SHA_A}
    ws.empty_page_for = {SHA_B}
    ws.run()
    out = capsys.readouterr().out
    assert "EMPTY pages" in out and "[2]" in out
    assert "ocr_flattens_tables" in out
    assert "TABLES ARE NOT RECOVERED" in out
    assert "best effort" in out and "REPLACES the damaged text layer" in out
    assert "FAILED page 2" in out and "INCOMPLETE" in out


# --------------------------------------------------------------------------- real Tesseract ------

# check_toolchain() needs BOTH languages, so the skip condition must too.
TESSERACT_READY = shutil.which("tesseract") is not None and all(
    (tessdata_dir() / f"{language}.traineddata").is_file() for language in ("nep", "eng")
)


@pytest.mark.skipif(
    not TESSERACT_READY, reason="needs the tesseract binary and nep + eng .traineddata"
)
def test_real_tesseract_reads_a_generated_image():
    image = Image.new("L", (900, 200), 255)
    ImageDraw.Draw(image).text(
        (20, 40), "Passport fee form", fill=0, font=ImageFont.load_default(size=64)
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", dpi=(300, 300))

    record = page_record(1, ocr.run_tesseract(buffer.getvalue(), 300))

    assert "Passport" in record["text"]
    assert record["mean_confidence"] > LOW_CONFIDENCE_BELOW
    assert "\r" not in record["text"]
    assert ocr.check_toolchain().lower().startswith("tesseract")


# ------------------------------------- a PDF only pdfium can open is OCR's job, not an error


def _record_zero_pages(ws, sha: str) -> None:
    """Rewrite 007b's sidecar to claim 0 pages, which is what pdfminer reports for a PDF whose
    page tree it cannot walk."""
    path = ws.out_dir / "text" / f"{sha}.json"
    source = json.loads(path.read_text(encoding="utf-8"))
    source["page_count"] = 0
    path.write_text(json.dumps(source), encoding="utf-8")


def test_a_document_007b_recorded_as_zero_pages_is_ocrd_on_the_rendered_count(ws):
    """donidcr.gov.np stopped on a 643 KB PDF with two real pages that pdfplumber reports as
    `len(pdf.pages) == 0`, while pypdfium2 renders both. 007b therefore wrote "0 pages, 0 chars"
    for a document that is not empty -- and routing sent it here for exactly that reason, 0
    extractable characters. Refusing it would mean the one reader that CAN read the file never
    runs.
    """
    _record_zero_pages(ws, SHA_A)
    records = ws.run()
    done = next(r for r in records if r["body_sha256"] == SHA_A)
    # The rendered count wins, and the pages are really there.
    assert done["page_count"] == 2
    assert len(json.loads(ws.read(f"{SHA_A}.json"))["pages"]) == 2


def test_the_zero_page_disagreement_is_printed_not_silent(ws, capsys):
    # Two readers disagreeing is worth saying out loud even when it is not fatal.
    _record_zero_pages(ws, SHA_A)
    ws.run()
    out = capsys.readouterr().out
    assert "007b recorded 0 pages" in out
    assert "2 rendered" in out


def test_a_nonzero_page_count_that_disagrees_still_stops_the_run(ws):
    """The guard keeps its job. A recorded 0 means "pdfminer could not read it", which the
    renderer disproves; a recorded 3 against 2 rendered means the two readers genuinely disagree
    about a file both could read, and that is an inconsistency worth stopping for.
    """
    path = ws.out_dir / "text" / f"{SHA_A}.json"
    source = json.loads(path.read_text(encoding="utf-8"))
    source["page_count"] = 3
    path.write_text(json.dumps(source), encoding="utf-8")
    with pytest.raises(ExtractionError, match="2 pages rendered, 007b recorded 3"):
        ws.run()


def test_a_document_neither_reader_can_open_still_fails(ws, monkeypatch):
    """"Neither reader found a page" is NOT the case this relaxation is for, and it stays fatal.

    The relaxation only trusts the renderer when the renderer actually produced pages. When it
    cannot open the file either, ocr_pdf raises (see
    test_a_pdf_with_no_pages_is_an_error_not_an_empty_complete_document) and that is reported
    against the document by name -- so a recorded 0 can never quietly become an empty OCR record
    claiming to supersede the text layer.
    """
    _record_zero_pages(ws, SHA_A)

    def cannot_open(path: Path, dpi: int):
        raise ocr.OcrError("no pages")

    monkeypatch.setattr(ocr_run, "ocr_pdf", cannot_open)
    with pytest.raises(ExtractionError, match="could not open"):
        ws.run()


# ------------------------------------------------------- one Tesseract, one core (OCR_THREADS)


def test_tesseract_is_handed_a_thread_cap_of_one_by_default(monkeypatch):
    """Tesseract is built with OpenMP and, unpinned, spreads ONE page over every core it sees.

    This pipeline gets its parallelism from running an instance per site, so an unpinned
    Tesseract turns N instances into N processes each claiming all 16 threads. Measured on a
    Ryzen 7 7700: four instances held the CPU at 87% and overheated it, while 16 threads made a
    single page 0.99x faster -- that is, not faster at all. So the cap is 1 and the parallelism
    is the instance count.
    """
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs.get("env") or {})
        return SimpleNamespace(returncode=0, stdout=TSV.encode("utf-8"), stderr=b"")

    monkeypatch.delenv("OCR_THREADS", raising=False)
    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    ocr.run_tesseract(b"png", 300)
    assert seen["OMP_THREAD_LIMIT"] == "1"
    # The resolved tessdata folder must still be handed over; this must not have displaced it.
    assert seen["TESSDATA_PREFIX"]


def test_ocr_threads_overrides_the_cap(monkeypatch):
    seen = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs.get("env") or {})
        return SimpleNamespace(returncode=0, stdout=TSV.encode("utf-8"), stderr=b"")

    monkeypatch.setenv("OCR_THREADS", "4")
    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    ocr.run_tesseract(b"png", 300)
    assert seen["OMP_THREAD_LIMIT"] == "4"


def test_an_empty_ocr_threads_means_the_default(monkeypatch):
    # Same convention as OCR_DPI and TESSDATA_PREFIX: empty in .env.example means "default".
    monkeypatch.setenv("OCR_THREADS", "   ")
    assert ocr.omp_thread_limit() == ocr.DEFAULT_OMP_THREAD_LIMIT


@pytest.mark.parametrize("bad", ["0", "-2"])
def test_a_thread_cap_below_one_is_refused(monkeypatch, bad):
    monkeypatch.setenv("OCR_THREADS", bad)
    with pytest.raises(ocr.OcrError, match="at least 1"):
        ocr.omp_thread_limit()


def test_a_non_numeric_thread_cap_names_the_value(monkeypatch):
    monkeypatch.setenv("OCR_THREADS", "many")
    with pytest.raises(ocr.OcrError, match="must be an integer.*many"):
        ocr.omp_thread_limit()
