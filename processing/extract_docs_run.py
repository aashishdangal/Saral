"""CLI: extract text, tables and encoding evidence from the kept documents of one crawl run.

    .venv\\Scripts\\python.exe -m processing.extract_docs_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 007b. Reads manifest.jsonl, classification.jsonl (step 006) and the stored PDF/.docx files
(read-only). Writes data/processed/<domain>/<run>/text/<body_sha256>.json per kept document plus
text/index_documents.jsonl. No timestamps, so a second run is byte-identical (idempotent).

Why a second CLI instead of a "documents mode" in extract_run.py: the two share nothing but the
output folder. The HTML step builds a whole-run pool for chrome detection and has guards tied to
it; a document needs none of that, and the heavy PDF libraries should not be imported to extract
HTML. They share the text/ folder (step 012 reads one place) but each keeps its OWN index and
deletes only files named in its own previous index (see extract_run.previous_hashes).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from processing.classify_run import read_manifest
from processing.extract_docs import (
    NO_TEXT_LAYER,
    SUSPECT_ENCODING,
    extract_docx,
    extract_pdf,
    script_counts,
    suspect_encoding_reasons,
)
from processing.extract_run import (
    ExtractionError,
    check_no_collision,
    delete_stale,
    previous_hashes,
    read_classification,
    write_index,
)
from processing.filtering import content_kind
from processing.run_paths import processed_root, resolve_out_dir
from processing.site_rules import (
    DEFAULT_RULES_PATH,
    DocumentSettings,
    SiteConfigError,
    load_document_settings,
)

INDEX_NAME = "index_documents.jsonl"
# Kept documents we cannot read, recorded so the gap is countable instead of silent.
UNEXTRACTABLE_NAME = "unextractable.json"
# A corrupt file is a fact about that one file. A BROKEN READER fails on everything, and an
# empty corpus reporting success is worse than a stopped site -- so individual failures are
# recorded, while a failure rate this high stops the site and says why. MIN_FAILED_TO_JUDGE
# keeps a site with a handful of documents from tripping the share on one bad file.
MAX_FAILED_SHARE = 0.10
MIN_FAILED_TO_JUDGE = 5
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
# Fields that make the index heavy; the index keeps everything else (greppable, small).
_HEAVY = ("pages", "tables", "text")


def document_kind(content_type: str) -> str | None:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime == "application/pdf":
        return "pdf"
    if mime == _DOCX_MIME:
        return "docx"
    return None  # legacy .doc, spreadsheets: no reader in this step, so refuse loudly


def build_record(row: dict, cls: dict, path: Path, kind: str, settings: DocumentSettings) -> dict:
    if kind == "pdf":
        body = extract_pdf(path)
        pages = body["pages"]
        text = "\n".join(page["text"] for page in pages)  # only to count scripts; not stored
        char_count = sum(page["char_count"] for page in pages)
        flags = [NO_TEXT_LAYER] if any(NO_TEXT_LAYER in page["flags"] for page in pages) else []
        resources = body["font_resources"]
        extra = {"page_count": len(pages), "pages": pages, "font_resources": resources}
    else:
        body = extract_docx(path)
        text, resources = body["text"], None
        char_count = len(text)
        flags = [] if text.strip() else [NO_TEXT_LAYER]
        extra = {"page_count": None, "text": text}
    counts = script_counts(text)
    reasons = suspect_encoding_reasons(
        row.get("title_hint"),
        counts,
        resources,
        latin_share=settings.suspect_latin_share,
        min_letters=settings.suspect_min_letters,
        no_to_unicode_char_share=settings.suspect_no_to_unicode_char_share,
    )
    if reasons:
        flags.append(SUSPECT_ENCODING)
    return {
        "url": row["url"],
        "final_url": row.get("final_url") or row["url"],
        "title_hint": row.get("title_hint"),
        "label": cls["label"],
        "reason": cls["reason"],
        "content_type": row["content_type"],
        "stored_file": row["stored_file"],
        "body_sha256": row["body_sha256"],
        "kind": kind,
        "char_count": char_count,
        "script_counts": counts,
        "flags": flags,
        "suspect_reasons": reasons,
        # The page texts / `text` already contain the table cells (pdfplumber's extract_text, and
        # our .docx walk), and `tables` repeats them with structure. Step 012 must embed the text
        # OR the tables' rows, never both, or table content is indexed twice.
        "tables_included_in_text": True,
        **extra,
        "table_count": len(body["tables"]),
        "tables": body["tables"],
    }


def run(
    run_dir: Path,
    rules_path: Path = DEFAULT_RULES_PATH,
    out_root: Path | None = None,
    show: bool = False,
    raw_root_dir: Path | None = None,
) -> Path:
    run_dir = run_dir.resolve()
    domain = run_dir.parent.name
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    settings = load_document_settings(domain, rules_path)
    rows = read_manifest(run_dir)
    classes = read_classification(out_dir / "classification.jsonl")
    if [c["url"] for c in classes] != [r["url"] for r in rows]:
        raise ExtractionError("classification.jsonl does not match manifest.jsonl; re-run step 006")

    kept = [
        (row, cls)
        for row, cls in zip(rows, classes)
        if cls["label"] != "skip"
        and row.get("status") == 200
        and content_kind(row.get("content_type", "")) == "document"
    ]
    records: list[dict] = []
    by_sha: dict[str, dict] = {}
    unextractable: list[dict] = []
    duplicate_count = 0
    for row, cls in kept:
        kind = document_kind(row["content_type"])
        if kind is None:
            # Skipped, RECORDED, and not fatal: one .xlsx used to cost the whole site, and the
            # 218 such documents in this corpus are mostly customs monthly statistics.
            # Developer's decision, 2026-10-19.
            unextractable.append(
                {
                    "url": row["url"],
                    "content_type": row["content_type"],
                    "body_sha256": row["body_sha256"],
                    "title_hint": row.get("title_hint"),
                    "reason": "unsupported_content_type",
                }
            )
            continue
        sha = row["body_sha256"]
        if sha in by_sha:
            # One record per body, carrying every URL that served it (see extract_run).
            by_sha[sha]["duplicate_urls"] = sorted(
                {*by_sha[sha].get("duplicate_urls", []), row["url"]}
            )
            duplicate_count += 1
            continue
        path = run_dir / row["stored_file"]
        if not path.is_file():
            raise ExtractionError(f"kept document {row['url']} is missing on disk: {path}")
        try:
            record = build_record(row, cls, path, kind, settings)
        except Exception as exc:
            # The file is broken, which is a fact about the file rather than a reason to lose
            # 1,252 pages: opmcm.gov.np links a PDF the government CDN itself truncates, and a
            # HEAD request proves our copy is byte-for-byte what it serves. Recorded, never
            # silent; a broken READER trips the share check after the loop instead.
            unextractable.append(
                {
                    "url": row["url"],
                    "content_type": row["content_type"],
                    "body_sha256": row["body_sha256"],
                    "title_hint": row.get("title_hint"),
                    "reason": "extraction_failed",
                    "error": repr(exc),
                    "stored_file": row["stored_file"],
                }
            )
            continue
        by_sha[sha] = record
        records.append(record)

    # A readable type that would not read. One such file is the file's fault; one in ten is
    # ours, and stopping is the only honest answer -- a site that silently extracted nothing
    # would otherwise look exactly like a site that has nothing to extract.
    failed = [d for d in unextractable if d["reason"] == "extraction_failed"]
    readable = len(records) + len(failed)
    if len(failed) >= MIN_FAILED_TO_JUDGE and len(failed) > MAX_FAILED_SHARE * readable:
        raise ExtractionError(
            f"{len(failed)} of {readable} documents of a supported type failed to extract "
            f"({len(failed) / readable:.0%}, over the {MAX_FAILED_SHARE:.0%} ceiling). That is a "
            f"broken reader or a missing dependency, not broken files. First: "
            f"{failed[0]['url']} -- {failed[0]['error']}"
        )

    # Reconciliation: every kept document is a record, a duplicate URL folded onto one, or an
    # unreadable type. Explicit raise: `python -O` strips asserts.
    accounted = len(records) + duplicate_count + len(unextractable)
    if accounted != len(kept):
        raise ExtractionError(
            f"{len(records)} records + {duplicate_count} duplicate URLs + "
            f"{len(unextractable)} unreadable = {accounted}, for {len(kept)} kept documents"
        )

    text_dir = out_dir / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    previous = previous_hashes(text_dir / INDEX_NAME)
    check_no_collision(text_dir, INDEX_NAME, {r["body_sha256"] for r in records})
    # Write new files, delete stale ones, THEN replace the index (crash-safe; see extract_run).
    for record in records:
        body = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        (text_dir / f"{record['body_sha256']}.json").write_text(body, encoding="utf-8", newline="\n")
    index = "".join(
        json.dumps({k: v for k, v in r.items() if k not in _HEAVY}, ensure_ascii=False) + "\n"
        for r in records
    )
    delete_stale(text_dir, previous, {r["body_sha256"] for r in records})
    write_index(text_dir, INDEX_NAME, index)
    # Always written, empty included, so "no gap" and "never measured" cannot be confused.
    write_index(
        text_dir,
        UNEXTRACTABLE_NAME,
        json.dumps(
            {"count": len(unextractable), "documents": unextractable},
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )

    report(records, show, unextractable)
    return text_dir / INDEX_NAME


def report(records: list[dict], show: bool, unextractable: list[dict] | None = None) -> None:
    print(f"{len(records)} kept documents extracted")
    for item in unextractable or []:
        why = (
            f"unreadable type {item['content_type']}"
            if item["reason"] == "unsupported_content_type"
            else f"file will not parse: {item.get('error', '')[:60]}"
        )
        print(f"  SKIPPED ({why}): {item['url'][:88]}")
    if unextractable:
        print(
            f"{len(unextractable)} kept document(s) could not be read and are NOT in the "
            f"corpus; every one is listed in text/{UNEXTRACTABLE_NAME}."
        )
    for r in records:
        pages_empty = sum(NO_TEXT_LAYER in p["flags"] for p in r.get("pages", []))
        title = (r["title_hint"] or r["url"])[:48]
        print(
            f"{r['char_count']:>7} chars  {r['page_count'] or '-'!s:>3} pages  "
            f"{r['table_count']:>3} tables  {r['kind']:<4} {','.join(r['flags']) or '-':<28} {title}"
        )
        if pages_empty:
            print(f"        pages without text layer: {pages_empty}")
        if r["suspect_reasons"]:
            print(f"        suspect: {', '.join(r['suspect_reasons'])}")
        resources = r.get("font_resources") or {}
        lost = resources.get("devanagari_chars_without_to_unicode", 0)
        total = resources.get("devanagari_chars", 0)
        if lost > 0 and SUSPECT_ENCODING not in r["flags"]:
            # The floor of the heuristic, stated loudly: NOT flagged does not mean clean.
            print(f"        partial map loss {lost / total:.1%} ({lost}/{total} Devanagari chars), not flagged")
        if show:
            sample = (r["pages"][0]["text"] if r["kind"] == "pdf" and r["pages"] else r.get("text", ""))
            print(f"        first 300 chars: {sample[:300]!r}")
            fonts = {f for p in r.get("pages", []) for f in p["fonts"]}
            print(f"        fonts: {sorted(fonts)}")
    no_text_pages = sum(NO_TEXT_LAYER in p["flags"] for r in records for p in r.get("pages", []))
    print(f"pages without a text layer across the PDFs: {no_text_pages}")
    print(
        "NOTE: no suspect_encoding flag means 'no evidence found', NOT 'verified clean'. Damage "
        "below ~8% of Devanagari characters, and wrong /ToUnicode maps, are invisible to the signals."
    )


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH)
    parser.add_argument("--show", action="store_true", help="print each document's first 300 characters and fonts")
    args = parser.parse_args(argv)
    try:
        run(args.run_dir, args.rules, show=args.show)
    except FileNotFoundError as exc:
        print(
            f"ERROR: {exc.filename} not found. Run step 006 first:\n"
            f"  .venv\\Scripts\\python.exe -m processing.classify_run {args.run_dir}",
            file=sys.stderr,
        )
        sys.exit(1)
    except (ExtractionError, SiteConfigError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
