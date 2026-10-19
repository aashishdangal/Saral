"""CLI: cross-check the fee tables of the OCR-routed documents; write the curator's worksheet.

    .venv\\Scripts\\python.exe -m processing.tables_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 009b. The work list is the documents 008c routed `ocr` that 007b recorded tables for
(`table_count > 0`); a routed document with no tables is skipped and says so. For each it writes
data/processed/<domain>/<run>/tables/<body_sha256>.json plus tables/index.jsonl (the same records
without the cells). No timestamps, so a second run over the same input is byte-identical.

Every cell carries two readings: the text layer (good digits, damaged letters) and OCR of the
cropped cell (good letters, unreliable digits). The records say where they DISAGREE and never pick
a winner. Nothing here is a fee: the output is a worksheet for a human with the PDF open. The
record format is documented in processing/tables.py.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from processing import tables
from processing.extract_run import (
    ROUTES_NAME,
    SIDECAR_INDEX_NAME,
    ExtractionError,
    delete_stale,
    load_json,
    previous_hashes,
    write_index,
)
from processing.ocr import OcrError, check_toolchain, ocr_dpi
from processing.run_paths import processed_root, resolve_out_dir
from processing.site_rules import tables_cross_check

_HEAVY = ("tables",)  # the index keeps the counts, not the cells
# Written when a site declines the cross-check, so "nobody looked" can never be mistaken for
# "looked and found nothing". Step 012 and any curator reads this before trusting an absence.
NOT_ATTEMPTED_NAME = "not_attempted.json"


def work_list(quality_dir: Path) -> dict[str, dict]:
    """body_sha256 -> routes.json entry, for exactly the documents routed `ocr`."""
    path = quality_dir / ROUTES_NAME
    routes = load_json(path, "run step 008c first (processing.routing_run)")
    try:
        return {sha: routes[sha] for sha in sorted(routes) if routes[sha]["route"] == "ocr"}
    except (KeyError, TypeError) as exc:
        raise ExtractionError(
            f"{path} is not in the 008c format ({exc!r}); re-run step 008c"
        ) from exc


def load_source(text_dir: Path, sha: str) -> dict:
    """The 007b facts we need: kind, stored_file, table_count and the tables themselves."""
    path = text_dir / f"{sha}.json"
    source = load_json(path, "run step 007b first (processing.extract_docs_run)")
    try:
        found = {key: source[key] for key in ("kind", "stored_file", "table_count", "tables")}
    except (KeyError, TypeError) as exc:
        raise ExtractionError(f"{path} lacks {exc}; re-run step 007b") from exc
    if found["kind"] != "pdf":
        raise ExtractionError(f"{path}: only PDFs have cell geometry here, got {found['kind']!r}")
    if not isinstance(found["tables"], list) or found["table_count"] != len(found["tables"]):
        raise ExtractionError(f"{path}: table_count does not match its tables; re-run step 007b")
    return found


def check_against_007b(geometry: list[dict], recorded: list[dict], text_path: Path) -> None:
    """The tables pdfplumber finds now must be exactly the tables 007b recorded.

    The text-layer reading of each cell is only "007b's reading" if the same tables come back.
    A different pdfplumber version (or an edited PDF) would pair cells with the wrong tables, and
    a cross-check of mismatched cells is worse than none.
    """
    if len(geometry) != len(recorded):
        raise ExtractionError(
            f"{text_path}: pdfplumber finds {len(geometry)} tables, 007b recorded "
            f"{len(recorded)}; re-run step 007b"
        )
    for number, (now, then) in enumerate(zip(geometry, recorded), start=1):
        now_rows = [[cell["text"] for cell in row] for row in now["rows"]]
        if now["page"] != then["page"] or now["bbox"] != then["bbox"] or now_rows != then["rows"]:
            raise ExtractionError(
                f"{text_path}: table {number} (page {then['page']}) differs from what pdfplumber "
                "reads now; re-run step 007b"
            )


def cross_check_document(
    sha: str, entry: dict, source: dict, run_dir: Path, text_path: Path, dpi: int, engine: str
) -> dict:
    """Geometry, cell OCR and the comparison for one document; returns its record."""
    pdf_path = run_dir / source["stored_file"]
    if not pdf_path.is_file():
        raise ExtractionError(f"document {entry['url']} is missing on disk: {pdf_path}")
    title = (entry["title_hint"] or entry["url"])[:50]
    print(f"CELLS {sha[:8]} {source['table_count']:>2} tables  {title}", flush=True)
    try:
        geometry = tables.read_geometry(pdf_path)
    except Exception as exc:  # an unreadable PDF must name itself, not just crash the run
        raise ExtractionError(f"could not read tables of {pdf_path.name}: {exc!r}") from exc
    check_against_007b(geometry, source["tables"], text_path)
    try:
        ocr_text = tables.ocr_tables(
            pdf_path,
            geometry,
            dpi,
            on_table=lambda t: print(f"  OCR'd page {t['page']} table", flush=True),
        )
    except Exception as exc:
        raise ExtractionError(f"could not OCR the cells of {pdf_path.name}: {exc!r}") from exc
    # Before building: a run where most cells failed is a broken run, not a record to keep.
    tables.check_failure_rate(ocr_text, f"{pdf_path.name}")
    return tables.build_record(
        body_sha256=sha, url=entry["url"], title_hint=entry["title_hint"], kind=source["kind"],
        reasons=entry["reasons"], dpi=dpi, engine=engine, geometry=geometry, ocr_text=ocr_text,
    )  # fmt: skip


def declined(domain: str, out_dir: Path, tables_dir: Path, work: dict[str, dict]) -> list[dict]:
    """Record that this site's cross-check was declined, and write no table records.

    The counts are taken from 007b so the note says exactly what was left undone, which is what
    makes this reversible: turning the setting back on re-runs only that work.
    """
    documents = tables_total = 0
    for sha in work:
        try:
            count = load_source(out_dir / "text", sha)["table_count"]
        except ExtractionError:
            continue
        if count:
            documents += 1
            tables_total += count
    note = {
        "attempted": False,
        "reason": "site declines the fee-table cross-check (site_rules.toml tables.cross_check)",
        "documents_with_tables": documents,
        "tables_not_cross_checked": tables_total,
        # Said out loud: the table CONTENT is not lost, only the two-reading worksheet.
        "where_the_content_is": (
            "the OCR text of these documents is in ocr/, with tables_recovered=false: their "
            "table content is present as prose, not as parsed cells"
        ),
    }
    write_index(
        tables_dir,
        NOT_ATTEMPTED_NAME,
        json.dumps(note, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    print(
        f"{domain}: fee-table cross-check DECLINED in site_rules.toml. "
        f"{tables_total} table(s) in {documents} document(s) were not cross-checked; "
        f"recorded in tables/{NOT_ATTEMPTED_NAME}. The OCR text of those documents is "
        f"unaffected and already in the corpus."
    )
    return []


def run(
    run_dir: Path, out_root: Path | None = None, raw_root_dir: Path | None = None
) -> list[dict]:
    """Cross-check every routed document that has tables; one record each, in work-list order."""
    run_dir = run_dir.resolve()
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    work = work_list(out_dir / "quality")
    tables_dir = out_dir / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    if not tables_cross_check(run_dir.parent.name):
        return declined(run_dir.parent.name, out_dir, tables_dir, work)
    previous = previous_hashes(tables_dir / SIDECAR_INDEX_NAME)
    if previous and not work:
        # A truncated routes.json parses as {} and would silently delete every record.
        raise ExtractionError(
            f"routes.json routes no document to ocr, but {len(previous)} table records exist; "
            "refusing to delete them. Re-run step 008c, or remove the tables/ folder on purpose."
        )

    # Read every 007b record first: a missing or damaged one should fail before minutes of OCR.
    sources = {sha: load_source(out_dir / "text", sha) for sha in work}
    todo = {sha: e for sha, e in work.items() if sources[sha]["table_count"] > 0}
    skipped = [sha for sha in work if sha not in todo]

    records: list[dict] = []
    if todo:
        try:
            engine, dpi = check_toolchain(), ocr_dpi()  # fail now, not on the first cell
        except OcrError as exc:
            raise ExtractionError(str(exc)) from exc
        for sha, entry in todo.items():
            record = cross_check_document(
                sha, entry, sources[sha], run_dir, out_dir / "text" / f"{sha}.json", dpi, engine
            )
            # Temp file + os.replace: a crash never leaves a half-written record.
            write_index(
                tables_dir, f"{sha}.json", json.dumps(record, ensure_ascii=False, indent=2) + "\n"
            )
            records.append(record)

    # A record for a document that no longer has tables (or is no longer routed) is stale.
    for sha in sorted(previous - set(todo)):
        print(f"deleting stale table record {sha}")
    delete_stale(tables_dir, previous, set(todo))
    index = "".join(
        json.dumps({k: v for k, v in r.items() if k not in _HEAVY}, ensure_ascii=False) + "\n"
        for r in records
    )
    write_index(tables_dir, SIDECAR_INDEX_NAME, index)
    report(records, [(sha, work[sha]) for sha in skipped])
    return records


def _title(record_or_entry: dict) -> str:
    return (record_or_entry.get("title_hint") or record_or_entry["url"])[:50]


def report(records: list[dict], skipped: list[tuple[str, dict]]) -> None:
    """The worksheet: totals per document and table, then EVERY digit disagreement in full.

    Letters-only differences are counted but not listed (there are hundreds, the text layer being
    damaged in letters); their cells are in the JSON with both readings and a status.
    """
    print(f"\n{len(records)} document(s) cross-checked, {len(skipped)} skipped (no tables)")
    for sha, entry in skipped:
        print(f"skipped {sha[:8]} {_title(entry)}: 007b recorded 0 tables")
    for r in records:
        c = r["counts"]
        # What the gate establishes is only the absence of disagreements: say exactly that.
        gate = (
            "NO DISAGREEMENTS FOUND (unverified)"
            if r["safe_to_publish"]
            else "NOT SAFE TO PUBLISH (disagreements or unchecked cells)"
        )
        print(
            f"\n{r['body_sha256'][:8]} {_title(r)}: {r['table_count']} tables, "
            f"{r['cell_count']} cells, NOT VERIFIED, {gate}\n"
            f"  agree {c['agree']}, letters differ {c['letters_differ']}, "
            f"DIGITS DISAGREE {c['digits_disagree']}, one side empty {c['one_side_empty']}, "
            f"both empty {c['both_empty']}, OCR failed {c['ocr_failed']}, no cell {c['no_cell']}"
        )
        for t in r["tables"]:
            tc = t["counts"]
            flag = "no disagreements (unverified)" if t["safe_to_publish"] else "NOT SAFE"
            print(
                f"  p{t['page']} table {t['table']} ({t['n_rows']}x{t['n_cols']}, "
                f"{t['cell_count']} cells): agree {tc['agree']}, "
                f"letters differ {tc['letters_differ']}, digits disagree {tc['digits_disagree']}, one side empty {tc['one_side_empty']}, "
                f"OCR failed {tc['ocr_failed']} -> {flag}"
            )
            if not t["structure_reliable"]:
                # Digits may agree and the position is still wrong: say so right here.
                print(
                    f"    WARNING p{t['page']} table {t['table']}: STRUCTURE UNRELIABLE, "
                    f"{t['no_cell_share']:.0%} of its {t['n_rows']}x{t['n_cols']} grid has no "
                    "cell. Its row/column numbers may NOT correspond to the printed table; find "
                    "each cell in the PDF by its content, not by position."
                )
            for cell in t["cells"]:
                if cell["status"] == tables.DIGITS_DISAGREE:
                    print(
                        f"    DIGITS p{t['page']} table {t['table']} row {cell['row']} "
                        f"col {cell['col']}: text layer {cell['text_layer']!r} "
                        f"({cell['digits_compared']['text_layer']}) vs OCR {cell['ocr']!r} "
                        f"({cell['digits_compared']['ocr']})"
                        + ("" if t["structure_reliable"] else "  [position unreliable]")
                    )
                elif cell["status"] in (tables.OCR_FAILED, tables.ONE_SIDE_EMPTY):
                    print(
                        f"    {cell['status'].upper()} p{t['page']} table {t['table']} "
                        f"row {cell['row']} col {cell['col']}: text layer "
                        f"{cell['text_layer']!r} vs OCR {cell['ocr']!r}"
                        + ("" if t["structure_reliable"] else "  [position unreliable]")
                    )
    print(
        "\nTHE FLOOR: OCR misreads 5 as 2 and can invent a digit (25,000 read as 225,000), so an\n"
        "OCR digit must never be taken over the text layer, and the text layer's letters are\n"
        "damaged. Neither reading is the answer. No fee may be published from these files until a\n"
        "human has opened the PDF at the page, row and column above and checked it. Rows and\n"
        "columns are 1-based. Any difference in digits OR letters (days vs months, free vs\n"
        "chargeable) blocks the gate. 'agree' means the two readings match, not that they are right."
    )


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    args = parser.parse_args(argv)
    started = time.monotonic()
    try:
        run(args.run_dir)
    except (ExtractionError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"\nruntime {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
