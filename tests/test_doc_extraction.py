"""Offline tests for processing/extract_docs.py and extract_docs_run.py (step 007b).

No data/ and no government files: PDFs are built byte by byte below (a PDF is just numbered
objects plus a cross-reference table) and the .docx is built with python-docx.
"""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import docx
import pytest

from processing import extract_docs, extract_docs_run, extract_run
from processing.extract_docs import (
    extract_docx,
    extract_pdf,
    nfc,
    script_counts,
    suspect_encoding_reasons,
)
from tests.test_extraction import (
    DOMAIN,
    RUN,
    SETTINGS_TOML,
    build_run,
    synthetic_pages,
)

# ------------------------------------------------------------------ a tiny PDF writer ---------

TEXT_FONT = "/F1"  # Helvetica
SECOND_FONT = "/F2"  # Courier


# Two Devanagari letters reachable as the codes "A" and "B": by glyph NAME (the extractor can
# produce them, but the font still has no /ToUnicode map) ...
DEVANAGARI_DIFFERENCES = (
    "/Encoding << /Type /Encoding /Differences [65 /kadeva /khadeva] >> "
    # Without a descriptor pdfminer names the font "unknown" instead of its BaseFont.
    "/FontDescriptor << /Type /FontDescriptor /FontName /ABCDEE+Kalimati /Flags 4 "
    "/FontBBox [0 0 1000 1000] /ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 >>"
)
# ... and the same codes through an explicit /ToUnicode CMap (a font that DOES have a map).
TO_UNICODE_CMAP = (
    b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /T def "
    b"/CMapType 2 def 1 begincodespacerange <00> <FF> endcodespacerange "
    b"2 beginbfchar <41> <0915> <42> <0916> endbfchar endcmap end end"
)


def make_pdf(
    pages: list[str],
    font_base: str = "Helvetica",
    font_extra: str = "",
    to_unicode: bytes | None = None,
) -> bytes:
    """A minimal valid PDF. `pages` = one content stream (PDF drawing operators) per page.

    Object layout: 1 catalog, 2 page tree, 3 font F1, 4 font F2, (5 /ToUnicode), then per page a page object and
    a content stream. The xref table records each object's byte offset, so it is computed, not
    guessed.
    """
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # page tree, filled in below once the page object numbers are known
        b"",  # font F1, filled in below (it may point at the /ToUnicode object)
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    map_ref = ""
    if to_unicode is not None:
        objects.append(b"<< /Length %d >>\nstream\n" % len(to_unicode) + to_unicode + b"\nendstream")
        map_ref = f"/ToUnicode {len(objects)} 0 R"
    objects[2] = f"<< /Type /Font /Subtype /Type1 /BaseFont /{font_base} {font_extra} {map_ref} >>".encode()
    kids = []
    for stream in pages:
        page_no = len(objects) + 1
        kids.append(f"{page_no} 0 R")
        data = stream.encode("latin-1")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {page_no + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def text_at(x: int, y: int, text: str, font: str = TEXT_FONT) -> str:
    return f"BT {font} 12 Tf {x} {y} Td ({text}) Tj ET\n"


def grid(x: int, y: int, cols: int, rows: int, size: int = 80) -> str:
    """Ruled table lines: pdfplumber finds a table where lines form closed cells."""
    ops = []
    for i in range(rows + 1):
        ops.append(f"{x} {y + i * 30} m {x + cols * size} {y + i * 30} l S\n")
    for j in range(cols + 1):
        ops.append(f"{x + j * size} {y} m {x + j * size} {y + rows * 30} l S\n")
    return "".join(ops)


@pytest.fixture
def sample_pdf(tmp_path) -> Path:
    page1 = (
        text_at(20, 270, "Passport fee is Rs 5000")
        + text_at(20, 250, "Processing 10 days", SECOND_FONT)
        + grid(20, 100, 2, 2)
        + text_at(25, 138, "Service")
        + text_at(105, 138, "Fee")
        + text_at(25, 108, "Normal")
        + text_at(105, 108, "5000")
    )
    page2 = ""  # no characters at all: a scan would look like this
    path = tmp_path / "sample.pdf"
    path.write_bytes(make_pdf([page1, page2]))
    return path


# ---------------------------------------------------------------------- extract_pdf -----------


def test_pdf_pages_text_and_font_names(sample_pdf):
    result = extract_pdf(sample_pdf)
    first, second = result["pages"]
    assert first["page"] == 1 and "Passport fee is Rs 5000" in first["text"]
    assert first["char_count"] == len(first["text"])
    # Distinct font names with a character count each (step 008 reads these to find Preeti).
    assert set(first["fonts"]) == {"Helvetica", "Courier"}
    assert first["fonts"]["Courier"] == len("Processing 10 days")
    assert first["flags"] == [] and first["images"] == 0
    assert second["text"] == "" and second["fonts"] == {}


def test_pdf_page_without_characters_is_flagged_no_text_layer(sample_pdf):
    first, second = extract_pdf(sample_pdf)["pages"]
    assert second["flags"] == [extract_docs.NO_TEXT_LAYER]
    assert first["flags"] == []


def test_pdf_tables_keep_rows_and_cells(sample_pdf):
    tables = extract_pdf(sample_pdf)["tables"]
    assert len(tables) == 1 and tables[0]["page"] == 1
    # The amount stays next to the service it belongs to: that is why tables are not flattened.
    assert tables[0]["rows"] == [["Service", "Fee"], ["Normal", "5000"]]
    # Quality signals so step 012 can tell a full fee table from a ruled empty box.
    assert (tables[0]["n_rows"], tables[0]["n_cols"], tables[0]["non_empty_share"]) == (2, 2, 1.0)
    x0, top, x1, bottom = tables[0]["bbox"]
    assert x0 < x1 and top < bottom


def test_pdf_text_is_returned_as_is_without_a_prose_filter(tmp_path):
    # Digits, currency and punctuation only: exactly what a letters-only filter would delete.
    path = tmp_path / "fees.pdf"
    path.write_bytes(make_pdf([text_at(20, 200, "Rs. 5,000 / 35 days")]))
    assert extract_pdf(path)["pages"][0]["text"] == "Rs. 5,000 / 35 days"


def test_font_resources_ignore_standard_fonts_and_count_missing_maps(tmp_path):
    standard = tmp_path / "std.pdf"
    standard.write_bytes(make_pdf([text_at(20, 200, "hello")]))
    # Helvetica and Courier are built in: neither needs a /ToUnicode map.
    assert extract_pdf(standard)["font_resources"]["needing_to_unicode"] == 0

    custom = tmp_path / "custom.pdf"
    custom.write_bytes(make_pdf([text_at(20, 200, "hello")], font_base="Kalimati"))
    resources = extract_pdf(custom)["font_resources"]
    assert resources["needing_to_unicode"] == 1 and resources["with_to_unicode"] == 0
    # Latin text from a map-less font is not counted: only Devanagari characters are at risk.
    assert resources["devanagari_chars"] == 0


def devanagari_pdf(tmp_path, name, *, with_map: bool) -> Path:
    """One page whose text is two Devanagari letters set in the subset-named font ABCDEE+Kalimati."""
    path = tmp_path / name
    path.write_bytes(
        make_pdf(
            [text_at(20, 200, "AB")],
            font_base="ABCDEE+Kalimati",
            font_extra=DEVANAGARI_DIFFERENCES,
            to_unicode=TO_UNICODE_CMAP if with_map else None,
        )
    )
    return path


def test_devanagari_in_a_map_less_subset_font_is_counted_as_lost(tmp_path):
    """The join at the heart of signal 2: the font NAME from the resources dictionary
    ("ABCDEE+Kalimati", with subset prefix) must equal char["fontname"] from the characters."""
    result = extract_pdf(devanagari_pdf(tmp_path, "nomap.pdf", with_map=False))
    assert result["pages"][0]["text"] == "कख"
    assert result["pages"][0]["fonts"] == {"ABCDEE+Kalimati": 2}
    resources = result["font_resources"]
    assert resources["devanagari_chars"] == 2
    assert resources["devanagari_chars_without_to_unicode"] == 2
    assert resources["needing_to_unicode"] == 1 and resources["with_to_unicode"] == 0


def test_devanagari_in_a_font_with_to_unicode_is_not_counted_as_lost(tmp_path):
    result = extract_pdf(devanagari_pdf(tmp_path, "map.pdf", with_map=True))
    assert result["pages"][0]["text"] == "कख"
    resources = result["font_resources"]
    assert resources["devanagari_chars"] == 2
    assert resources["devanagari_chars_without_to_unicode"] == 0
    assert resources["with_to_unicode"] == 1


# --------------------------------------------------------------------------- extract_docx ----


def test_docx_text_includes_tables_in_order_and_keeps_their_structure(tmp_path):
    document = docx.Document()
    document.add_paragraph("Documents required")
    table = document.add_table(rows=2, cols=2)
    for cell, value in zip(
        [table.cell(0, 0), table.cell(0, 1), table.cell(1, 0), table.cell(1, 1)],
        ["Item", "Copies", "Citizenship", "२"],
    ):
        cell.text = value
    document.add_paragraph("नागरिकताको प्रमाणपत्र")
    path = tmp_path / "required.docx"
    document.save(str(path))

    result = extract_docx(path)
    assert result["text"] == "Documents required\nItem\tCopies\nCitizenship\t२\nनागरिकताको प्रमाणपत्र"
    assert result["tables"] == [
        {
            "page": None,
            "bbox": None,
            "n_rows": 2,
            "n_cols": 2,
            "non_empty_share": 1.0,
            "rows": [["Item", "Copies"], ["Citizenship", "२"]],
        }
    ]


# ----------------------------------------------------------------------------- evidence ------


def test_script_counts_separates_scripts_and_both_kinds_of_digit():
    counts = script_counts("राहदानी Rs 5000 रु २०८१ é")
    assert counts == {"devanagari": 9, "latin": 3, "digits_ascii": 4, "digits_devanagari": 4}


def test_nfc_does_not_collapse_whitespace():
    assert nfc("a\n  b") == "a\n  b"
    assert nfc(unicodedata.normalize("NFD", "é")) == "é"


LOTS = {"devanagari": 0, "latin": 500, "digits_ascii": 0, "digits_devanagari": 0}
NEPALI = {"devanagari": 500, "latin": 5, "digits_ascii": 0, "digits_devanagari": 0}
OK_FONTS = {"needing_to_unicode": 3, "with_to_unicode": 3, "devanagari_chars": 500,
            "devanagari_chars_without_to_unicode": 0}  # fmt: skip
BAD_FONTS = {**OK_FONTS, "with_to_unicode": 1, "devanagari_chars_without_to_unicode": 500}
KW = {"latin_share": 0.5, "min_letters": 50, "no_to_unicode_char_share": 0.5}


def test_preeti_signature_devanagari_title_with_latin_text():
    reasons = suspect_encoding_reasons("राहदानी ऐन", LOTS, OK_FONTS, **KW)
    assert reasons == ["title_is_devanagari_but_text_is_latin"]


def test_english_title_with_english_text_is_not_suspect():
    assert suspect_encoding_reasons("Passport Brochure", LOTS, OK_FONTS, **KW) == []


def test_devanagari_characters_in_fonts_without_maps_are_suspect():
    reasons = suspect_encoding_reasons("नागरिक बडापत्र", NEPALI, BAD_FONTS, **KW)
    assert reasons == ["many_chars_without_to_unicode"]
    assert suspect_encoding_reasons("नागरिक बडापत्र", NEPALI, OK_FONTS, **KW) == []


def test_short_text_decides_nothing():
    tiny = {"devanagari": 0, "latin": 10, "digits_ascii": 0, "digits_devanagari": 0}
    assert suspect_encoding_reasons("राहदानी", tiny, BAD_FONTS, **KW) == []


def test_docx_has_no_font_maps_so_only_the_title_signal_applies():
    assert suspect_encoding_reasons("नागरिक", NEPALI, None, **KW) == []


# --------------------------------------------------------------------------------- CLI --------

DOCS_TOML = """
[sites."example.test".documents]
suspect_latin_share = 0.5
suspect_min_letters = 50
suspect_no_to_unicode_char_share = 0.5
"""
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def build_run_with_documents(tmp_path):
    """The HTML fake run of test_extraction plus: 1 kept PDF, 1 kept .docx, 1 skipped .doc."""
    raw, out_root, rules = build_run(tmp_path, synthetic_pages())
    rules.write_text(SETTINGS_TOML + DOCS_TOML, encoding="utf-8")

    pdf_bytes = make_pdf([text_at(20, 200, "Fee Rs 5000"), ""])
    document = docx.Document()
    document.add_paragraph("Bring your citizenship")
    docx_path = tmp_path / "req.docx"
    document.save(str(docx_path))
    files = {
        "a": ("/uploads/fee.pdf", "application/pdf", ".pdf", pdf_bytes, "keep_service", "Fee schedule"),
        "b": ("/uploads/req.docx", DOCX_MIME, ".bin", docx_path.read_bytes(), "keep_service", "Required"),
        "c": ("/uploads/staff.doc", "application/msword", ".doc", b"\xd0\xcf not read", "skip", "Staff"),
    }
    manifest_rows, class_rows = [], []
    for letter, (path, mime, ext, content, label, title) in files.items():
        sha = letter * 64
        (raw / f"{sha}{ext}").write_bytes(content)
        url = f"https://{DOMAIN}{path}"
        manifest_rows.append(
            {"url": url, "final_url": url, "status": 200, "content_type": mime,
             "body_sha256": sha, "stored_file": f"{sha}{ext}", "title_hint": title}
        )  # fmt: skip
        class_rows.append({"url": url, "label": label, "reason": "test"})
    for target, rows in (
        (raw / "manifest.jsonl", manifest_rows),
        (out_root / DOMAIN / RUN / "classification.jsonl", class_rows),
    ):
        with target.open("a", encoding="utf-8", newline="") as handle:
            handle.writelines(json.dumps(r) + "\n" for r in rows)
    return raw, out_root, rules


def text_dir_of(out_root: Path) -> Path:
    return out_root / DOMAIN / RUN / "text"


def doc_index(out_root: Path) -> list[dict]:
    path = text_dir_of(out_root) / extract_docs_run.INDEX_NAME
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_cli_one_record_per_kept_document_and_skipped_file_is_absent(tmp_path):
    raw, out_root, rules = build_run_with_documents(tmp_path)
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    index = doc_index(out_root)
    assert sorted(r["kind"] for r in index) == ["docx", "pdf"]
    assert not any(r["url"].endswith("staff.doc") for r in index)
    assert not (text_dir_of(out_root) / f"{'c' * 64}.json").exists()

    record = json.loads((text_dir_of(out_root) / f"{'a' * 64}.json").read_text(encoding="utf-8"))
    assert record["page_count"] == 2 and len(record["pages"]) == 2
    assert record["char_count"] == len("Fee Rs 5000")
    assert record["flags"] == ["no_text_layer"]  # page 2 is empty
    assert record["script_counts"]["latin"] == 5  # "FeeRs": spaces and digits are not letters
    assert record["script_counts"]["digits_ascii"] == 4
    assert record["content_type"] == "application/pdf" and record["stored_file"] == f"{'a' * 64}.pdf"
    docx_record = json.loads((text_dir_of(out_root) / f"{'b' * 64}.json").read_text(encoding="utf-8"))
    assert docx_record["text"] == "Bring your citizenship" and docx_record["page_count"] is None
    # The index carries no page text or tables.
    assert all("pages" not in r and "text" not in r and "tables" not in r for r in index)
    assert record["tables_included_in_text"] is True and docx_record["tables_included_in_text"] is True


def test_cli_is_idempotent_byte_for_byte(tmp_path):
    raw, out_root, rules = build_run_with_documents(tmp_path)
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    before = {p.name: p.read_bytes() for p in text_dir_of(out_root).iterdir()}
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    assert {p.name: p.read_bytes() for p in text_dir_of(out_root).iterdir()} == before


def test_running_documents_then_html_keeps_all_document_records(tmp_path):
    """Regression for the 007a/007b integration hazard: 007a used to delete every <sha>.json in
    text/ that was not in its own set, which silently erased the document records."""
    raw, out_root, rules = build_run_with_documents(tmp_path)
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    doc_files = {f"{r['body_sha256']}.json" for r in doc_index(out_root)}
    assert len(doc_files) == 2
    before = {name: (text_dir_of(out_root) / name).read_bytes() for name in doc_files}

    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)  # 007a, twice, to exercise first run and re-run
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)

    for name in doc_files:
        assert (text_dir_of(out_root) / name).read_bytes() == before[name]
    assert (text_dir_of(out_root) / extract_docs_run.INDEX_NAME).is_file()
    assert (text_dir_of(out_root) / "index.jsonl").is_file()  # and 007a's own output is there too


def test_running_html_then_documents_keeps_all_html_records(tmp_path):
    raw, out_root, rules = build_run_with_documents(tmp_path)
    extract_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    html_files = {p.name for p in text_dir_of(out_root).glob("*.json") if len(p.stem) == 64}
    assert html_files  # otherwise the final assertion would pass vacuously
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    assert html_files <= {p.name for p in text_dir_of(out_root).iterdir()}


def test_documents_run_removes_only_files_its_own_index_listed(tmp_path):
    raw, out_root, rules = build_run_with_documents(tmp_path)
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    text_dir = text_dir_of(out_root)
    gone = text_dir / ("d" * 64 + ".json")
    gone.write_text("{}", encoding="utf-8")
    foreign = text_dir / ("e" * 64 + ".json")
    foreign.write_text("{}", encoding="utf-8")
    with (text_dir / extract_docs_run.INDEX_NAME).open("a", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps({"body_sha256": "d" * 64}) + "\n")
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    assert not gone.exists() and foreign.exists()


def test_a_kept_document_with_no_reader_is_recorded_and_does_not_stop_the_site(tmp_path):
    """It used to raise, so ONE unreadable file cost the whole site. The corpus holds 218 such
    kept documents (167 .xlsx, 48 .doc, 3 .xls), and the .xlsx are overwhelmingly customs
    monthly statistics rather than service content, so they are skipped by decision
    (developer, 2026-10-19). Skipped, but RECORDED: a silent drop is the thing to avoid.
    """
    raw, out_root, rules = build_run_with_documents(tmp_path)
    manifest = raw / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    rows[-1]["content_type"] = "application/vnd.ms-excel"
    rows[-1]["url"] = f"https://{DOMAIN}/uploads/revenue.xls"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    class_path = out_root / DOMAIN / RUN / "classification.jsonl"
    lines = class_path.read_text(encoding="utf-8").splitlines()
    lines[-1] = json.dumps(
        {"url": rows[-1]["url"], "label": "keep_service", "reason": "official_document"}
    )
    class_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)

    gap = json.loads(
        (out_root / DOMAIN / RUN / "text" / "unextractable.json").read_text(encoding="utf-8")
    )
    assert gap["count"] == 1
    only = gap["documents"][0]
    assert only["url"] == rows[-1]["url"]
    assert only["content_type"] == "application/vnd.ms-excel"
    assert only["reason"] == "unsupported_content_type"


def test_the_gap_file_is_written_even_when_there_is_no_gap(tmp_path):
    # "No unreadable documents" and "nobody looked" must not be the same state on disk.
    raw, out_root, rules = build_run_with_documents(tmp_path)
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    gap = json.loads(
        (out_root / DOMAIN / RUN / "text" / "unextractable.json").read_text(encoding="utf-8")
    )
    assert gap == {"count": 0, "documents": []}


def test_cli_raises_when_a_kept_file_is_missing_on_disk(tmp_path):
    raw, out_root, rules = build_run_with_documents(tmp_path)
    (raw / f"{'a' * 64}.pdf").unlink()
    with pytest.raises(extract_run.ExtractionError, match="missing on disk"):
        extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)


def test_cli_refuses_to_write_inside_the_raw_run(tmp_path):
    raw, _, rules = build_run_with_documents(tmp_path)
    with pytest.raises(extract_run.ExtractionError, match="raw run directory"):
        extract_docs_run.run(
            raw, rules, out_root=raw.parent.parent, raw_root_dir=raw.parent.parent
        )


def test_cli_records_suspect_encoding_flag_and_reasons(tmp_path):
    """suspect_encoding must reach flags and suspect_reasons through the CLI, not only the pure
    function: a Devanagari title over Latin-letter text is the Preeti signature."""
    raw, out_root, rules = build_run_with_documents(tmp_path)
    preeti_like = "k" * 80  # 80 Latin letters, no Devanagari
    (raw / f"{'a' * 64}.pdf").write_bytes(make_pdf([text_at(20, 200, preeti_like)]))
    manifest = raw / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        if row["body_sha256"] == "a" * 64:
            row["title_hint"] = "राहदानी ऐन"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    by_sha = {r["body_sha256"]: r for r in doc_index(out_root)}
    assert by_sha["a" * 64]["flags"] == ["suspect_encoding"]
    assert by_sha["a" * 64]["suspect_reasons"] == ["title_is_devanagari_but_text_is_latin"]
    assert by_sha["b" * 64]["flags"] == [] and by_sha["b" * 64]["suspect_reasons"] == []


def test_report_says_partial_map_loss_when_not_flagged(capsys):
    record = {
        "title_hint": "x", "url": "u", "char_count": 10, "page_count": 1, "table_count": 0,
        "kind": "pdf", "flags": [], "suspect_reasons": [], "pages": [],
        "font_resources": {"devanagari_chars": 200, "devanagari_chars_without_to_unicode": 10},
    }  # fmt: skip
    extract_docs_run.report([record], show=False)
    out = capsys.readouterr().out
    assert "partial map loss 5.0% (10/200 Devanagari chars), not flagged" in out
    assert "NOT 'verified clean'" in out


# ---------------------------------------------------------- previous_hashes / crash safety ----


def test_previous_hashes_missing_index_and_damaged_lines(tmp_path):
    assert extract_run.previous_hashes(tmp_path / "nope.jsonl") == set()
    index = tmp_path / "index.jsonl"
    good = "a" * 64
    index.write_text(
        f'{{"body_sha256": "{good}"}}\nnot json at all\n{{"no_hash": 1}}\n[1, 2]\n', encoding="utf-8"
    )
    # Damaged lines are skipped (a stale file left behind is the safe failure), good ones kept.
    assert extract_run.previous_hashes(index) == {good}


def test_crash_after_stale_deletion_does_not_orphan_stale_files(tmp_path, monkeypatch):
    """The index must be replaced LAST. If the run dies between deleting and indexing, the old
    index must still list the files, so the next run can finish the job."""
    raw, out_root, rules = build_run_with_documents(tmp_path)
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    text_dir = text_dir_of(out_root)
    gone = text_dir / ("d" * 64 + ".json")
    gone.write_text("{}", encoding="utf-8")
    with (text_dir / extract_docs_run.INDEX_NAME).open("a", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps({"body_sha256": "d" * 64}) + "\n")

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(extract_docs_run, "write_index", boom)
    with pytest.raises(OSError):
        extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    monkeypatch.undo()
    # The old index (listing "d...") survived the crash, so the next run is not blind to it.
    assert "d" * 64 in extract_run.previous_hashes(text_dir / extract_docs_run.INDEX_NAME)
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    assert not gone.exists()


def test_collision_with_another_extractors_record_raises(tmp_path):
    raw, out_root, rules = build_run_with_documents(tmp_path)
    text_dir = text_dir_of(out_root)
    text_dir.mkdir(parents=True, exist_ok=True)
    # Pretend 007a already owns the hash that a document record is about to be written to.
    (text_dir / "index.jsonl").write_text(json.dumps({"body_sha256": "a" * 64}) + "\n", encoding="utf-8")
    with pytest.raises(extract_run.ExtractionError, match="collide"):
        extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)


def _corrupt(path: Path) -> None:
    """A valid PDF header and nothing that follows it -- what the CDN served opmcm.gov.np."""
    path.write_bytes(b"%PDF-1.3\n%\xe2\xe3\xe4\xe5\n" + b"\x00" * 512)


def test_a_pdf_that_will_not_parse_is_recorded_and_does_not_stop_the_site(tmp_path):
    """opmcm.gov.np (1,252 pages) stopped on ONE PDF that giwmscdnone.gov.np itself truncates:
    56,631 bytes, valid header, no xref. A HEAD request returns Content-Length: 56631, exactly
    what we stored, so our copy is faithful and re-fetching would change nothing. The file's
    brokenness is a fact about the file; losing the site over it is a choice, and the wrong one.
    """
    raw, out_root, rules = build_run_with_documents(tmp_path)
    rows = [
        json.loads(line)
        for line in (raw / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    broken = next(r for r in rows if r["stored_file"].endswith(".pdf"))
    _corrupt(raw / broken["stored_file"])

    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)

    gap = json.loads(
        (out_root / DOMAIN / RUN / "text" / "unextractable.json").read_text(encoding="utf-8")
    )
    only = next(d for d in gap["documents"] if d["url"] == broken["url"])
    assert only["reason"] == "extraction_failed"
    # The error text must survive: "it failed" without saying how is not a usable record.
    assert only["error"]
    assert only["stored_file"] == broken["stored_file"]
    # And it must NOT appear in the corpus index.
    index = (out_root / DOMAIN / RUN / "text" / "index_documents.jsonl").read_text(
        encoding="utf-8"
    )
    assert broken["body_sha256"] not in index


def test_a_broken_reader_still_stops_the_site(tmp_path, monkeypatch):
    """The failure this relaxation must not hide. A missing dependency fails on EVERY file, and
    a site that silently extracted nothing looks exactly like a site with nothing to extract --
    so a failure RATE is still fatal and names itself.
    """
    raw, out_root, rules = build_run_with_documents(tmp_path)
    monkeypatch.setattr(
        extract_docs_run,
        "build_record",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("pdfminer is not installed")),
    )
    monkeypatch.setattr(extract_docs_run, "MIN_FAILED_TO_JUDGE", 1)
    with pytest.raises(extract_docs_run.ExtractionError, match="broken reader"):
        extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)


def test_one_bad_file_on_a_small_site_does_not_trip_the_rate_check(tmp_path):
    """MIN_FAILED_TO_JUDGE exists for this: on a site with few documents, one corrupt file is
    100% of nothing much, and a share alone would make the relaxation useless.
    """
    raw, out_root, rules = build_run_with_documents(tmp_path)
    rows = [
        json.loads(line)
        for line in (raw / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    for row in rows:
        if row["stored_file"].endswith(".pdf"):
            _corrupt(raw / row["stored_file"])
    # Every document fails, but fewer than MIN_FAILED_TO_JUDGE of them, so the site completes.
    assert extract_docs_run.MIN_FAILED_TO_JUDGE > 1
    extract_docs_run.run(raw, rules, out_root, raw_root_dir=raw.parent.parent)
    gap = json.loads(
        (out_root / DOMAIN / RUN / "text" / "unextractable.json").read_text(encoding="utf-8")
    )
    assert gap["count"] >= 1
    assert all(d["reason"] == "extraction_failed" for d in gap["documents"])
