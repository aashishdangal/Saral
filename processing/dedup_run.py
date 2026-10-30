"""CLI: plan the dedup of one crawl run: exact duplicates, one canonical shared body (decide only).

    .venv\\Scripts\\python.exe -m processing.dedup_run data\\processed\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 010a. Reads the 007a/007b records, 007a's shared_blocks.json, 008c's quality/routes.json,
and the OCR (009) and Preeti (008d) sidecars, and writes ONE file, data/processed/<domain>/<run>/dedup/plan.json, keyed by
body_sha256. Step 012 (chunking) reads it. No text is rewritten here and nothing in text/, ocr/,
preeti/ or quality/ is touched. No timestamps and sorted keys, so a second run is byte-identical.
The raw run directory works as the argument too: only its last two parts (<domain>/<run>) are used.

Exit codes (a script that trusts the exit code must be able to tell these apart):
    0  clean: the plan was written and every document has a verdict that is not a pipeline gap.
    1  could not run: a missing input, a failed guard or a bad config; no plan was written.
    2  plan written but has gaps: at least one document is excluded as `ocr_missing`,
       `preeti_missing` or `route_unknown` (a step upstream did not finish). plan.json exists so a
       person can see what was excluded, but it must not be treated as complete.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from processing.chunk import gap_marker
from processing.dedup import (
    REASON_OCR_MISSING,
    REASON_PREETI_MISSING,
    REASON_ROUTE_UNKNOWN,
    ROUTE_USABLE,
    DedupError,
    build_plan,
)
from processing.extract_docs_run import INDEX_NAME as DOCUMENTS_INDEX_NAME
from processing.extract_run import (
    ROUTES_NAME,
    SIDECAR_INDEX_NAME,
    ExtractionError,
    load_json,
    previous_hashes,
    write_index,
)
from processing.run_paths import processed_root, resolve_out_dir
from processing.site_rules import (
    DEFAULT_RULES_PATH,
    DedupSettings,
    SiteConfigError,
    load_dedup_settings,
)
from processing.unicode_damage_run import record_text

PLAN_NAME = "plan.json"
HTML_INDEX_NAME = "index.jsonl"
REPAIR_GAP_REASONS = {REASON_OCR_MISSING, REASON_PREETI_MISSING, REASON_ROUTE_UNKNOWN}


def read_rows(index_path: Path) -> list[dict]:
    """The rows of one 007a/007b index. A missing file or a damaged line is an error.

    A missing index must not mean "no rows": a forgotten 007b would silently drop every PDF, and
    the URL-loss check below only compares against the inputs it was given, so it could not notice.
    """
    if not index_path.is_file():
        raise ExtractionError(f"no {index_path}; run steps 007a and 007b first")
    rows = []
    with index_path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                rows.append({key: row[key] for key in ("url", "title_hint", "body_sha256")})
            except (ValueError, KeyError, TypeError) as exc:
                raise ExtractionError(
                    f"{index_path} line {number}: {type(exc).__name__}: {exc}"
                ) from exc
    return rows


def _usable_pages(record: dict) -> list[dict]:
    """The pages whose text may be chunked.

    009's and 008d's records carry no gate, so every page counts (unchanged behaviour). A record
    made with the readability gate (017d-1) says so with `gate_summary`; only its `pass` pages
    count then. A page of such a record that somehow lacks a verdict is left out: fail closed.
    """
    if "gate_summary" not in record:
        return record["pages"]
    return [p for p in record["pages"] if (p.get("gate") or {}).get("gate") == "pass"]


def pages_text(record: dict) -> str:
    """The text of an OCR (009) or Preeti (008d) record: its pages joined, as 007b does for a PDF.

    For a gated OCR record (017d-2) the `fail` and `empty` pages are skipped, never the whole
    document: one stamp page must not cost a 90-page regulation, and junk must not reach the index.
    """
    if "gate_summary" not in record:
        return "\n".join(page["text"] for page in record["pages"])  # byte-identical to before
    # Gated: kept pages that were adjacent in the PDF stay joined by "\n" (unchanged); each run of
    # skipped pages becomes a blank line + marker + blank line, which the chunker will not span.
    pieces: list[str] = []  # alternating kept-run text and markers
    run: list[str] = []
    gap: list[int] = []
    for number, page in enumerate(record["pages"], 1):
        if (page.get("gate") or {}).get("gate") == "pass":
            if gap:
                if run:
                    pieces.append("\n".join(run))
                pieces.append(gap_marker(gap[0], gap[-1]))
                run, gap = [], []
            run.append(page["text"])
        else:
            gap.append(page.get("page", number))
    if run:
        pieces.append("\n".join(run))
    if gap:
        pieces.append(gap_marker(gap[0], gap[-1]))
    return "\n\n".join(pieces)


def ocr_page_usage(record: dict) -> dict | None:
    """{"pages_used", "skipped_fail", "skipped_empty"} for a gated record, None for an ungated one.

    This is the evidence rag/selection.py needs before it lifts a `reocr` verdict: at least one
    gate-passed page of a reviewed OCR record really is in the chunked text.
    """
    if "gate_summary" not in record:
        return None
    summary = record["gate_summary"]
    return {
        "pages_used": len(_usable_pages(record)),
        "skipped_fail": summary["fail"],
        "skipped_empty": summary["empty"],
    }


def load_sidecar(folder: Path, document_shas: set[str], label: str, flag: str) -> dict[str, dict]:
    """body_sha256 -> {"text", flag} for every record listed in <folder>/index.jsonl."""
    result = {}
    for sha in sorted(previous_hashes(folder / SIDECAR_INDEX_NAME)):
        if sha not in document_shas:
            raise ExtractionError(f"{folder} has a record for {sha}, which is not a 007b document")
        path = folder / f"{sha}.json"
        record = load_json(path, f"re-run the {label} step")
        try:
            result[sha] = {"text": pages_text(record), flag: record[flag]}
        except (KeyError, TypeError) as exc:
            raise ExtractionError(f"{path} lacks {exc}; re-run the {label} step") from exc
    return result


def load_routes(
    quality_dir: Path, document_shas: set[str], html_urls: dict[str, str]
) -> dict[str, str]:
    """body_sha256 -> 008c route for every document and HTML page (never re-derived here).

    The file must exist: without it we cannot tell which documents were declared damaged, and
    guessing "none" is exactly the fail-open path this step must not have. A document that has no
    entry is NOT an error here (build_plan excludes it as `route_unknown` and the summary prints it
    loudly), so one unrouted file cannot block the whole run.

    HTML pages (`html_urls`: body_sha256 -> a URL, for the error message) are different: 008c does
    not route them, so a page with no entry is `usable`. But if 008c ever DOES route one (say to
    `ocr`), this step has no way to repair it, and chunking it anyway would override 008c's
    verdict. So an HTML page with an explicit non-usable route stops the run.
    """
    path = quality_dir / ROUTES_NAME
    routes = load_json(path, "run step 008c first (processing.routing_run)")
    try:
        result = {sha: routes[sha]["route"] for sha in sorted(routes) if sha in document_shas}
        for sha, url in sorted(html_urls.items()):
            route = routes[sha]["route"] if sha in routes else ROUTE_USABLE
            if route != ROUTE_USABLE:
                raise ExtractionError(
                    f"008c routed an HTML page for repair; this step cannot honour it "
                    f"({sha}, {url}, route {route!r})"
                )
            result.setdefault(sha, route)
    except (KeyError, TypeError) as exc:
        raise ExtractionError(
            f"{path} is not in the 008c format ({exc!r}); re-run step 008c"
        ) from exc
    return result


def load_shared_blocks(text_dir: Path, settings: DedupSettings) -> list[dict]:
    """007a's shared blocks, refused if they are not the set this plan was calibrated on."""
    document = load_json(
        text_dir / "shared_blocks.json", "run step 007a first (processing.extract_run)"
    )
    try:
        blocks = document["blocks"]
        chars = sum(len(block["text"]) for block in blocks)
    except (KeyError, TypeError) as exc:
        raise ExtractionError(f"shared_blocks.json lacks {exc}; re-run step 007a") from exc
    # GUARD. Collapsing is only safe on the exact set measured on the known-good run (549 blocks,
    # 69,999 characters). A different set means the site, or 007a's threshold, changed, and the
    # canonical-copy rule has not been looked at for it: stop and let a person re-measure.
    if (len(blocks), chars) != (settings.expected_shared_blocks, settings.expected_shared_chars):
        raise ExtractionError(
            f"shared_blocks.json has {len(blocks)} blocks / {chars} characters, but site_rules.toml "
            f"expects {settings.expected_shared_blocks} / {settings.expected_shared_chars}. "
            "Re-measure the shared body and update the [dedup] table before collapsing anything."
        )
    return blocks


def load_records(text_dir: Path) -> list[dict]:
    """One dict per 007a/007b index row, with the text of its <body_sha256>.json."""
    records = []
    for kind, index_name in (("html", HTML_INDEX_NAME), ("document", DOCUMENTS_INDEX_NAME)):
        texts: dict[str, str] = {}
        for row in read_rows(text_dir / index_name):
            sha = row["body_sha256"]
            if sha not in texts:
                path = text_dir / f"{sha}.json"
                record = load_json(path, "re-run step 007a / 007b")
                try:
                    # An HTML page's text is its segments (DOM, then payload) joined by newlines.
                    texts[sha] = (
                        "\n".join(segment["text"] for segment in record["segments"])
                        if kind == "html"
                        else record_text(record)
                    )
                except (KeyError, TypeError) as exc:
                    raise ExtractionError(f"{path} lacks {exc}; re-run step 007a / 007b") from exc
            records.append({**row, "kind": kind, "text": texts[sha]})
    return records


def run(
    run_dir: Path,
    out_root: Path | None = None,
    settings: DedupSettings | None = None,
    raw_root_dir: Path | None = None,
) -> Path:
    run_dir = run_dir.resolve()
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    settings = settings or load_dedup_settings(run_dir.parent.name)
    text_dir = out_dir / "text"
    if not (text_dir / HTML_INDEX_NAME).is_file():
        raise ExtractionError(f"no {text_dir / HTML_INDEX_NAME}; run step 007a first")

    blocks = load_shared_blocks(text_dir, settings)
    records = load_records(text_dir)
    document_shas = {r["body_sha256"] for r in records if r["kind"] == "document"}
    ocr = load_sidecar(out_dir / "ocr", document_shas, "OCR (009)", "complete")
    preeti = load_sidecar(out_dir / "preeti", document_shas, "Preeti (008d)", "safe_to_chunk")
    html_urls: dict[str, str] = {}
    for r in sorted(records, key=lambda r: r["url"]):
        if r["kind"] == "html":
            html_urls.setdefault(r["body_sha256"], r["url"])
    routes = load_routes(out_dir / "quality", document_shas, html_urls)
    try:
        plan = build_plan(
            records,
            blocks,
            ocr,
            preeti,
            routes,
            settings.shingle_words,
            settings.near_duplicate_jaccard,
            settings.min_shingles,
        )
    except DedupError as exc:
        raise ExtractionError(str(exc)) from exc

    # Every input URL must survive into the plan, as an entry URL or as an alias.
    kept_urls = {entry["url"] for entry in plan["records"].values()}
    kept_urls |= {
        url
        for entry in plan["records"].values()
        for url in entry["duplicate_urls"] + entry["shared_body_carrier_urls"]
    }
    lost = {r["url"] for r in records} - kept_urls
    if lost:
        raise ExtractionError(f"{len(lost)} URLs would be lost by this plan, e.g. {min(lost)}")

    dedup_dir = out_dir / "dedup"
    dedup_dir.mkdir(parents=True, exist_ok=True)
    # sort_keys + no timestamps: deterministic. Temp file + os.replace (inside write_index).
    body = json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    write_index(dedup_dir, PLAN_NAME, body)
    report(plan)
    return dedup_dir / PLAN_NAME


def report(plan: dict) -> None:
    c = plan["counts"]
    print(
        f"{c['records']} records planned ({c['included_in_chunking']} to chunk, "
        f"{c['excluded_from_chunking']} excluded)"
    )
    print(f"exact-duplicate groups: {c['exact_duplicate_groups']}")
    body = plan["shared_body"]
    if body["canonical_sha256"]:
        print(
            f"shared body: {c['shared_blocks']} blocks / {c['shared_block_chars']} chars kept once on\n"
            f"  {body['canonical_url']}\n  {c['shared_body_carriers'] - 1} other carriers strip it"
        )
    print(f"authoritative OCR: {c['authoritative_ocr']}, Preeti: {c['authoritative_preeti']}")
    print("reasons: " + ", ".join(f"{n} {reason}" for reason, n in c["reasons"].items()))
    for entry in plan["records"].values():
        if not entry["include_in_chunking"]:
            print(f"  EXCLUDED ({entry['reason']}): {(entry['title_hint'] or entry['url'])[:60]}")
    # An unrouted document, or a repair that never arrived, is a pipeline gap rather than an
    # expected exclusion: shout, so it cannot scroll past unnoticed.
    gaps = [e for e in plan["records"].values() if e["reason"] in REPAIR_GAP_REASONS]
    if gaps:
        print(
            f"\n!!! WARNING: {len(gaps)} document(s) NOT chunked: a step is missing or incomplete"
        )
        for entry in gaps:
            print(f"!!!   {entry['reason']}: {entry['url']}")
        print("!!! Run (or fix) steps 008c / 008d / 009 for them, then re-run this step.")
    print(f"\ntext characters before dedup: {c['chars_before']:,}")
    print(f"  stripped as shared body:    {c['chars_stripped']:,}")
    print(f"  excluded (not chunked):     {c['chars_excluded']:,}")
    print(f"text characters after dedup:  {c['chars_after']:,}")
    print(
        f"\nnear-duplicate pairs at Jaccard >= {plan['settings']['near_duplicate_jaccard']} "
        f"(REPORTED, never merged): {c['near_duplicate_pairs']}"
    )
    print(
        f"  compared {c['records_compared_for_near_duplicates']} of {c['records']} records; the rest "
        f"have under {plan['settings']['min_shingles']} shingles (a title or date line) and are too short"
    )
    titles = {sha: e["title_hint"] or e["url"] for sha, e in plan["records"].items()}
    for pair in plan["near_duplicate_pairs"][:20]:
        print(
            f"  {pair['jaccard']:.2f}  {titles[pair['a_sha256']][:40]}  <->  {titles[pair['b_sha256']][:40]}"
        )


def has_gaps(plan: dict) -> bool:
    """True if any record is excluded because an upstream step (008c / 008d / 009) did not finish."""
    return any(reason in REPAIR_GAP_REASONS for reason in plan["counts"]["reasons"])


def main(argv: list[str] | None = None) -> int:
    """Returns the exit code (see the module docstring): 0 clean, 1 could not run, 2 gaps."""
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/processed/<domain>/<run>")
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH)
    args = parser.parse_args(argv)
    try:
        run_dir = args.run_dir.resolve()
        # Checked here too, because load_dedup_settings() is evaluated before run() would reach
        # the guard and would otherwise answer a path mistake with a config complaint.
        resolve_out_dir(run_dir, processed_root())
        settings = load_dedup_settings(run_dir.parent.name, args.rules)
        plan_path = run(run_dir, settings=settings)
    except (ExtractionError, SiteConfigError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    # The plan is already on disk (a person needs to see what was excluded); the exit code is what
    # stops a script from carrying on as if the plan were complete.
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    return 2 if has_gaps(plan) else 0


if __name__ == "__main__":
    sys.exit(main())
