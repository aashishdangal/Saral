"""Offline tests for processing/tables.py and tables_run.py (step 009b).

Every fixture is a literal below: no data/, no government files, no Tesseract. The two functions
that touch a PDF (`read_geometry`, `ocr_tables`) are monkeypatched; the cell readings are the real
strings measured in the spike (the digital charter's page-5 fee table).
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image

from processing import ocr, site_rules, tables, tables_run
from processing.extract_run import ExtractionError
from processing.tables import (
    AGREE,
    BOTH_EMPTY,
    DIGITS_DISAGREE,
    LETTERS_DIFFER,
    NO_CELL,
    OCR_FAILED,
    ONE_SIDE_EMPTY,
    build_record,
    cell_record,
    check_failure_rate,
    check_shapes,
    compare_readings,
    crop_cell,
    digit_string,
    failed_cell_record,
    is_safe_to_publish,
)

SHA = "a" * 64
# A page of Tesseract TSV with no words: the header row only.
TSV_HEADER = chr(9).join(
    ["level", "page_num", "block_num", "par_num", "line_num", "word_num"]
    + ["left", "top", "width", "height", "conf", "text"]
) + chr(10)
ZERO_SHA = "b" * 64


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch):
    monkeypatch.setattr(ocr, "load_dotenv", lambda *a, **k: False)


def status(text_layer, ocr_text):
    return compare_readings(text_layer, ocr_text)["status"]


# --------------------------------------------------------------------------- digits -------------


def test_devanagari_and_ascii_digits_compare_equal_but_are_not_rewritten():
    assert digit_string("रु.९,५००/-") == "9500"
    assert digit_string("Rs. 9,500") == "9500"
    assert digit_string("नयाँ") == ""
    # Comparison only: the record keeps the original characters.
    cell = cell_record(1, 1, [0, 0, 1, 1], "रु.९,५००/-", "Rs.9,500")
    assert cell["text_layer"] == "रु.९,५००/-" and cell["ocr"] == "Rs.9,500"


def test_separators_do_not_matter_but_every_digit_does():
    assert digit_string("२०,०००") == digit_string("20000")
    assert digit_string("१,००,०००") == digit_string("100000")  # Indian grouping
    assert digit_string("२५,०००") != digit_string("२२५,०००")


def test_a_decimal_point_is_not_a_separator():
    # A rate wrong by a factor of ten: 1.5% read as 15%.
    assert digit_string("१.५%") == "1.5%"
    assert digit_string("१.५%") != digit_string("१५%")
    assert status("दर १.५%", "दर १५%") == DIGITS_DISAGREE


def test_a_range_is_not_one_number():
    assert digit_string("१०-१५ दिन") == "10-15"
    assert digit_string("१०-१५ दिन") != digit_string("१०१५ दिन")
    assert status("१०-१५ दिन", "१०१५ दिन") == DIGITS_DISAGREE
    assert digit_string("१०\u2013१५") == digit_string("१०-१५")  # an en dash is the same range


def test_two_numbers_are_not_merged_into_one():
    assert digit_string("१४ ५००") != digit_string("१४,५००")
    assert digit_string("रु.१४,५००/-\n(नियमावली २०७७, अनुसूची-४(१)ज)") == "14500 2077 4 1"


def test_a_serial_dot_and_currency_marks_are_not_part_of_the_number():
    assert digit_string("२५.") == "25"
    assert digit_string("रु.२०,०००/-") == "20000"
    assert digit_string("&.20,000/.") == "20000"


# --------------------------------------------------------------------------- classifier ---------


def test_the_real_five_read_as_two_is_a_digit_disagreement():
    result = compare_readings("रु.९,५००/-", "रु.९,२००/-")
    assert result["status"] == DIGITS_DISAGREE
    assert result["digits_compared"] == {"text_layer": "9500", "ocr": "9200"}


def test_the_real_invented_digit_is_a_digit_disagreement():
    # 25,000 became 225,000 in cell OCR.
    assert status("रु.२५,०००/-", "रु.२२५,०००/-") == DIGITS_DISAGREE


def test_one_reading_without_digits_where_the_other_has_them_is_a_digit_disagreement():
    assert status("रु.१४,५००/-", "रु. /-") == DIGITS_DISAGREE


def test_wrecked_letters_with_right_digits_is_letters_only():
    # The real renewal cell: OCR read the digits but turned रु. into &.
    assert status("रु.२०,०००/-", "&.20,000/.") == LETTERS_DIFFER


def test_identical_readings_agree():
    assert status("३४", "३४") == AGREE
    assert status("नयाँ (new)", "नयाँ (NEW)") == AGREE  # case and punctuation are not letters


def test_both_empty_and_one_side_empty():
    assert status("", "") == BOTH_EMPTY
    assert status(None, "  \n") == BOTH_EMPTY
    assert status("", "रु.९,५००/-") == ONE_SIDE_EMPTY
    assert status("रु.९,५००/-", "") == ONE_SIDE_EMPTY


def test_a_stray_mark_counts_as_filled_not_empty():
    # A lone '-' might be a real "none" in a fee column; it is flagged, not ignored.
    assert status("", "-") == ONE_SIDE_EMPTY


def test_a_grid_position_without_a_cell_is_recorded_as_no_cell():
    cell = cell_record(1, 2, None, None, None)
    assert cell["status"] == NO_CELL and cell["needs_human_verification"] is False


# --------------------------------------------------------------------------- no winner ----------


CELL_KEYS = {
    "row",
    "col",
    "bbox",
    "status",
    "needs_human_verification",
    "text_layer",
    "ocr",
    "digits_compared",
}


def test_a_cell_exposes_both_readings_and_nothing_that_could_be_the_answer():
    # The EXACT key set, not a deny-list: adding any field (`value`, `best`, `resolved`,
    # `preferred`...) must fail here and be argued about, because the property that must hold
    # forever is "both readings and nothing else".
    for cell in (
        cell_record(2, 4, [1, 2, 3, 4], "रु.९,५००/-", "रु.९,२००/-"),  # disagreement
        cell_record(2, 4, [1, 2, 3, 4], "३४", "३४"),  # agreement
        cell_record(2, 4, [1, 2, 3, 4], "", ""),  # empty
        cell_record(2, 4, None, None, None),  # no cell
    ):
        assert set(cell) == CELL_KEYS
    cell = cell_record(2, 4, [1, 2, 3, 4], "रु.९,५००/-", "रु.९,२००/-")
    assert cell["needs_human_verification"] is True
    assert cell["text_layer"] == "रु.९,५००/-" and cell["ocr"] == "रु.९,२००/-"


def test_a_failed_cell_has_the_same_keys_plus_the_error():
    cell = failed_cell_record(1, 1, [0, 0, 1, 1], "६६", "OcrError: boom")
    assert set(cell) == CELL_KEYS | {"ocr_error"}
    assert cell["ocr"] is None and cell["text_layer"] == "६६"


def test_digits_compared_is_a_comparison_aid_for_every_cell_of_a_record():
    for table in fixture_record()["tables"]:
        for cell in table["cells"]:
            assert set(cell["digits_compared"]) == {"text_layer", "ocr"}


# --------------------------------------------------------------------------- publish gate -------

# A 2-row table. Geometry cells: {"bbox", "text"}; OCR reads line up with them.
CLEAN_ROWS = [[{"bbox": [0, 0, 1, 1], "text": "३४"}, {"bbox": [1, 0, 2, 1], "text": "६६"}]]
CLEAN_OCR = [[["३४", "६६"]]]


def geometry_of(rows):
    return [{"page": 5, "bbox": [0.0, 0.0, 2.0, 1.0], "page_size": [600, 800], "rows": rows}]


def record_of(rows, ocr_reads, sha=SHA):
    return build_record(
        body_sha256=sha, url="u", title_hint="t", kind="pdf", reasons=["r"], dpi=300,
        engine="tesseract 5", geometry=geometry_of(rows), ocr_text=ocr_reads,
    )  # fmt: skip


def fixture_record():
    rows = [
        [{"bbox": [0, 0, 1, 1], "text": "रु.९,५००/-"}, {"bbox": [1, 0, 2, 1], "text": "रु.२५,०००/-"}]
    ]
    return record_of(rows, [[["रु.९,२००/-", "रु.२२५,०००/-"]]])


def test_a_clean_table_is_safe_to_publish_but_never_verified():
    record = record_of(CLEAN_ROWS, CLEAN_OCR)
    assert record["tables"][0]["safe_to_publish"] is True
    assert record["safe_to_publish"] is True
    assert record["verified"] is False and record["tables"][0]["verified"] is False


def test_any_digit_disagreement_makes_the_table_and_document_unsafe():
    record = fixture_record()
    assert record["counts"][DIGITS_DISAGREE] == 2
    assert record["tables"][0]["safe_to_publish"] is False
    assert record["safe_to_publish"] is False


def test_an_empty_vs_filled_mismatch_is_unsafe_even_with_matching_digits():
    rows = [[{"bbox": [0, 0, 1, 1], "text": "३४"}, {"bbox": [1, 0, 2, 1], "text": ""}]]
    record = record_of(rows, [[["३४", "noise"]]])
    assert record["counts"][ONE_SIDE_EMPTY] == 1
    assert record["tables"][0]["safe_to_publish"] is False


def test_a_failed_cell_ocr_is_unsafe_and_keeps_only_the_text_layer():
    record = record_of(CLEAN_ROWS, [[["३४", {"error": "OcrError: boom"}]]])
    cell = record["tables"][0]["cells"][1]
    assert cell["status"] == OCR_FAILED and cell["ocr"] is None and cell["text_layer"] == "६६"
    assert record["tables"][0]["safe_to_publish"] is False


def test_a_letters_only_difference_blocks_the_gate():
    # Each pair has IDENTICAL digits and differs only in letters, and each is a fact a citizen
    # acts on: days vs months, free vs chargeable, five hundred vs seven hundred in words.
    for text_layer, ocr_text in [
        ("१५ दिन", "१५ महिना"),
        ("निःशुल्क", "शुल्क"),
        ("पाँच सय", "सात सय"),
    ]:
        assert status(text_layer, ocr_text) == LETTERS_DIFFER
        rows = [[{"bbox": [0, 0, 1, 1], "text": text_layer}]]
        record = record_of(rows, [[[ocr_text]]])
        assert record["tables"][0]["cells"][0]["needs_human_verification"] is True
        assert record["tables"][0]["safe_to_publish"] is False
        assert record["safe_to_publish"] is False
    clean = {AGREE: 3, BOTH_EMPTY: 2, NO_CELL: 1}
    assert is_safe_to_publish(clean, structure_reliable=True)
    assert not is_safe_to_publish({LETTERS_DIFFER: 1, AGREE: 9}, structure_reliable=True)
    assert not is_safe_to_publish({DIGITS_DISAGREE: 1}, structure_reliable=True)
    assert not is_safe_to_publish({ONE_SIDE_EMPTY: 1}, structure_reliable=True)


def test_cells_are_one_based_and_counted():
    record = fixture_record()
    cells = record["tables"][0]["cells"]
    assert [(c["row"], c["col"]) for c in cells] == [(1, 1), (1, 2)]
    assert record["tables"][0]["table"] == 1 and record["cell_count"] == 2


def test_cell_ocr_passes_psm_6_to_tesseract_without_touching_the_page_mode(monkeypatch):
    seen = []

    def fake_tesseract(png, dpi, psm=None):
        seen.append((psm, ocr.PAGE_SEGMENTATION_MODE))
        return TSV_HEADER

    monkeypatch.setattr(tables, "run_tesseract", fake_tesseract)
    assert tables.ocr_cell_image(b"png", 300) == ""
    assert seen == [(6, 3)]  # the cell asks for 6; the module constant stays 3 throughout


def test_run_tesseract_psm_defaults_to_the_page_mode(monkeypatch, tmp_path):
    commands = []

    class Done:
        returncode, stdout, stderr = 0, b"", b""

    def fake_run(command, **kwargs):
        commands.append(command)
        return Done()

    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    ocr.run_tesseract(b"x", 300)
    ocr.run_tesseract(b"x", 300, psm=6)
    modes = [c[c.index("--psm") + 1] for c in commands]
    assert modes == ["3", "6"]


def test_a_table_empty_on_both_sides_is_not_safe_to_publish():
    # The MRP blank form: every cell empty in both readings, so there is nothing to agree about.
    rows = [[{"bbox": [0, 0, 1, 1], "text": ""}, {"bbox": [1, 0, 2, 1], "text": None}]]
    record = record_of(rows, [[["", ""]]])
    assert record["counts"][BOTH_EMPTY] == 2
    assert record["tables"][0]["safe_to_publish"] is False
    assert record["safe_to_publish"] is False
    assert not is_safe_to_publish({BOTH_EMPTY: 5, NO_CELL: 2}, structure_reliable=True)


def test_a_table_with_many_missing_cells_is_marked_structurally_unreliable():
    cell = {"bbox": [0, 0, 1, 1], "text": "३४"}
    hole = {"bbox": None, "text": None}
    sparse = record_of([[cell, hole, hole, hole]], [[["३४", None, None, None]]])["tables"][0]
    assert sparse["no_cell_share"] == 0.75 and sparse["structure_reliable"] is False
    solid = record_of(CLEAN_ROWS, CLEAN_OCR)["tables"][0]
    assert solid["no_cell_share"] == 0.0 and solid["structure_reliable"] is True


# --------------------------------------------------------------------------- the CLI -----------

TEXT_ROWS = [["३४", "६६"]]
SOURCE = {
    "kind": "pdf",
    "stored_file": "doc.pdf",
    "table_count": 1,
    "tables": [{"page": 5, "bbox": [0.0, 0.0, 2.0, 1.0], "rows": TEXT_ROWS}],
}
SOURCE_ZERO = {"kind": "pdf", "stored_file": "none.pdf", "table_count": 0, "tables": []}


def route(kind: str = "ocr") -> dict:
    return {"url": f"https://x/{kind}.pdf", "title_hint": kind, "route": kind, "reasons": ["r"]}


def make_tree(tmp_path: Path, routes: dict | None, sources: dict | None = None) -> Path:
    """tmp/raw/dom/run (with the PDFs) and tmp/processed/dom/run with the 008c / 007b files."""
    run_dir = tmp_path / "raw" / "dom" / "run"
    run_dir.mkdir(parents=True)
    for name in ("doc.pdf", "none.pdf"):
        (run_dir / name).write_bytes(b"%PDF fake")
    out = tmp_path / "processed" / "dom" / "run"
    (out / "quality").mkdir(parents=True)
    (out / "text").mkdir(parents=True)
    if routes is not None:
        (out / "quality" / "routes.json").write_text(json.dumps(routes), encoding="utf-8")
    for sha, source in (sources or {}).items():
        body = source if isinstance(source, str) else json.dumps(source, ensure_ascii=False)
        (out / "text" / f"{sha}.json").write_text(body, encoding="utf-8")
    return run_dir


@pytest.fixture
def fake_pdf(monkeypatch):
    """Geometry equal to SOURCE's tables, and OCR that misreads one digit."""
    rows = [[{"bbox": [0, 0, 1, 1], "text": "३४"}, {"bbox": [1, 0, 2, 1], "text": "६६"}]]
    monkeypatch.setattr(tables, "read_geometry", lambda path: geometry_of(rows))
    monkeypatch.setattr(
        tables, "ocr_tables", lambda path, geometry, dpi, on_table=None: [[["३४", "६५"]]]
    )
    monkeypatch.setattr(tables_run, "check_toolchain", lambda: "tesseract 5")
    monkeypatch.setattr(tables_run, "ocr_dpi", lambda: 300)


def run_cli(tmp_path: Path, run_dir: Path) -> list[dict]:
    return tables_run.run(run_dir, out_root=tmp_path / "processed", raw_root_dir=tmp_path / "raw")


def test_run_writes_a_record_and_index_and_skips_a_document_without_tables(
    tmp_path, fake_pdf, capsys
):
    routes = {SHA: route(), ZERO_SHA: route(), "c" * 64: route("usable")}
    run_dir = make_tree(tmp_path, routes, {SHA: SOURCE, ZERO_SHA: SOURCE_ZERO})
    records = run_cli(tmp_path, run_dir)  # the usable document has no 007b record: never read
    assert [r["body_sha256"] for r in records] == [SHA]
    out = tmp_path / "processed" / "dom" / "run" / "tables"
    assert {p.name for p in out.iterdir()} == {"index.jsonl", f"{SHA}.json"}  # nothing for ZERO_SHA
    index = [json.loads(line) for line in (out / "index.jsonl").read_text("utf-8").splitlines()]
    assert len(index) == 1 and "tables" not in index[0]
    printed = capsys.readouterr().out
    assert f"skipped {ZERO_SHA[:8]}" in printed
    assert "DIGITS p5 table 1 row 1 col 2" in printed and "'६६'" in printed and "'६५'" in printed
    assert "THE FLOOR" in printed
    assert "STRUCTURE UNRELIABLE" not in printed  # a solid table must not cry wolf


def test_the_record_keeps_both_readings_and_is_not_safe(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    record = run_cli(tmp_path, run_dir)[0]
    assert record["verified"] is False and record["safe_to_publish"] is False
    cell = record["tables"][0]["cells"][1]
    assert (cell["text_layer"], cell["ocr"], cell["status"]) == ("६६", "६५", DIGITS_DISAGREE)
    on_disk = json.loads((tmp_path / "processed/dom/run/tables" / f"{SHA}.json").read_text("utf-8"))
    assert on_disk == record
    assert record["sources"]["ocr"]["page_segmentation_mode"] == 6


def test_only_documents_without_tables_still_writes_an_empty_index(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {ZERO_SHA: route()}, {ZERO_SHA: SOURCE_ZERO})
    assert run_cli(tmp_path, run_dir) == []
    assert (tmp_path / "processed/dom/run/tables/index.jsonl").read_text("utf-8") == ""


def test_second_run_is_byte_identical(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    run_cli(tmp_path, run_dir)
    out = tmp_path / "processed" / "dom" / "run" / "tables"
    first = {p.name: p.read_bytes() for p in out.iterdir()}
    run_cli(tmp_path, run_dir)
    assert {p.name: p.read_bytes() for p in out.iterdir()} == first


def test_missing_routes_json_names_step_008c(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, None)
    with pytest.raises(ExtractionError, match="008c"):
        run_cli(tmp_path, run_dir)


def test_missing_007b_record_names_the_file_and_the_step(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {SHA: route()}, {})
    with pytest.raises(ExtractionError, match=rf"{SHA}\.json.*007b"):
        run_cli(tmp_path, run_dir)


def test_corrupt_007b_record_names_the_file(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: "{not json"})
    with pytest.raises(ExtractionError, match=f"{SHA}.json"):
        run_cli(tmp_path, run_dir)


def test_007b_record_without_tables_names_the_file(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: {"kind": "pdf", "stored_file": "doc.pdf"}})
    with pytest.raises(ExtractionError, match=f"{SHA}.json"):
        run_cli(tmp_path, run_dir)


def test_tables_that_no_longer_match_007b_are_refused(tmp_path, fake_pdf):
    changed = {**SOURCE, "tables": [{**SOURCE["tables"][0], "rows": [["३४", "६७"]]}]}
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: changed})
    with pytest.raises(ExtractionError, match=rf"{SHA}\.json.*007b"):
        run_cli(tmp_path, run_dir)


def test_refuses_to_write_inside_the_raw_run_dir(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    with pytest.raises(ExtractionError, match="raw run directory"):
        tables_run.run(run_dir, out_root=tmp_path / "raw", raw_root_dir=tmp_path / "raw")


def test_emptied_routes_does_not_delete_existing_records(tmp_path, fake_pdf):
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    run_cli(tmp_path, run_dir)
    (tmp_path / "processed/dom/run/quality/routes.json").write_text("{}", "utf-8")
    with pytest.raises(ExtractionError, match="refusing to delete"):
        run_cli(tmp_path, run_dir)


def test_the_report_warns_about_an_unreliable_structure(tmp_path, monkeypatch, capsys, fake_pdf):
    cell = {"bbox": [0, 0, 1, 1], "text": "६६"}
    hole = {"bbox": None, "text": None}
    monkeypatch.setattr(tables, "read_geometry", lambda path: geometry_of([[cell, hole, hole]]))
    monkeypatch.setattr(tables, "ocr_tables", lambda *a, **k: [[["६५", None, None]]])
    source = {**SOURCE, "tables": [{**SOURCE["tables"][0], "rows": [["६६", None, None]]}]}
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: source})
    run_cli(tmp_path, run_dir)
    printed = capsys.readouterr().out
    assert "STRUCTURE UNRELIABLE" in printed and "[position unreliable]" in printed


def test_a_table_clean_on_digits_but_structurally_unreliable_is_not_safe_to_publish():
    # Every filled cell agrees, yet 3 of 4 grid positions have no cell: the coordinates are suspect.
    cell = {"bbox": [0, 0, 1, 1], "text": "३४"}
    hole = {"bbox": None, "text": None}
    record = record_of([[cell, hole, hole, hole]], [[["३४", None, None, None]]])
    table = record["tables"][0]
    assert table["counts"][AGREE] == 1 and table["counts"][DIGITS_DISAGREE] == 0
    assert table["structure_reliable"] is False
    assert table["safe_to_publish"] is False and record["safe_to_publish"] is False
    assert not is_safe_to_publish({AGREE: 1}, structure_reliable=False)


# --------------------------------------------------------------------------- shapes ------------


def test_an_ocr_result_one_cell_short_is_refused_not_silently_dropped():
    # Two cells, OCR for only the first: the second (the fee) must not vanish from the record.
    rows = [[{"bbox": [0, 0, 1, 1], "text": "३४"}, {"bbox": [1, 0, 2, 1], "text": "९५००"}]]
    with pytest.raises(ExtractionError, match="row 1 has 2 cells, OCR has 1"):
        record_of(rows, [[["३४"]]])


def test_ocr_with_the_wrong_number_of_rows_or_tables_is_refused():
    rows = [[{"bbox": [0, 0, 1, 1], "text": "३४"}]]
    with pytest.raises(ExtractionError, match="has 1 rows, OCR has 2"):
        record_of(rows, [[["३४"], ["६६"]]])
    with pytest.raises(ExtractionError, match="1 tables"):
        record_of(rows, [[[["३४"]]], [[["६६"]]]])
    with pytest.raises(ExtractionError, match="0 OCR tables for 1"):
        record_of(rows, [])


def test_a_box_without_an_ocr_result_or_the_reverse_is_refused():
    box = {"bbox": [0, 0, 1, 1], "text": "३४"}
    hole = {"bbox": None, "text": None}
    with pytest.raises(ExtractionError, match="col 1"):
        check_shapes(geometry_of([[box]]), [[[None]]], "label")
    with pytest.raises(ExtractionError, match="col 1"):
        check_shapes(geometry_of([[hole]]), [[["x"]]], "label")


def test_a_run_where_most_cells_failed_is_aborted():
    errors = {"error": "OcrError: boom"}
    with pytest.raises(ExtractionError, match="2 of 3 cells.*boom"):
        check_failure_rate([[["a", errors, errors]]], "doc.pdf")
    check_failure_rate(
        [[["a", "b", errors]]], "doc.pdf"
    )  # one in three is a bad cell, not a bad run
    check_failure_rate([[[None, None]]], "doc.pdf")  # nothing to read is not a failure


# --------------------------------------------------------------------------- coordinates --------


DPI = 144  # scale 2.0: one PDF point is two pixels, easy to reason about
WHITE, RED = (255, 255, 255), (255, 0, 0)


def page_image(width_pt=100, height_pt=50, scale=2) -> Image.Image:
    return Image.new("RGB", (width_pt * scale, height_pt * scale), WHITE)


def paint(image, x0, top, x1, bottom, scale=2, colour=RED):
    """Fill a rectangle given in PDF points."""
    image.paste(colour, (x0 * scale, top * scale, x1 * scale, bottom * scale))


def colours(image) -> set:
    return {colour for _, colour in image.getcolors()}


def decode(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("RGB")


PAD = tables.CELL_PADDING_PIXELS


def test_the_crop_lands_on_the_cell_at_dpi_over_72_with_the_inset_applied():
    image = page_image()
    paint(image, 10, 5, 20, 15)  # a red block exactly filling the cell (10,5)-(20,15) points
    crop = decode(crop_cell(image, [10, 5, 20, 15], DPI / 72, DPI))
    # Inset 1 pt = 2 px each side: the 20x20 px cell becomes 16x16, plus the white border.
    assert crop.size == (16 + 2 * PAD, 16 + 2 * PAD)
    assert crop.getpixel((PAD, PAD)) == RED and crop.getpixel((PAD + 15, PAD + 15)) == RED
    assert crop.getpixel((PAD - 1, PAD)) == WHITE and crop.getpixel((0, 0)) == WHITE


def test_a_crop_around_the_block_shows_exactly_the_part_of_it_that_is_inside():
    image = page_image()
    paint(image, 10, 5, 20, 15)
    # A cell 2 pt larger on each side: after the 1 pt inset the crop starts 2 px outside the block.
    crop = decode(crop_cell(image, [8, 3, 22, 17], DPI / 72, DPI))
    inner = [crop.getpixel((PAD + i, PAD + 10)) for i in range(24)]
    assert inner[:2] == [WHITE, WHITE] and inner[2:22] == [RED] * 20 and inner[22:] == [WHITE] * 2


def test_the_crop_follows_the_scale_not_a_fixed_dpi():
    image = page_image(scale=4)
    paint(image, 10, 5, 20, 15, scale=4)
    crop = decode(crop_cell(image, [10, 5, 20, 15], 288 / 72, 288))
    assert crop.size == (32 + 2 * PAD, 32 + 2 * PAD)  # 40 px cell minus 2x4 px inset
    assert crop.getpixel((PAD, PAD)) == RED


def test_a_cell_thinner_than_the_inset_shrinks_the_inset_instead_of_inverting():
    image = page_image()
    paint(image, 10, 5, 11, 15)
    crop = decode(crop_cell(image, [10, 5, 10.8, 15], DPI / 72, DPI))
    assert crop.width >= 1 + 2 * PAD and crop.height > 2 * PAD


def test_a_cell_at_the_page_edge_is_clamped_and_gets_no_black_pixels():
    image = page_image()  # all white
    crop = decode(crop_cell(image, [-5, -5, 5, 5], DPI / 72, DPI))
    assert colours(crop) == {WHITE}  # unclamped, PIL would fill the outside with black
    assert crop.size == (8 + 2 * PAD, 8 + 2 * PAD)
    far = decode(crop_cell(image, [95, 45, 110, 60], DPI / 72, DPI))
    assert colours(far) == {WHITE}


def test_a_cell_wholly_outside_the_image_is_an_error_not_a_blank_cell():
    with pytest.raises(ValueError, match="outside"):
        crop_cell(page_image(), [500, 500, 510, 510], DPI / 72, DPI)


def test_a_zero_area_cell_reads_as_empty_not_as_a_failure():
    image = page_image()
    crop = decode(crop_cell(image, [20, 5, 20, 15], DPI / 72, DPI))  # zero width
    assert colours(crop) == {WHITE} and crop.size == (1 + 2 * PAD, 1 + 2 * PAD)


def test_check_scale_accepts_a_match_and_three_pixels_and_refuses_four():
    table = {"page": 3, "page_size": [100, 50]}
    pdf_path = Path("doc.pdf")
    tables._check_scale(Image.new("RGB", (200, 100)), table, 2.0, pdf_path)
    tables._check_scale(Image.new("RGB", (203, 97)), table, 2.0, pdf_path)  # the 3 px tolerance
    for size in [(204, 100), (200, 104), (100, 200)]:
        with pytest.raises(RuntimeError, match=r"doc\.pdf page 3"):
            tables._check_scale(Image.new("RGB", size), table, 2.0, pdf_path)


class FakePdfium:
    def __init__(self, path):
        self.closed = False

    def close(self):
        self.closed = True


def png_of(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def fake_rendering(monkeypatch, image, rendered_pages):
    monkeypatch.setattr(tables.pdfium, "PdfDocument", FakePdfium)

    def render(pdf, index, dpi):
        rendered_pages.append(index)
        return png_of(image)

    monkeypatch.setattr(tables, "render_page", render)


def test_ocr_tables_renders_each_page_once_and_returns_the_geometry_shape(monkeypatch):
    rendered = []
    fake_rendering(monkeypatch, page_image(), rendered)
    seen = []

    def fake_ocr(png, dpi):
        seen.append(decode(png).size)
        if len(seen) == 2:
            raise ocr.OcrError("boom")
        return f"cell{len(seen)}"

    monkeypatch.setattr(tables, "ocr_cell_image", fake_ocr)
    box = lambda x0: {"bbox": [x0, 5, x0 + 10, 15], "text": "x"}
    hole = {"bbox": None, "text": None}
    geometry = [
        {
            "page": 2,
            "bbox": [0, 0, 1, 1],
            "page_size": [100, 50],
            "rows": [[box(10), hole, box(30)]],
        },
        {"page": 2, "bbox": [0, 0, 1, 1], "page_size": [100, 50], "rows": [[box(50)]]},
    ]
    result = tables.ocr_tables(Path("doc.pdf"), geometry, DPI)
    assert rendered == [1]  # page 2 is index 1, rendered ONCE for both of its tables
    assert result[0][0][0] == "cell1" and result[0][0][1] is None
    assert result[0][0][2] == {"error": "OcrError: boom"}  # a failed cell is recorded, not fatal
    assert result[1] == [["cell3"]]
    assert len(seen) == 3 and all(size == (16 + 2 * PAD, 16 + 2 * PAD) for size in seen)
    check_shapes(geometry, result, "label")  # the output really has the geometry's shape


def test_ocr_tables_refuses_a_page_whose_rendered_size_does_not_match(monkeypatch):
    fake_rendering(monkeypatch, page_image(width_pt=120), [])
    monkeypatch.setattr(tables, "ocr_cell_image", lambda png, dpi: "x")
    geometry = [
        {
            "page": 1,
            "bbox": [0, 0, 1, 1],
            "page_size": [100, 50],
            "rows": [[{"bbox": [10, 5, 20, 15], "text": "x"}]],
        }
    ]
    with pytest.raises(RuntimeError, match=r"doc\.pdf page 1"):
        tables.ocr_tables(Path("doc.pdf"), geometry, DPI)


def test_a_scale_mismatch_surfaces_from_the_cli_as_an_error_naming_the_file(tmp_path, monkeypatch):
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    geometry = geometry_of(
        [[{"bbox": [10, 5, 20, 15], "text": "३४"}, {"bbox": [20, 5, 30, 15], "text": "६६"}]]
    )
    monkeypatch.setattr(tables, "read_geometry", lambda path: geometry)
    monkeypatch.setattr(tables_run, "check_toolchain", lambda: "tesseract 5")
    monkeypatch.setattr(tables_run, "ocr_dpi", lambda: DPI)
    fake_rendering(monkeypatch, page_image(width_pt=120), [])  # page_size says 600x800: mismatch
    with pytest.raises(ExtractionError, match=r"doc\.pdf"):
        run_cli(tmp_path, run_dir)
    assert not (tmp_path / "processed/dom/run/tables" / f"{SHA}.json").exists()


def test_a_document_where_most_cells_fail_ocr_is_aborted_by_the_cli(
    tmp_path, monkeypatch, fake_pdf
):
    errors = {"error": "OcrError: tesseract is gone"}
    monkeypatch.setattr(tables, "ocr_tables", lambda *a, **k: [[[errors, errors]]])
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    with pytest.raises(ExtractionError, match="doc.pdf.*2 of 2 cells.*tesseract is gone"):
        run_cli(tmp_path, run_dir)


# --------------------------------------------------------------------------- 007b match ---------

RECORDED = [
    {"page": 5, "bbox": [0.0, 0.0, 2.0, 1.0], "rows": [["३४", "६६"]]},
    {"page": 6, "bbox": [0.0, 0.0, 2.0, 1.0], "rows": [["१"], ["२"]]},
]


def geometry_for(recorded):
    return [
        {
            "page": t["page"],
            "bbox": t["bbox"],
            "page_size": [600, 800],
            "rows": [[{"bbox": [0, 0, 1, 1], "text": text} for text in row] for row in t["rows"]],
        }
        for t in recorded
    ]


def test_check_against_007b_accepts_an_identical_reading():
    tables_run.check_against_007b(geometry_for(RECORDED), RECORDED, Path("x.json"))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda g: g.pop(),  # one table fewer
        lambda g: g.append(g[0]),  # one table more
        lambda g: g[0].update(page=9),  # a different page
        lambda g: g[0].update(bbox=[0.0, 0.0, 2.0, 1.5]),  # a different box
        lambda g: g[1]["rows"].pop(),  # one row fewer
        lambda g: g[0]["rows"][0].pop(),  # one cell fewer in a row
        lambda g: g[0]["rows"][0].append({"bbox": [0, 0, 1, 1], "text": "७"}),  # one cell more
        lambda g: g[0]["rows"][0][1].update(text="६७"),  # a different text
    ],
)
def test_check_against_007b_refuses_every_kind_of_difference(mutate):
    geometry = geometry_for(RECORDED)
    mutate(geometry)
    with pytest.raises(ExtractionError, match=r"x\.json.*007b"):
        tables_run.check_against_007b(geometry, RECORDED, Path("x.json"))


# --------------------------------------------------------------------------- page frame ---------


class FakeRow:
    def __init__(self):
        self.cells = [(0.0, 0.0, 10.0, 10.0), None]


class FakeTable:
    def __init__(self):
        self.bbox = (0.0, 0.0, 20.0, 10.0)
        self.rows = [FakeRow()]

    def extract(self):
        return [["३४", None]]


class FakePage:
    width, height = 100.0, 50.0

    def __init__(self, cropbox=(0, 0, 100, 50), rotation=0, tables_found=True):
        self.mediabox = (0, 0, 100, 50)
        self.cropbox = cropbox
        self.rotation = rotation
        self._tables = [FakeTable()] if tables_found else []

    def find_tables(self):
        return self._tables

    def flush_cache(self):
        pass


class FakePlumber:
    def __init__(self, pages):
        self.pages = pages

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_plumber(monkeypatch, *pages):
    import pdfplumber

    monkeypatch.setattr(pdfplumber, "open", lambda path: FakePlumber(list(pages)))


def test_read_geometry_returns_boxes_texts_and_page_size(monkeypatch):
    fake_plumber(monkeypatch, FakePage(), FakePage(tables_found=False))
    found = tables.read_geometry(Path("doc.pdf"))
    assert len(found) == 1 and found[0]["page"] == 1 and found[0]["page_size"] == [100.0, 50.0]
    assert found[0]["rows"] == [
        [{"bbox": [0.0, 0.0, 10.0, 10.0], "text": "३४"}, {"bbox": None, "text": None}]
    ]


def test_read_geometry_refuses_a_page_whose_cropbox_differs_from_its_mediabox(monkeypatch):
    # Same size, shifted origin: the size check cannot see this, the frame check must.
    fake_plumber(monkeypatch, FakePage(cropbox=(10, 10, 110, 60)))
    with pytest.raises(ExtractionError, match=r"doc\.pdf page 1.*CropBox"):
        tables.read_geometry(Path("doc.pdf"))


def test_read_geometry_refuses_a_rotated_page_with_tables(monkeypatch):
    fake_plumber(monkeypatch, FakePage(rotation=90))
    with pytest.raises(ExtractionError, match=r"doc\.pdf page 1.*rotated"):
        tables.read_geometry(Path("doc.pdf"))


def test_a_page_without_tables_is_not_checked_for_its_frame(monkeypatch):
    fake_plumber(monkeypatch, FakePage(cropbox=(10, 10, 110, 60), tables_found=False))
    assert tables.read_geometry(Path("doc.pdf")) == []


def test_the_report_tags_one_side_empty_lines_in_an_unreliable_table(
    tmp_path, monkeypatch, capsys, fake_pdf
):
    cell = {"bbox": [0, 0, 1, 1], "text": "६६"}
    empty = {"bbox": [1, 0, 2, 1], "text": ""}
    hole = {"bbox": None, "text": None}
    monkeypatch.setattr(tables, "read_geometry", lambda path: geometry_of([[cell, empty, hole]]))
    monkeypatch.setattr(tables, "ocr_tables", lambda *a, **k: [[["६६", "noise", None]]])
    source = {**SOURCE, "tables": [{**SOURCE["tables"][0], "rows": [["६६", "", None]]}]}
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: source})
    run_cli(tmp_path, run_dir)
    printed = capsys.readouterr().out
    line = next(ln for ln in printed.splitlines() if "ONE_SIDE_EMPTY p5 table 1 row 1 col 2" in ln)
    assert line.endswith("[position unreliable]")


def test_the_report_banner_never_says_safe_and_not_verified_together(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(tables, "read_geometry", lambda path: geometry_of(CLEAN_ROWS))
    monkeypatch.setattr(tables, "ocr_tables", lambda *a, **k: CLEAN_OCR)
    monkeypatch.setattr(tables_run, "check_toolchain", lambda: "tesseract 5")
    monkeypatch.setattr(tables_run, "ocr_dpi", lambda: 300)
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    run_cli(tmp_path, run_dir)
    printed = capsys.readouterr().out
    assert "NO DISAGREEMENTS FOUND (unverified)" in printed
    assert "SAFE TO PUBLISH, " not in printed.replace("NOT SAFE TO PUBLISH", "")


# ------------------------------------------ a site may decline the cross-check, and it is RECORDED


def _out(tmp_path: Path) -> Path:
    return tmp_path / "processed" / "dom" / "run"


def test_a_site_that_declines_writes_no_table_records(tmp_path, fake_pdf, monkeypatch):
    """Step 009b OCRs every detected table cell a SECOND time. Measured in tables, not pages:
    opmcm has 2,900 and customs 2,860, roughly five hours each -- more than all the page OCR of
    the corpus together -- while every cell it writes is verified=false, which CLAUDE.md forbids
    publishing from until a human checks it against the source PDF.
    """
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    monkeypatch.setattr(tables_run, "tables_cross_check", lambda domain: False)
    assert run_cli(tmp_path, run_dir) == []
    assert not (_out(tmp_path) / "tables" / f"{SHA}.json").exists()


def test_declining_is_recorded_not_silent(tmp_path, fake_pdf, monkeypatch):
    """The point of the note: a missing tables/ folder is indistinguishable from "we looked and
    found nothing", and a curator or step 012 must be able to tell those apart.
    """
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    monkeypatch.setattr(tables_run, "tables_cross_check", lambda domain: False)
    run_cli(tmp_path, run_dir)
    note = json.loads(
        (_out(tmp_path) / "tables" / tables_run.NOT_ATTEMPTED_NAME).read_text(encoding="utf-8")
    )
    assert note["attempted"] is False
    assert note["reason"]
    # It says exactly what was left undone, which is what makes turning it back on cheap.
    assert note["documents_with_tables"] == 1
    assert note["tables_not_cross_checked"] == SOURCE["table_count"]
    # And that the content is not lost, only the two-reading worksheet.
    assert "tables_recovered=false" in note["where_the_content_is"]


def test_a_declined_site_does_not_count_a_document_with_no_tables(
    tmp_path, fake_pdf, monkeypatch
):
    # ZERO_SHA has table_count 0, so it is not something left undone.
    run_dir = make_tree(
        tmp_path, {SHA: route(), ZERO_SHA: route()}, {SHA: SOURCE, ZERO_SHA: SOURCE_ZERO}
    )
    monkeypatch.setattr(tables_run, "tables_cross_check", lambda domain: False)
    run_cli(tmp_path, run_dir)
    note = json.loads(
        (_out(tmp_path) / "tables" / tables_run.NOT_ATTEMPTED_NAME).read_text(encoding="utf-8")
    )
    assert note["documents_with_tables"] == 1


def test_declining_runs_no_ocr_at_all(tmp_path, fake_pdf, monkeypatch):
    # The whole point is the saved CPU: not one cell may be OCR'd, and the toolchain need not
    # even be present.
    calls = []
    monkeypatch.setattr(tables_run, "tables_cross_check", lambda domain: False)
    monkeypatch.setattr(
        tables, "ocr_tables",
        lambda *a, **k: calls.append(1) or [[["x"]]],
    )
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    run_cli(tmp_path, run_dir)
    assert calls == []


def test_the_default_is_still_to_cross_check(tmp_path, fake_pdf):
    # A site with no [tables] table at all behaves exactly as before this change.
    run_dir = make_tree(tmp_path, {SHA: route()}, {SHA: SOURCE})
    records = run_cli(tmp_path, run_dir)
    assert records and (_out(tmp_path) / "tables" / f"{SHA}.json").exists()
    assert not (_out(tmp_path) / "tables" / tables_run.NOT_ATTEMPTED_NAME).exists()


def test_the_setting_must_be_a_boolean(tmp_path):
    rules = tmp_path / "rules.toml"
    rules.write_text(
        '[sites."example.test"]\nchrome_dom_chars = 1\nchrome_payload_chars = 1\n'
        'content_dom_margin = 1\ncontent_payload_margin = 1\n'
        '[sites."example.test".tables]\ncross_check = "no"\n',
        encoding="utf-8",
    )
    with pytest.raises(site_rules.SiteConfigError, match="cross_check must be true or false"):
        site_rules.tables_cross_check("example.test", rules)


def test_a_site_with_no_tables_table_defaults_to_true(tmp_path):
    rules = tmp_path / "rules.toml"
    rules.write_text(
        '[sites."example.test"]\nchrome_dom_chars = 1\nchrome_payload_chars = 1\n'
        'content_dom_margin = 1\ncontent_payload_margin = 1\n',
        encoding="utf-8",
    )
    assert site_rules.tables_cross_check("example.test", rules) is True


def test_the_live_sites_that_declined_are_recorded_as_such():
    """The five sites that had not yet run the cross-check when it was measured as the binding
    constraint: 9,616 tables between them, about 17 CPU-hours. A silent revert would quietly
    cost all of it back.
    """
    for domain in ("customs.gov.np", "dofe.gov.np", "donidcr.gov.np", "nepalpolice.gov.np",
                   "opmcm.gov.np"):
        assert site_rules.tables_cross_check(domain) is False, domain
    # The twelve that already completed it keep it: their worksheets exist and stay valid.
    for domain in ("nepalpassport.gov.np", "mowcsc.gov.np", "ssf.gov.np", "immigration.gov.np",
                   "moha.gov.np", "mofa.gov.np"):
        assert site_rules.tables_cross_check(domain) is True, domain
