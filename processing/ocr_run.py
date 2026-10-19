"""CLI: OCR the documents that step 008c routed to `ocr`, and write repaired-text records.

    .venv\\Scripts\\python.exe -m processing.ocr_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 009. The work list is quality/routes.json (008c), never re-derived here. For each document
routed `ocr` it writes data/processed/<domain>/<run>/ocr/<body_sha256>.json (the record format is
documented in processing/ocr.py:build_record) plus ocr/index.jsonl (the same records without the
page texts). No timestamps, so a second run over the same input is byte-identical.

Resumable: a document whose record is complete and was made with the same engine/DPI/languages is
skipped unless --force. Each record is written the moment its document finishes, so a crash loses
at most the document in progress.

Remember (details in processing/ocr.py): OCR does NOT recover tables, it makes real errors even at
high confidence, and its text must be preferred over the damaged text layer when chunking.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from processing.extract_run import (
    ROUTES_NAME,
    SIDECAR_INDEX_NAME,
    ExtractionError,
    delete_stale,
    load_json,
    previous_hashes,
    write_index,
)
from processing.ocr import (
    OcrError,
    build_record,
    check_toolchain,
    ocr_dpi,
    ocr_pdf,
    record_is_current,
)
from processing.run_paths import processed_root, resolve_out_dir

_HEAVY = ("pages",)  # the index keeps everything except the page texts


def work_list(quality_dir: Path) -> dict[str, dict]:
    """body_sha256 -> routes.json entry, for exactly the documents routed `ocr`, sorted by hash."""
    path = quality_dir / ROUTES_NAME
    routes = load_json(path, "run step 008c first (processing.routing_run)")
    try:
        return {sha: routes[sha] for sha in sorted(routes) if routes[sha]["route"] == "ocr"}
    except (KeyError, TypeError) as exc:
        raise ExtractionError(
            f"{path} is not in the 008c format ({exc!r}); re-run step 008c"
        ) from exc


def load_source(text_dir: Path, sha: str) -> dict:
    """The 007b facts we need about one document: kind, stored_file, page_count."""
    path = text_dir / f"{sha}.json"
    source = load_json(path, "run step 007b first (processing.extract_docs_run)")
    try:
        found = {key: source[key] for key in ("kind", "stored_file", "page_count")}
    except (KeyError, TypeError) as exc:
        raise ExtractionError(f"{path} lacks {exc}; re-run step 007b") from exc
    if found["kind"] != "pdf":
        raise ExtractionError(f"{path}: only PDFs can be OCR'd here, got kind={found['kind']!r}")
    return found


def ocr_document(sha: str, entry: dict, source: dict, run_dir: Path, dpi: int, engine: str) -> dict:
    """OCR one routed document and return its record (written by the caller)."""
    pdf_path = run_dir / source["stored_file"]
    if not pdf_path.is_file():
        raise ExtractionError(f"document {entry['url']} is missing on disk: {pdf_path}")
    title = (entry["title_hint"] or entry["url"])[:50]
    print(f"OCR {sha[:8]} {source['page_count']:>3} pp  {title}", flush=True)
    try:
        pages = ocr_pdf(pdf_path, dpi)
    except Exception as exc:  # an unreadable PDF must name itself, not just crash the run
        raise ExtractionError(f"could not open {pdf_path.name} for OCR: {exc!r}") from exc
    # A recorded 0 means pdfminer could not walk the page tree -- not that the file is empty.
    # pdfium just rendered it, which settles the question, so the rendered count wins and the
    # disagreement is printed rather than fatal. donidcr.gov.np serves such a PDF: 643 KB, two
    # real pages, and `len(pdfplumber.open(f).pages) == 0`. Refusing it would mean the only
    # reader able to read the file never runs, on a document routed here for that exact reason.
    if source["page_count"] == 0 and pages:
        print(
            f"  NOTE {pdf_path.name}: 007b recorded 0 pages (pdfminer could not read it); "
            f"{len(pages)} rendered and OCR'd instead",
            flush=True,
        )
    elif len(pages) != source["page_count"]:
        # Two readers disagreeing on a NON-zero count is a real inconsistency: stop.
        raise ExtractionError(
            f"{pdf_path.name}: {len(pages)} pages rendered, 007b recorded {source['page_count']}"
        )
    return build_record(
        body_sha256=sha, url=entry["url"], title_hint=entry["title_hint"], kind=source["kind"],
        reasons=entry["reasons"], pages=pages, engine=engine, dpi=dpi,
    )  # fmt: skip


def refreshed(old: dict, entry: dict, engine: str, dpi: int) -> dict:
    """A finished record, rebuilt from its own stored pages with today's routes.json facts.

    No OCR happens. It keeps `url`, `title_hint` and `routed_because` from going stale when
    routes.json changes, and it brings a record written by an earlier build of this step up to
    the current field set. The page texts are never touched.
    """
    return build_record(
        body_sha256=old["body_sha256"], url=entry["url"], title_hint=entry["title_hint"],
        kind=old["kind"], reasons=entry["reasons"], pages=old["pages"], engine=engine, dpi=dpi,
    )  # fmt: skip


def existing_record(path: Path) -> object:
    """The record already on disk, or None. A damaged file just means 'redo this document'."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run(
    run_dir: Path,
    out_root: Path | None = None,
    force: bool = False,
    raw_root_dir: Path | None = None,
) -> list[dict]:
    """OCR what is not done yet; return one record per routed document, in work-list order."""
    run_dir = run_dir.resolve()
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    work = work_list(out_dir / "quality")
    ocr_dir = out_dir / "ocr"
    ocr_dir.mkdir(parents=True, exist_ok=True)
    previous = previous_hashes(ocr_dir / SIDECAR_INDEX_NAME)
    if previous and not work:
        # A truncated or emptied routes.json parses as {} and would make every finished record look
        # stale. Minutes of OCR per document are not worth risking on a damaged input file.
        raise ExtractionError(
            f"routes.json routes no document to ocr, but {len(previous)} OCR records exist; "
            "refusing to delete them. Re-run step 008c, or remove the ocr/ folder on purpose."
        )

    try:
        engine, dpi = check_toolchain(), ocr_dpi()  # fail now, not on page 1 of every document
    except OcrError as exc:
        raise ExtractionError(str(exc)) from exc

    records: list[dict] = []
    skipped: set[str] = set()
    for sha, entry in work.items():
        path = ocr_dir / f"{sha}.json"
        old = existing_record(path)
        source = load_source(out_dir / "text", sha)
        if not force and record_is_current(
            old, body_sha256=sha, page_count=source["page_count"], engine=engine, dpi=dpi
        ):
            record = refreshed(old, entry, engine, dpi)
            if record != old:  # only touch the file when something really changed
                write_index(
                    ocr_dir, path.name, json.dumps(record, ensure_ascii=False, indent=2) + "\n"
                )
            records.append(record)
            skipped.add(sha)
            continue
        record = ocr_document(sha, entry, source, run_dir, dpi, engine)
        # Temp file + os.replace: a crash mid-write never leaves a half-written record that the
        # resume test could mistake for a finished one.
        write_index(ocr_dir, path.name, json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        records.append(record)

    # Records of documents that are no longer routed `ocr` would otherwise shadow the real text.
    # Say what is deleted: a record is minutes of OCR and the deletion should never be silent.
    for sha in sorted(previous - set(work)):
        old = existing_record(ocr_dir / f"{sha}.json")
        title = (old or {}).get("title_hint") if isinstance(old, dict) else None
        print(f"deleting stale OCR record {sha} {title or '(no title)'}")
    delete_stale(ocr_dir, previous, set(work))
    # KNOWN GAP (not fixed here): the index is written only at the end of the run. A crash leaves
    # record files that no index names ("orphans"). An orphan is invisible to delete_stale yet still
    # says supersedes_text_layer=true, so it can outlive a routing change. The next run that OCRs
    # the same document overwrites it; one that no longer routes it leaves it behind.
    index = "".join(
        json.dumps({k: v for k, v in r.items() if k not in _HEAVY}, ensure_ascii=False) + "\n"
        for r in records
    )
    write_index(ocr_dir, SIDECAR_INDEX_NAME, index)
    report(records, skipped)
    return records


def report(records: list[dict], skipped: set[str]) -> None:
    pages = sum(r["page_count"] for r in records)
    print(
        f"\n{len(records)} documents, {pages} pages ({len(skipped)} documents already done, skipped)"
    )
    print(f"{'status':<10}{'pages':>6}{'mean conf':>11}{'low<60':>9}{'chars':>9}  document")
    for r in sorted(records, key=lambda r: r["title_hint"] or r["url"]):
        ok = r["page_count"] - len(r["failed_pages"])
        status = (
            "skipped" if r["body_sha256"] in skipped else "ocr" if r["complete"] else "INCOMPLETE"
        )
        mean = f"{r['mean_confidence']:.1f}" if r["mean_confidence"] is not None else "-"
        low = f"{r['low_confidence_share']:.1%}" if r["low_confidence_share"] is not None else "-"
        print(
            f"{status:<10}{ok:>3}/{r['page_count']:<2}{mean:>11}{low:>9}{r['char_count']:>9}  "
            f"{r['body_sha256'][:8]} {(r['title_hint'] or r['url'])[:40]}"
        )
        for page in r["pages"]:
            if page["status"] == "failed":
                print(f"          FAILED page {page['page']}: {page['error']}")
        if r["empty_pages"]:
            # Not a failure (blank pages exist) but a text-heavy page here means OCR found nothing.
            print(f"          EMPTY pages (OCR'd to no words): {r['empty_pages']}")
    failed = [r for r in records if not r["complete"]]
    if failed:
        print(
            f"\n{len(failed)} document(s) INCOMPLETE; re-run to retry them (finished ones are skipped)."
        )
    print(
        "\nCAVEATS (read before trusting this text):\n"
        "  * TABLES ARE NOT RECOVERED. OCR flattens tables into prose, so the columns of a fee\n"
        "    table are lost. Records say tables_recovered=false (reason ocr_flattens_tables).\n"
        "    Check every fee against the source.\n"
        "  * OCR is best effort. It inserts noise and misreads, and a high confidence is Tesseract's\n"
        "    own opinion, not a guarantee of correctness.\n"
        "  * This text REPLACES the damaged text layer: the chunker must prefer an OCR record for\n"
        "    its body_sha256, or the repaired document stays quarantined."
    )


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    parser.add_argument(
        "--force", action="store_true", help="redo documents that are already OCR'd"
    )
    args = parser.parse_args(argv)
    try:
        records = run(args.run_dir, force=args.force)
    except (ExtractionError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    if any(not r["complete"] for r in records):
        sys.exit(1)  # records were written, but the text is incomplete: do not look like success


if __name__ == "__main__":
    main()
