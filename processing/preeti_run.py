"""CLI: convert the documents that step 008c routed to `preeti_convert` into Unicode records.

    .venv\\Scripts\\python.exe -m processing.preeti_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 008d. The work list is quality/routes.json (008c). For each document routed `preeti_convert`
it writes data/processed/<domain>/<run>/preeti/<body_sha256>.json plus preeti/index.jsonl (the
same records without the page texts). The record format is in processing/preeti_apply.py.
No timestamps and no resume logic: the step is fast, and a re-run is byte-identical.

The text is CONVERTED, NOT VERIFIED. The report ends with the lists a human must check.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from processing.classify_run import processed_root
from processing.extract_run import (
    ROUTES_NAME,
    SIDECAR_INDEX_NAME,
    ExtractionError,
    delete_stale,
    load_json,
    previous_hashes,
    write_index,
)
from processing.preeti_apply import build_record, reviewable_skipped_lines

_HEAVY = ("pages",)  # the index keeps everything except the page texts


def work_list(quality_dir: Path) -> dict[str, dict]:
    """body_sha256 -> routes.json entry, for exactly the documents routed `preeti_convert`."""
    path = quality_dir / ROUTES_NAME
    routes = load_json(path, "run step 008c first (processing.routing_run)")
    try:
        return {
            sha: routes[sha] for sha in sorted(routes) if routes[sha]["route"] == "preeti_convert"
        }
    except (KeyError, TypeError) as exc:
        raise ExtractionError(
            f"{path} is not in the 008c format ({exc!r}); re-run step 008c"
        ) from exc


def load_pages(text_dir: Path, sha: str) -> tuple[str, list[dict]]:
    """(kind, pages) from the 007b record: the ORIGINAL extraction, never our own output."""
    path = text_dir / f"{sha}.json"
    source = load_json(path, "run step 007b first (processing.extract_docs_run)")
    try:
        pages = [
            {"page": p["page"], "text": p["text"], "fonts": p.get("fonts")} for p in source["pages"]
        ]
        return source["kind"], pages
    except (KeyError, TypeError) as exc:
        raise ExtractionError(f"{path} lacks {exc}; re-run step 007b") from exc


def run(run_dir: Path, out_root: Path | None = None) -> list[dict]:
    """Convert every routed document; return one record per document, in work-list order."""
    run_dir = run_dir.resolve()
    out_dir = ((out_root or processed_root()) / run_dir.parent.name / run_dir.name).resolve()
    if out_dir == run_dir or run_dir in out_dir.parents:
        raise ExtractionError(f"refusing to write inside the raw run directory: {out_dir}")
    work = work_list(out_dir / "quality")
    preeti_dir = out_dir / "preeti"
    preeti_dir.mkdir(parents=True, exist_ok=True)
    previous = previous_hashes(preeti_dir / SIDECAR_INDEX_NAME)
    if previous and not work:
        # A truncated routes.json parses as {} and would silently delete every converted record.
        raise ExtractionError(
            f"routes.json routes no document to preeti_convert, but {len(previous)} records exist; "
            "refusing to delete them. Re-run step 008c, or remove the preeti/ folder on purpose."
        )

    records = []
    for sha, entry in work.items():
        kind, pages = load_pages(out_dir / "text", sha)
        record = build_record(
            body_sha256=sha, url=entry["url"], title_hint=entry["title_hint"], kind=kind,
            reasons=entry["reasons"], source_pages=pages,
        )  # fmt: skip
        write_index(
            preeti_dir, f"{sha}.json", json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        )
        records.append(record)

    delete_stale(preeti_dir, previous, set(work))
    index = "".join(
        json.dumps({k: v for k, v in r.items() if k not in _HEAVY}, ensure_ascii=False) + "\n"
        for r in records
    )
    write_index(preeti_dir, SIDECAR_INDEX_NAME, index)
    report(records)
    return records


def report(records: list[dict]) -> None:
    print(f"\n{len(records)} document(s) routed preeti_convert")
    for r in records:
        converted = sum(p["converted"] for p in r["pages"])
        gate = "SAFE TO CHUNK" if r["safe_to_chunk"] else "QUARANTINED (safe_to_chunk=false)"
        state = "converted" if r["complete"] else "INCOMPLETE"
        print(
            f"\n{state}, NOT VERIFIED, {gate}: "
            f"{r['body_sha256'][:8]} {(r['title_hint'] or r['url'])[:50]}\n"
            f"  pages: {converted} converted, {len(r['empty_pages'])} empty {r['empty_pages']}, "
            f"{len(r['failed_pages'])} refused by the gates {r['failed_pages']}; "
            f"{r['char_count']} characters"
        )
        check = r["damage_check"]
        print(
            f"  008b damage check: {check['severity']} (clean = no evidence found, not 'correct') "
            f"{check['reasons']} {check['known_bad_forms_found']}; misplaced matras: at least "
            f"{check['misplaced_matra_words']} word(s), e.g. {check['misplaced_matra_examples'][:6]}"
        )
        print(
            f"  008e source repair: {r['repairs_applied']} transposed glyph(s) repaired; "
            f"{r['illegal_signs_remaining']} provably illegal vowel sign(s) remain (not fixable "
            "by a safe one-glyph move)"
        )
        print(
            f"  skipped lines to review (1-character footers excluded): {r['skipped_line_count']}"
        )
        # Per page, so a reviewer knows which page of the PDF to open.
        for p in r["pages"]:
            lines = [(line["line"], line["text"]) for line in reviewable_skipped_lines(p)]
            print(
                f"  REVIEW p{p['page']}: repaired {p['repairs_applied']}, "
                f"illegal signs left {p['illegal_signs_remaining']}, unmapped {p['unmapped'] or 'none'}  "
                f"ambiguous digits {p['ambiguous_digit_tokens'] or 'none'}  "
                f"skipped lines {lines or 'none'}"
            )
    print(
        "\nIn Preeti the key 5 is छ, so a bare '5' is either a number or a letter and only a\n"
        "human with the PDF can tell. A skipped line is raw Preeti left unconverted inside a\n"
        "converted page. Misplaced matras (such as 'नपे ाल') are valid Devanagari, so 'unmapped'\n"
        "cannot flag them (step 008e repairs only the provably illegal ones). This text is CONVERTED, NOT VERIFIED: check fees, dates and clause\n"
        "numbers against the source PDF. Tables are not recovered (their cells are raw Preeti)."
    )


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    args = parser.parse_args(argv)
    try:
        records = run(args.run_dir)
    except (ExtractionError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    if any(not r["complete"] for r in records):
        sys.exit(1)  # records were written, but a page was refused: do not look like success


if __name__ == "__main__":
    main()
