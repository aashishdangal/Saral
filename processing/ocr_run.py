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
import hashlib
import json
import re
import sys
import time
import tomllib
from pathlib import Path

from crawler.pipelines import raw_root
from processing import ocr_gate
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


def ocr_document(
    sha: str, entry: dict, source: dict, run_dir: Path, dpi: int, engine: str,
    work_list_info: dict | None = None,
) -> dict:  # fmt: skip
    """OCR one routed document and return its record (written by the caller).

    `work_list_info` is only given in reviewed mode (017d-1): it adds the readability gate and the
    verdict-file provenance to the record. Without it the record is exactly step 009's.
    """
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
    pages, extra = gated(pages, work_list_info)
    return build_record(
        body_sha256=sha, url=entry["url"], title_hint=entry["title_hint"], kind=source["kind"],
        reasons=entry["reasons"], pages=pages, engine=engine, dpi=dpi, extra=extra,
    )  # fmt: skip


def gate_pages(pages: list[dict]) -> list[dict]:
    """Copies of `pages`, each with a fresh `gate` verdict. Pure: no OCR, nothing mutated.

    The page's stored `mean_confidence` is the gate's fourth measure (017d-2); a page that has none
    is simply not judged on it.
    """
    return [
        {
            **p,
            "gate": ocr_gate.judge_page(
                p["text"], status=p["status"], mean_confidence=p.get("mean_confidence")
            ),
        }
        for p in pages
    ]


def gate_fields(judged: list[dict], *, regated: bool) -> dict:
    """The record fields that hold the gate's outcome (everything a re-gate may rewrite)."""
    return {
        "gate_summary": ocr_gate.summarise(judged),
        # The numbers the verdicts were made with, so a record explains its own `fail`s.
        "gate_thresholds": {
            "empty_below_chars": ocr_gate.EMPTY_BELOW_CHARS,
            "min_letter_share": ocr_gate.MIN_LETTER_SHARE,
            "min_mean_confidence": ocr_gate.MIN_MEAN_CONFIDENCE,
            "damage_share": ocr_gate.DAMAGE_THRESHOLD,
            "min_damage_words_page": ocr_gate.MIN_DAMAGE_WORDS_PAGE,
            "min_preeti_judged_lines": ocr_gate.MIN_PREETI_JUDGED_LINES,
        },
        # Provenance: True = judged again from the STORED page text and confidence, with no OCR run.
        "gate_provenance": {"regated_from_stored_text": regated},
    }


def gated(
    pages: list[dict], work_list_info: dict | None, *, regated: bool = False
) -> tuple[list[dict], dict | None]:
    """Judge every page (reviewed mode only); return (pages with a `gate` key, record extras).

    Pages are copied, never mutated, so re-gating stored pages on resume is repeatable.
    """
    if work_list_info is None:
        return pages, None
    judged = gate_pages(pages)
    return judged, {"work_list": work_list_info, **gate_fields(judged, regated=regated)}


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


def _is_reviewed_record(path: Path) -> bool:
    """True if this OCR record was made from the developer-approved verdict file (017d-1)."""
    old = existing_record(path)
    return isinstance(old, dict) and (old.get("work_list") or {}).get("source") == REVIEWED_NAME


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
        # Reviewed-mode records are never deleted by this mode (see kept_reviewed below), so they
        # do not count as "at risk": a folder holding only those is not a damaged-input signal.
        at_risk = [sha for sha in previous if not _is_reviewed_record(ocr_dir / f"{sha}.json")]
        if at_risk:
            raise ExtractionError(
                f"routes.json routes no document to ocr, but {len(at_risk)} OCR records from "
                "008c-mode runs exist; refusing to delete them. Re-run step 008c, or remove the "
                "ocr/ folder on purpose. (Records made by --reviewed are not counted: they are kept.)"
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
    # Records made from the developer-approved verdict file (017d-1) are not "routed ocr" by 008c,
    # so without this they would look stale and be deleted right after the 30-minute run made them.
    kept_reviewed: dict[str, dict] = {}
    for sha in sorted(previous - set(work)):
        old = existing_record(ocr_dir / f"{sha}.json")
        if _is_reviewed_record(ocr_dir / f"{sha}.json"):
            kept_reviewed[sha] = old
            continue
        title = (old or {}).get("title_hint") if isinstance(old, dict) else None
        print(f"deleting stale OCR record {sha} {title or '(no title)'}")
    delete_stale(ocr_dir, previous, set(work) | set(kept_reviewed))
    records = records + list(kept_reviewed.values())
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


# --------------------------------------------------------------------------- reviewed mode -----
# Step 017d-1. The work list is the developer-approved triage file, not 008c's routes.json:
# the documents whose verdict is "ocr" (the ones selection rules 3 and 4 drop from the index).

REVIEWED_NAME = "ocr_triage_reviewed.toml"
REVIEWED_PATH = Path(__file__).resolve().parent / REVIEWED_NAME
_REVIEWED_VERDICTS = frozenset({"ocr", "skip"})
_REVIEWED_KEYS = frozenset({"url", "content_hash", "title", "pages", "rule", "verdict", "reason"})
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def load_reviewed(path: Path) -> tuple[str, list[dict]]:
    """(sha256 of the file, every entry), strictly validated. Any doubt is an error.

    Strict because this file is a human decision: a typo in "verdict" that silently meant
    "skip" would drop a document from OCR without anyone noticing.
    """
    try:
        raw_bytes = path.read_bytes()
        data = tomllib.loads(raw_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ExtractionError(f"cannot read verdict file {path} ({type(exc).__name__})") from exc
    entries = data.get("document")
    if not isinstance(entries, list) or not entries:
        raise ExtractionError(f"{path.name}: no [[document]] entries")
    seen: set[tuple[str, str]] = set()
    for number, entry in enumerate(entries, 1):
        where = f"{path.name} entry {number}"
        missing, unknown = _REVIEWED_KEYS - entry.keys(), entry.keys() - _REVIEWED_KEYS
        if missing or unknown:
            raise ExtractionError(
                f"{where}: missing keys {sorted(missing)}, unknown keys {sorted(unknown)}"
            )
        if entry["verdict"] not in _REVIEWED_VERDICTS:
            raise ExtractionError(f"{where}: unknown verdict {entry['verdict']!r}")
        if not isinstance(entry["url"], str) or not entry["url"]:
            raise ExtractionError(f"{where}: url must be a non-empty string")
        if not isinstance(entry["content_hash"], str) or not _SHA_RE.match(entry["content_hash"]):
            raise ExtractionError(f"{where}: content_hash must be 64 lowercase hex characters")
        key = (entry["url"], entry["content_hash"])
        if key in seen:
            raise ExtractionError(f"{where}: duplicate (url, content_hash)")
        seen.add(key)
    return hashlib.sha256(raw_bytes).hexdigest(), entries


def reviewed_work_list(verdicts_path: Path, processed: Path, raw: Path) -> list[dict]:
    """Resolve each approved "ocr" entry to its processed run and raw PDF, as step 009 does.

    009 found a document through the 007b record `text/<body_sha256>.json`, which names the stored
    file next to the crawl. The same hash can exist under several sites, so the URL picks the
    right one. Everything is resolved BEFORE any OCR starts: a missing file must not be discovered
    20 minutes in.
    """
    file_sha, entries = load_reviewed(verdicts_path)
    items = []
    for entry in (e for e in entries if e["verdict"] == "ocr"):
        sha = entry["content_hash"]
        matches = []
        for text_path in sorted(Path(processed).glob(f"*/*/text/{sha}.json")):
            record = load_json(text_path, "run step 007b first")
            if record.get("url") == entry["url"]:
                matches.append((text_path.parent.parent, record))
        if len(matches) != 1:
            raise ExtractionError(
                f"{verdicts_path.name}: {entry['url'][:80]} ({sha[:8]}) matches {len(matches)} "
                "007b text records; expected exactly 1"
            )
        out_dir, record = matches[0]
        source = load_source(out_dir / "text", sha)
        run_dir = Path(raw) / out_dir.parent.name / out_dir.name
        if not (run_dir / source["stored_file"]).is_file():
            raise ExtractionError(
                f"{verdicts_path.name}: raw file for {sha[:8]} not found: "
                f"{run_dir / source['stored_file']}"
            )
        items.append(
            {
                "sha": sha, "out_dir": out_dir, "run_dir": run_dir, "source": source,
                "entry": {
                    "url": entry["url"],
                    "title_hint": record.get("title_hint") or entry["title"] or None,
                    "reasons": [f"ocr_triage_{entry['rule']}"],
                },
                # Provenance: which approved file (by hash) put this document on the list.
                "work_list": {
                    "source": REVIEWED_NAME, "sha256": file_sha, "verdict": "ocr",
                    "content_hash": sha, "rule": entry["rule"],
                },
            }
        )  # fmt: skip
    return items


def run_reviewed(
    verdicts_path: Path | None = None,
    out_root: Path | None = None,
    force: bool = False,
    raw_root_dir: Path | None = None,
) -> list[dict]:
    """OCR the approved documents that are not done yet. Nothing is ever deleted in this mode."""
    items = reviewed_work_list(
        verdicts_path or REVIEWED_PATH, out_root or processed_root(), raw_root_dir or raw_root()
    )
    try:
        engine, dpi = check_toolchain(), ocr_dpi()
    except OcrError as exc:
        raise ExtractionError(str(exc)) from exc

    records, skipped, touched = [], set(), {}
    started = time.monotonic()
    for item in items:
        sha, out_dir = item["sha"], item["out_dir"]
        ocr_dir = out_dir / "ocr"
        ocr_dir.mkdir(parents=True, exist_ok=True)
        path = ocr_dir / f"{sha}.json"
        old = existing_record(path)
        if not force and record_is_current(
            old, body_sha256=sha, page_count=item["source"]["page_count"], engine=engine, dpi=dpi
        ):
            # No OCR: re-judge the stored pages and re-stamp the provenance (the verdict file or
            # the gate thresholds may have changed since the text was read).
            pages, extra = gated(old["pages"], item["work_list"])
            # Provenance must be stable across repeat runs (a second run must not rewrite the file),
            # so "re-gated" is recorded only when this pass really changed a verdict.
            if [p["gate"] for p in pages] != [p.get("gate") for p in old["pages"]]:
                extra["gate_provenance"] = {"regated_from_stored_text": True}
            elif "gate_provenance" in old:
                extra["gate_provenance"] = old["gate_provenance"]
            record = build_record(
                body_sha256=sha, url=item["entry"]["url"], title_hint=item["entry"]["title_hint"],
                kind=old["kind"], reasons=item["entry"]["reasons"], pages=pages, engine=engine,
                dpi=dpi, extra=extra,
            )  # fmt: skip
            if record != old:
                write_index(
                    ocr_dir, path.name, json.dumps(record, ensure_ascii=False, indent=2) + "\n"
                )
            skipped.add(sha)
        else:
            t0 = time.monotonic()
            record = ocr_document(
                sha, item["entry"], item["source"], item["run_dir"], dpi, engine, item["work_list"]
            )
            write_index(ocr_dir, path.name, json.dumps(record, ensure_ascii=False, indent=2) + "\n")
            g = record["gate_summary"]
            print(
                f"  done {sha[:8]} in {time.monotonic() - t0:.0f}s: "
                f"pass {g['pass']} fail {g['fail']} empty {g['empty']}",
                flush=True,
            )
        records.append(record)
        touched.setdefault(out_dir, []).append(record)

    merge_into_index(touched)
    print(
        f"\n{len(records)} documents ({len(skipped)} already done, skipped), "
        f"{time.monotonic() - started:.0f}s total"
    )
    report_gate(records)
    return records


def merge_into_index(touched: dict[Path, list[dict]]) -> None:
    """The sidecar index is shared with 008c-mode records: merge by hash, never replace."""
    for out_dir, new in touched.items():
        index_path = out_dir / "ocr" / SIDECAR_INDEX_NAME
        merged: dict[str, dict] = {}
        if index_path.is_file():
            for line in index_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        row = json.loads(line)
                        merged[row["body_sha256"]] = row
                    except (ValueError, KeyError, TypeError) as exc:
                        raise ExtractionError(f"damaged line in {index_path}") from exc
        for record in new:
            merged[record["body_sha256"]] = {k: v for k, v in record.items() if k not in _HEAVY}
        write_index(
            out_dir / "ocr",
            SIDECAR_INDEX_NAME,
            "".join(json.dumps(merged[k], ensure_ascii=False) + "\n" for k in sorted(merged)),
        )


def regate_record(old: dict) -> dict:
    """The same record with only its gate fields re-judged from the STORED text and confidence.

    Nothing else changes: not one page text, not the OCR settings, not the verdict provenance. Used
    when the gate gains a measure (017d-2 added Tesseract's confidence) so 30 minutes of OCR are not
    repeated to apply a new judgement to text we already hold.
    """
    judged = gate_pages(old["pages"])
    return {**old, "pages": judged, **gate_fields(judged, regated=True)}


def regate_reviewed(
    verdicts_path: Path | None = None,
    out_root: Path | None = None,
    raw_root_dir: Path | None = None,
) -> list[tuple[dict, dict]]:
    """Re-gate every approved record on disk, atomically; return (old, new) pairs.

    A record that is missing is an error (this mode never OCRs). An unchanged record is not
    rewritten. Each file goes through write_index (temp file + os.replace).
    """
    items = reviewed_work_list(
        verdicts_path or REVIEWED_PATH, out_root or processed_root(), raw_root_dir or raw_root()
    )
    pairs, touched = [], {}
    for item in items:
        ocr_dir = item["out_dir"] / "ocr"
        path = ocr_dir / f"{item['sha']}.json"
        old = existing_record(path)
        if not isinstance(old, dict) or (old.get("work_list") or {}).get("source") != REVIEWED_NAME:
            raise ExtractionError(f"no reviewed OCR record at {path}; run --reviewed first")
        new = regate_record(old)
        if new != old:
            write_index(ocr_dir, path.name, json.dumps(new, ensure_ascii=False, indent=2) + "\n")
        pairs.append((old, new))
        touched.setdefault(item["out_dir"], []).append(new)
    merge_into_index(touched)
    return pairs


def report_gate(records: list[dict]) -> None:
    print(f"{'pages':>6}{'pass':>6}{'fail':>6}{'empty':>6}  document")
    totals = [0, 0, 0, 0]
    for r in records:
        g = r["gate_summary"]
        row = [r["page_count"], g["pass"], g["fail"], g["empty"]]
        totals = [a + b for a, b in zip(totals, row, strict=True)]
        title = (r["title_hint"] or r["url"])[:50]
        print(f"{row[0]:>6}{row[1]:>6}{row[2]:>6}{row[3]:>6}  {r['body_sha256'][:8]} {title}")
        if not r["complete"]:
            print(f"          INCOMPLETE: failed OCR pages {r['failed_pages']}")
    print(f"{totals[0]:>6}{totals[1]:>6}{totals[2]:>6}{totals[3]:>6}  TOTAL")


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
    parser.add_argument(
        "run_dir", type=Path, nargs="?", help="e.g. data/raw/<domain>/<run> (008c-routes mode)"
    )
    parser.add_argument(
        "--reviewed",
        action="store_true",
        help="work list = the approved 'ocr' verdicts in processing/ocr_triage_reviewed.toml",
    )
    parser.add_argument(
        "--force", action="store_true", help="redo documents that are already OCR'd"
    )
    parser.add_argument(
        "--regate",
        action="store_true",
        help="re-judge the reviewed records' pages from their stored text (no OCR) and rewrite "
        "only the gate fields",
    )
    args = parser.parse_args(argv)
    if args.regate:
        try:
            pairs = regate_reviewed()
        except (ExtractionError, FileNotFoundError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(1)
        report_gate([new for _, new in pairs])
        return
    if args.reviewed == (args.run_dir is not None):
        parser.error("give either a run_dir (008c mode) or --reviewed, not both or neither")
    try:
        if args.reviewed:
            records = run_reviewed(force=args.force)
        else:
            records = run(args.run_dir, force=args.force)
    except (ExtractionError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    if any(not r["complete"] for r in records):
        sys.exit(1)  # records were written, but the text is incomplete: do not look like success


if __name__ == "__main__":
    main()
