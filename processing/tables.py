"""Fee-table cross-check: two independent readings of every table cell, never merged. Step 009b.

WHY THIS EXISTS. Step 009's OCR flattens tables into prose. The obvious fix, OCR each table cell on
its own, recovers the table STRUCTURE perfectly but gets the MONEY wrong. Measured on the digital
charter's page-5 fee table (6x6), against the 007b text layer:

    text layer      cell OCR
    रु.९,५००/-       रु.९,२००/-      OCR read ५ as २
    रु.२५,०००/-      रु.२२५,०००/-    OCR invented a digit (25,000 became 225,000)
    रु.१४,५००/-      रु.१४,२००/-
    रु.२०,०००/-      &.20,000/.     letters wrecked, digits right

The text layer is damaged too (008b: ि is overwritten in LETTERS, as in धनयमािली), but its numerals
were intact where we looked. So the text layer is the better source for digits and OCR the better
source for letters, and NEITHER may be trusted alone for a fee: a wrong fee costs a real person money.

Digits are not the only facts a citizen acts on. Processing times (`१५ दिन` vs `१५ महिना`: days vs
months), "free" (`निःशुल्क` vs `शुल्क`: free vs chargeable) and amounts in words (`पाँच सय` vs `सात सय`)
are all LETTERS. So ANY disagreement between the two readings, in digits or in letters, blocks
`safe_to_publish`. Digit disagreements are still counted separately because they are the measured,
dangerous case (OCR reads ५ as २).

So this module is a CROSS-CHECK, not an extractor. Each cell carries both readings, and the
comparison only decides whether a human has to look. It never picks a winner: a cell exposes its two
readings and nothing that could be read as the answer. Fees become publishable only after a person
has compared the PDF with the record and written the fee into content/ (CLAUDE.md: federal service
pages are hand-curated).

THE FLOOR: OCR misreads ५ as २, so an OCR digit must never be taken over the text layer, and no fee
may be published from these records until a human has checked it.

Functions here are pure except `read_geometry` (opens a PDF with pdfplumber) and `ocr_tables`
(renders pages and starts Tesseract). Tests replace those two.
"""

from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium

from processing import ocr
from processing.extract_run import ExtractionError
from processing.ocr import normalise_text, parse_tsv, render_page, run_tesseract, words_to_text

RECORD_VERSION = 1

# --psm 6 = "assume a single uniform block of text". It is what the spike validated for a lone
# cell; psm 3 (the page default in ocr.py) tries to find layout inside a box that has none.
CELL_PAGE_SEGMENTATION_MODE = 6

# Crop this far (PDF points, 1/72 inch) inside each cell so the ruling lines that border it are not
# OCR'd as characters like `|`. Roughly 4 px at 300 DPI.
CELL_INSET_POINTS = 1.0
# White border added around the crop: Tesseract reads text touching the image edge poorly.
CELL_PADDING_PIXELS = 12

# Cell classes. Order of the checks in `compare_readings` is the order of this list.
BOTH_EMPTY = "both_empty"
ONE_SIDE_EMPTY = "one_side_empty"  # one reading has text, the other has none
DIGITS_DISAGREE = "digits_disagree"  # THE DANGEROUS CASE: the two readings give different numbers
LETTERS_DIFFER = "letters_differ"  # same numbers, different letters. Expected often (the text layer
# is damaged in letters and OCR is noisy in letters), and it still blocks the gate: "days" vs
# "months", "free" vs "chargeable" and amounts in words are all differences in letters.
AGREE = "agree"
NO_CELL = "no_cell"  # the table grid has no cell here (a merged or missing cell): nothing to read
OCR_FAILED = "ocr_failed"  # Tesseract failed on this crop: only the text layer reading exists

CLASSES = (BOTH_EMPTY, ONE_SIDE_EMPTY, DIGITS_DISAGREE, LETTERS_DIFFER, AGREE, NO_CELL, OCR_FAILED)
# A table whose grid has more than this share of positions with no cell (merged or missing cells,
# or a table pdfplumber over-segmented into many columns) has coordinates that need not match the
# printed table, so the table is not safe_to_publish (a curator could not find "row 3 col 4").
#
# THIS BOUND IS CHOSEN, NOT MEASURED. It does not sit in a measured gap: we only have a handful of
# tables. The observed spread: the six over-segmented 24-column tables of the charter 2167b70c are
# at 0.50-0.60, the digital charter's page-5 fee table (aca3d4e4) is at 0.0, and that charter's
# page-6 table is at 0.70; other documents' tables land anywhere from 0.38 to 0.80. 0.25 is a
# judgement that errs towards refusing. Recorded in every record so the number travels with the data.
NO_CELL_SHARE_LIMIT = 0.25

# A cell in one of these needs a person with the PDF: the two readings do not agree, or one of
# them does not exist.
NEEDS_HUMAN = frozenset({ONE_SIDE_EMPTY, DIGITS_DISAGREE, LETTERS_DIFFER, OCR_FAILED})

# More than this share of a document's cells failing OCR means something is wrong with the run (a
# broken toolchain, a bad render), not with the cells: abort instead of writing thousands of
# `ocr_failed` cells that look like a finished record.
MAX_OCR_FAILURE_SHARE = 0.5


# --------------------------------------------------------------------------- comparison ---------

_DASHES = {0x2013: "-", 0x2014: "-", 0x2212: "-"}  # en dash, em dash, minus sign
# One number as printed: digits, optionally with thousands groups (`,` + 2-3 digits) and with
# `.` `-` `/` joining digit runs (decimals, ranges, dates), optionally followed by `%`.
_NUMBER = re.compile(r"[0-9]+(?:,[0-9]{2,3}(?![0-9])|\s*[.\-/]\s*[0-9]+)*(?:\s*%)?")


def digit_string(text: str | None) -> str:
    """The numbers of a reading in a script-free form, to COMPARE two readings. Not a value.

    This is a comparison aid: it is stored in a cell as `digits_compared` so a curator can see WHY
    two readings were judged different, but it is never a figure to read out, publish or parse. It
    can merge or reshape what is printed (a cell with several numbers becomes one space-joined
    string, a dropped comma disappears).

    What it does: every decimal digit of every script (Devanagari ०-९, ASCII 0-9) becomes the same
    ASCII digit, so `रु.९,५००` and `Rs.9,500` agree. Thousands separators are ignored (`20,000` ==
    `20000`, an unambiguous grouping). Everything that changes magnitude or shape is KEPT: a
    decimal point (`१.५%` != `१५%`), a range dash or slash between numbers (`१०-१५` != `१०१५`), a
    `%`, and the gap between two numbers (`१४ ५००` != `१४,५००`). A lost, added, repeated or changed
    digit always shows.

    What it CANNOT see (the letter comparison and the human cover these): currency marks and units
    (`रु`, `$`, `/-`), brackets, any punctuation that is not between two digits, whitespace inside
    a word, and line breaks. A `.` after a digit that is not followed by a digit (`२५.`) is
    ignored, as is the order of the words around the numbers.

    NOTE for whoever fixes digit handling later: the text layer's digit SCRIPT is not consistent
    either. Measured on the digital charter's page-5 fee table, the serial of row 6 is an ASCII
    `5.` in the text layer where the printed page has the Devanagari ५ (and OCR read it as `न्.`);
    the same mixing is the open `208१` item for नियमावली २०८१ in docs/PROGRESS.md. Comparing by
    numeric value, as here, hides the script difference on purpose, so it is NOT evidence that the
    text layer's digits are uniformly Devanagari. Do not rely on script to decide anything.
    """
    if not text:
        return ""
    ascii_text = "".join(
        str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text.translate(_DASHES)
    )
    numbers = []
    for match in _NUMBER.finditer(ascii_text):
        # Drop the whitespace around a joiner and the thousands commas, nothing else.
        numbers.append(re.sub(r"\s+", "", match.group()).replace(",", ""))
    return " ".join(numbers)


def letter_skeleton(text: str | None) -> str:
    """Only the letters (and the vowel signs attached to them), casefolded. FOR COMPARISON ONLY.

    Digits, spaces, punctuation and currency marks are dropped, so two readings of `रु.२०,०००/-`
    that differ only in the punctuation do not count as different letters. That is a blind spot on
    purpose (OCR scatters stray punctuation), and the human check covers it.
    """
    if not text:
        return ""
    folded = unicodedata.normalize("NFC", text).casefold()
    return "".join(ch for ch in folded if unicodedata.category(ch)[0] in "LM")


def _is_empty(text: str | None) -> bool:
    # Deliberately only whitespace. A lone `-` or a stray `|` from a ruling line is NOT empty: a
    # false alarm costs a curator a glance, while hiding a real mark in a fee column could cost a
    # citizen money.
    return not text or not text.strip()


def compare_readings(text_layer: str | None, ocr_text: str | None) -> dict:
    """Classify one cell from its two readings. Returns {"status", "digits_compared"}; picks nothing.

    `digits_compared` is the comparison aid of `digit_string` for each side (see its docstring):
    it shows why `9500` and `9200` were judged different. It is not a value.
    """
    compared = {"text_layer": digit_string(text_layer), "ocr": digit_string(ocr_text)}
    empty_text, empty_ocr = _is_empty(text_layer), _is_empty(ocr_text)
    if empty_text and empty_ocr:
        status = BOTH_EMPTY
    elif empty_text != empty_ocr:
        status = ONE_SIDE_EMPTY
    elif compared["text_layer"] != compared["ocr"]:
        # Includes "one side has numbers and the other has none": a number that one reading cannot
        # see is exactly what a human must settle.
        status = DIGITS_DISAGREE
    elif letter_skeleton(text_layer) != letter_skeleton(ocr_text):
        status = LETTERS_DIFFER
    else:
        status = AGREE
    return {"status": status, "digits_compared": compared}


def cell_record(row: int, col: int, bbox, text_layer: str | None, ocr_text: str | None) -> dict:
    """One cell with BOTH readings and the verdict, and nothing that could be read as the answer.

    The exact key set is a contract (a test pins it): a cell exposes its two readings and no
    `value`, `best` or `resolved` field. A disagreement must not be resolved by this code, and an
    agreement is still unverified. `digits_compared` is a comparison aid, never a value to read out.
    """
    if bbox is None:
        status, compared = NO_CELL, {"text_layer": "", "ocr": ""}
    else:
        result = compare_readings(text_layer, ocr_text)
        status, compared = result["status"], result["digits_compared"]
    return {
        "row": row,
        "col": col,
        "bbox": bbox,
        "status": status,
        "needs_human_verification": status in NEEDS_HUMAN,
        "text_layer": text_layer,
        "ocr": ocr_text,
        "digits_compared": compared,
    }


def failed_cell_record(row: int, col: int, bbox, text_layer: str | None, error: str) -> dict:
    """A cell whose crop Tesseract could not read. Only the text layer exists; never a guess."""
    return {
        "row": row,
        "col": col,
        "bbox": bbox,
        "status": OCR_FAILED,
        "needs_human_verification": True,
        "text_layer": text_layer,
        "ocr": None,
        "ocr_error": error,
        "digits_compared": {"text_layer": digit_string(text_layer), "ocr": ""},
    }


def table_record(table_number: int, page: int, bbox, cells: list[dict]) -> dict:
    """One table: its cells plus counts and the publish gate (computed here, never typed in)."""
    counts = Counter({status: 0 for status in CLASSES})
    counts.update(c["status"] for c in cells)
    no_cell_share = round(counts[NO_CELL] / len(cells), 4) if cells else 0.0
    structure_reliable = no_cell_share <= NO_CELL_SHARE_LIMIT
    return {
        "table": table_number,
        "page": page,
        "bbox": bbox,
        "n_rows": max((c["row"] for c in cells), default=0),
        "n_cols": max((c["col"] for c in cells), default=0),
        "cell_count": len(cells),
        "counts": dict(counts),
        # Can a curator trust "row R col C" to be the Rth row and Cth column of the PRINTED table?
        # Not when much of the grid has no cell: the readings may still agree, but the position is
        # an artefact of how pdfplumber cut the page. Open the PDF at the page and find the cell by
        # its content instead.
        "no_cell_share": no_cell_share,
        "structure_reliable": structure_reliable,
        # No human has compared this with the PDF. Nothing in this file flips it to true.
        "verified": False,
        "safe_to_publish": is_safe_to_publish(counts, structure_reliable=structure_reliable),
        "cells": cells,
    }


def is_safe_to_publish(counts: dict, *, structure_reliable: bool) -> bool:
    """True only when the cross-check found NOTHING to object to: a reliable structure, at least
    one filled cell, and no cell in which the two readings differ (digits OR letters), where one
    reading is missing, or where OCR failed.

    `structure_reliable` is a required argument, with no default, so a caller cannot forget it:
    this gate fails closed. If much of the grid has no cell, the row/column coordinates are
    artefacts of over-segmentation, so even a table whose readings all agree cannot be acted on
    (the curator cannot find the cell the record is talking about).

    Letters block the gate as well as digits. The first version only checked digits, on the premise
    that letters cannot change what a citizen does; that was wrong. `१५ दिन` vs `१५ महिना` (days vs
    months), `निःशुल्क` vs `शुल्क` (free vs chargeable) and `पाँच सय` vs `सात सय` (500 vs 700 in
    words) all differ only in letters.

    "At least one filled cell": a table that is empty on both sides (a blank application form) has
    nothing to agree about, and "no objections" must not read as "publishable fee table".

    Even then this is "no disagreements found", not "correct": `verified` stays false until a human
    has looked, and two flawed readings can agree on a wrong answer.
    """
    filled = sum(n for status, n in counts.items() if status not in (BOTH_EMPTY, NO_CELL))
    return (
        structure_reliable
        and filled > 0
        and counts.get(DIGITS_DISAGREE, 0) == 0
        and counts.get(LETTERS_DIFFER, 0) == 0
        and counts.get(ONE_SIDE_EMPTY, 0) == 0
        and counts.get(OCR_FAILED, 0) == 0
    )


def check_shapes(geometry: list[dict], ocr_text: list, label: str) -> None:
    """The OCR results must have exactly the geometry's shape: tables, rows, cells.

    A short `ocr_text` would otherwise make `zip` silently drop the missing cells, and a table with
    its fee cell dropped could still pass the gate. Also: a cell with a box must have an OCR result
    (text or error), and a position without a box must have none.
    """
    if len(geometry) != len(ocr_text):
        raise ExtractionError(f"{label}: {len(ocr_text)} OCR tables for {len(geometry)} tables")
    for t, (table, ocr_rows) in enumerate(zip(geometry, ocr_text), start=1):
        if len(table["rows"]) != len(ocr_rows):
            raise ExtractionError(
                f"{label}: table {t} has {len(table['rows'])} rows, OCR has {len(ocr_rows)}"
            )
        for r, (row, ocr_row) in enumerate(zip(table["rows"], ocr_rows), start=1):
            if len(row) != len(ocr_row):
                raise ExtractionError(
                    f"{label}: table {t} row {r} has {len(row)} cells, OCR has {len(ocr_row)}"
                )
            for c, (cell, read) in enumerate(zip(row, ocr_row), start=1):
                if (cell["bbox"] is None) != (read is None):
                    raise ExtractionError(
                        f"{label}: table {t} row {r} col {c}: cell box and OCR result disagree "
                        "about whether the cell exists"
                    )


def check_failure_rate(ocr_text: list, label: str) -> None:
    """Abort a document whose cell OCR mostly failed, instead of recording thousands of failures."""
    reads = [read for table in ocr_text for row in table for read in row if read is not None]
    failed = [read for read in reads if isinstance(read, dict)]
    if reads and len(failed) / len(reads) > MAX_OCR_FAILURE_SHARE:
        raise ExtractionError(
            f"{label}: OCR failed on {len(failed)} of {len(reads)} cells (more than "
            f"{MAX_OCR_FAILURE_SHARE:.0%}); first error: {failed[0]['error']}"
        )


def build_record(
    *, body_sha256: str, url: str, title_hint, kind: str, reasons: list[str], dpi: int,
    engine: str, geometry: list[dict], ocr_text: list[list[list[str | dict | None]]],
) -> dict:  # fmt: skip
    """The cross-check record for one document.

    `geometry` is `read_geometry`'s output; `ocr_text[t][r][c]` is the OCR of that cell: a string,
    None (no cell there), or {"error": "..."} when Tesseract failed on it. The two must have the
    same shape (`check_shapes` raises otherwise): a cell must never be dropped silently.
    """
    check_shapes(geometry, ocr_text, f"{body_sha256} ({url})")
    tables = []
    for number, (table, ocr_rows) in enumerate(zip(geometry, ocr_text, strict=True), start=1):
        cells = []
        for r, (row, ocr_row) in enumerate(zip(table["rows"], ocr_rows, strict=True), start=1):
            for c, (cell, read) in enumerate(zip(row, ocr_row, strict=True), start=1):
                if isinstance(read, dict):
                    cells.append(
                        failed_cell_record(r, c, cell["bbox"], cell["text"], read["error"])
                    )
                else:
                    cells.append(cell_record(r, c, cell["bbox"], cell["text"], read))
        tables.append(table_record(number, table["page"], table["bbox"], cells))
    totals = Counter({status: 0 for status in CLASSES})
    for table in tables:
        totals.update(table["counts"])
    return {
        "record_version": RECORD_VERSION,
        "body_sha256": body_sha256,
        "url": url,
        "title_hint": title_hint,
        "kind": kind,
        "routed_because": reasons,
        # Provenance of BOTH readings, so a reader knows what each column of the data is.
        "sources": {
            "text_layer": {
                "from": "pdfplumber extract() of the same table, identical to 007b's record",
                "trust": "digits mostly (008b damage is in letters, but the digit script is "
                "mixed); letters no",
            },
            "ocr": {
                "from": "each cell cropped from the rendered page and OCR'd on its own",
                "engine": engine,
                "languages": ocr.LANGUAGES,
                "dpi": dpi,
                "page_segmentation_mode": CELL_PAGE_SEGMENTATION_MODE,
                "cell_inset_points": CELL_INSET_POINTS,
                "cell_padding_pixels": CELL_PADDING_PIXELS,
                "trust": "letters mostly; digits NO (reads 5 as 2, can invent a digit)",
            },
        },
        "no_cell_share_limit": NO_CELL_SHARE_LIMIT,
        "max_ocr_failure_share": MAX_OCR_FAILURE_SHARE,
        "comparison": (
            "numbers (any script, thousands separators ignored, decimal points, ranges and % "
            "kept), then letters; any difference blocks safe_to_publish"
        ),
        "indexing": "row, col and table are 1-based; page is the PDF page number",
        # Quarantine fields (008d's convention). No human has compared any cell with the PDF.
        "verified": False,
        "safe_to_publish": bool(tables) and all(t["safe_to_publish"] for t in tables),
        "floor": (
            "OCR misreads 5 as 2: an OCR digit must never be taken over the text layer, and no "
            "fee may be published from this file until a human has checked it against the PDF."
        ),
        "table_count": len(tables),
        "cell_count": sum(t["cell_count"] for t in tables),
        "counts": dict(totals),
        "tables": tables,
    }


# --------------------------------------------------------------------------- PDF geometry -------


def _check_page_frame(page, number: int, pdf_path: Path) -> None:
    """Refuse a page whose coordinates pdfplumber and pdfium might not share.

    pdfplumber measures against the MediaBox by default while pdfium renders the CropBox, so a page
    with a CropBox different from its MediaBox would render at another origin and every crop would
    land on the wrong cell, with a rendered SIZE that can still look right. Rotated pages are
    refused too: we have not verified that cell coordinates rotate the same way in both libraries.
    """
    if tuple(page.cropbox) != tuple(page.mediabox):
        raise ExtractionError(
            f"{pdf_path.name} page {number}: CropBox {tuple(page.cropbox)} differs from MediaBox "
            f"{tuple(page.mediabox)}; cell crops would be offset"
        )
    if page.rotation:
        raise ExtractionError(f"{pdf_path.name} page {number}: rotated page ({page.rotation} deg)")


def read_geometry(pdf_path: Path) -> list[dict]:
    """Every table of a PDF as [{"page", "bbox", "rows": [[{"bbox", "text"}]]}], in 007b's order.

    Same calls as extract_docs.extract_pdf (`find_tables()` then `extract()`), so the Nth table of
    a page here is the Nth in 007b's record. `bbox` is (x0, top, x1, bottom) in PDF points, None
    for a grid position with no cell; `text` is pdfplumber's own reading of that cell (None
    without a cell). Rows of `extract()` and `table.rows[].cells` line up one to one.
    """
    import pdfplumber  # imported here so the HTML steps and the pure helpers do not need it

    found: list[dict] = []
    with pdfplumber.open(pdf_path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            page_tables = page.find_tables()
            if page_tables:
                _check_page_frame(page, number, pdf_path)
            for table in page_tables:
                text_rows = table.extract()
                rows = []
                for table_row, text_row in zip(table.rows, text_rows, strict=True):
                    rows.append(
                        [
                            {
                                "bbox": None if bbox is None else [round(v, 2) for v in bbox],
                                # NFC only, exactly like 007b, so this reading IS 007b's
                                # reading (the CLI checks it).
                                "text": None
                                if text is None
                                else unicodedata.normalize("NFC", text),
                            }
                            for bbox, text in zip(table_row.cells, text_row, strict=True)
                        ]
                    )
                found.append(
                    {
                        "page": number,
                        "bbox": [round(v, 1) for v in table.bbox],
                        "page_size": [page.width, page.height],
                        "rows": rows,
                    }
                )
            page.flush_cache()  # keep memory flat on the 36-page legal documents
    return found


# --------------------------------------------------------------------------- cell OCR ----------


def ocr_cell_image(png: bytes, dpi: int) -> str:
    """OCR one cell crop on its own; returns its text (may be empty for an empty cell)."""
    tsv = run_tesseract(png, dpi, psm=CELL_PAGE_SEGMENTATION_MODE)
    return normalise_text(words_to_text(parse_tsv(tsv)))


def crop_cell(page_image, bbox: list[float], scale: float, dpi: int) -> bytes:
    """PNG bytes of one cell: the page image cut at the cell's bbox, inset, on a white border."""
    from PIL import Image, ImageOps

    x0, top, x1, bottom = bbox
    inset = CELL_INSET_POINTS
    # Guard a cell thinner than twice the inset: shrink the inset, never invert the box.
    inset = min(inset, (x1 - x0) / 4, (bottom - top) / 4)
    left, upper, right, lower = (
        round(v * scale) for v in (x0 + inset, top + inset, x1 - inset, bottom - inset)
    )
    # A cell wholly outside the image is an error, not a blank cell: something is misaligned.
    if right <= 0 or lower <= 0 or left >= page_image.width or upper >= page_image.height:
        raise ValueError(f"cell box {bbox} lies outside the {page_image.size} page image")
    # Clamp to the image: PIL fills any part of a crop box outside the image with black, which
    # Tesseract would read as ink.
    left, upper = max(left, 0), max(upper, 0)
    right, lower = min(right, page_image.width), min(lower, page_image.height)
    if right <= left or lower <= upper:
        # A zero-area cell (the MRP form has some): it cannot hold anything, so its reading is
        # empty by construction. A 1x1 white pixel gives Tesseract nothing to read.
        crop = Image.new("RGB", (1, 1), "white")
    else:
        crop = page_image.crop((left, upper, right, lower)).convert("RGB")
    crop = ImageOps.expand(crop, border=CELL_PADDING_PIXELS, fill="white")
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG", dpi=(dpi, dpi))
    return buffer.getvalue()


def ocr_tables(pdf_path: Path, geometry: list[dict], dpi: int, on_table=None) -> list[list[list]]:
    """OCR every cell of every table: result[t][r][c] = text, None (no cell) or {"error": str}.

    One page is rendered at a time and released before the next (a 300-DPI page is megabytes).
    A cell that fails is recorded as failed and the run goes on, as ocr_pdf does for pages.
    """
    from PIL import Image

    results: list[list[list]] = [[] for _ in geometry]
    pdf = pdfium.PdfDocument(str(pdf_path))  # read-only
    try:
        for page_number in sorted({t["page"] for t in geometry}):
            image = Image.open(io.BytesIO(render_page(pdf, page_number - 1, dpi)))
            image.load()
            scale = dpi / 72
            for index, table in enumerate(geometry):
                if table["page"] != page_number:
                    continue
                _check_scale(image, table, scale, pdf_path)
                rows = []
                for row in table["rows"]:
                    out_row = []
                    for cell in row:
                        if cell["bbox"] is None:
                            out_row.append(None)
                            continue
                        try:
                            png = crop_cell(image, cell["bbox"], scale, dpi)
                            out_row.append(ocr_cell_image(png, dpi))
                        except Exception as exc:  # noqa: BLE001 - recorded per cell, not fatal
                            out_row.append({"error": f"{type(exc).__name__}: {exc}"[:300]})
                    rows.append(out_row)
                results[index] = rows
                if on_table:
                    on_table(table)
            image.close()
    finally:
        pdf.close()
    return results


def _check_scale(image, table: dict, scale: float, pdf_path: Path) -> None:
    """The rendered page must be the size pdfplumber measured, or every crop is in the wrong place.

    This catches a wrong DPI/scale and a page size the two libraries read differently. It compares
    SIZES only, within 3 px: it cannot see an offset origin (`_check_page_frame` covers CropBox vs
    MediaBox), and it would not catch a 90-degree rotation, which swaps both libraries' dimensions
    consistently (rotated pages are refused in `_check_page_frame` instead).
    """
    width, height = table["page_size"]
    if abs(image.width - width * scale) > 3 or abs(image.height - height * scale) > 3:
        raise RuntimeError(
            f"{pdf_path.name} page {table['page']}: rendered {image.width}x{image.height}px does "
            f"not match pdfplumber's {width}x{height}pt at scale {scale:.3f}"
        )
