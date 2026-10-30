"""CLI: split every included record of one crawl run into bge-m3-sized chunks (decide and write text).

    .venv\\Scripts\\python.exe -m processing.chunk_run data\\processed\\nepalpassport.gov.np\\2026-10-16T131103Z

Step 012. Reads 010a's dedup/plan.json, 010b's metadata/tags.json and the authoritative text of each
included record (`metadata_run.authoritative_texts`, reused unchanged: it already skips excluded
records, reads the text the plan names and removes the shared FAQ lines). Writes, under a new
chunks/ directory of the run:

    chunks.jsonl   one chunk per line, ordered by (content_hash, chunk_index)
    skipped.json   every record that produced no chunk, with the reason
    index.json     settings and counts (chunks, tokens, bytes, per document_type and language)

Nothing is embedded and the database is not touched (step 013). No timestamps and sorted keys, so a
second run is byte-identical.

The argument must be the PROCESSED run directory under the processed root (SARAL_PROCESSED_DIR,
default data/processed); the shared guard in processing/run_paths.py refuses any other path with
both acceptable paths named.

Exit codes:
    0  clean: chunks written, nothing needs a person.
    1  could not run: a missing plan.json / tags.json / text, a planned record with no tags entry, a
       plan with pipeline gaps (ocr_missing / preeti_missing / route_unknown), a run directory
       outside the processed root. No chunks/ directory is written.
    2  chunks written, but something needs a person: a record above the letter floor produced no
       chunk, or a chunk has more than MAX_TOKENS tokens (one line per record is printed). Using
       the hard token window is NOT an error: it is counted in index.json and printed as data.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from processing import legacy_english_repair as legacy_repair
from processing.chunk import ChunkError, build_index, chunk_all
from processing.dedup import OCR
from processing.dedup_run import PLAN_NAME, ocr_page_usage
from processing.extract_run import ExtractionError, load_json, write_index
from processing.metadata_run import TAGS_NAME, authoritative_texts
from processing.run_paths import processed_root, resolve_out_dir

CHUNKS_DIR = "chunks"
CHUNKS_NAME = "chunks.jsonl"
SKIPPED_NAME = "skipped.json"
INDEX_NAME = "index.json"


def _dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def bge_m3_token_counter() -> Callable[[str], int]:
    """Token count by the real bge-m3 tokenizer (the one place that knows the model: rag.embeddings)."""
    from rag.embeddings import get_tokenizer

    tokenizer = get_tokenizer()
    # Whole records are counted in one call; the tokenizer would warn that the text is longer than
    # the model accepts, which does not matter here because we only count and never embed.
    tokenizer.model_max_length = 10**9
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False))


def ocr_gate_usage(plan: dict, ocr_dir: Path) -> dict[str, dict]:
    """sha -> page usage, for the included records whose authoritative text is a GATED OCR record.

    Records OCR'd by step 009 carry no gate and are absent (their chunks stay as they were).
    """
    usage = {}
    for sha, entry in plan["records"].items():
        if entry["include_in_chunking"] and entry["authoritative_text"] == OCR:
            found = ocr_page_usage(load_json(ocr_dir / f"{sha}.json", "re-run the OCR step"))
            if found is not None:
                usage[sha] = found
    return usage


def run(
    run_dir: Path,
    out_root: Path | None = None,
    raw_root_dir: Path | None = None,
    count_tokens: Callable[[str], int] | None = None,
) -> tuple[Path, dict, list[str]]:
    """Write chunks/; returns (the chunks directory, index.json's content, review notes)."""
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)

    # Everything is read and checked BEFORE chunks/ is created, so a failed run leaves no folder.
    plan = load_json(out_dir / "dedup" / PLAN_NAME, "run step 010a first (processing.dedup_run)")
    tags = load_json(
        out_dir / "metadata" / TAGS_NAME, "run step 010b first (processing.metadata_run)"
    )
    texts = authoritative_texts(plan, out_dir / "text", out_dir / "ocr", out_dir / "preeti")
    # Step 017m-2b: the developer-reviewed repair of English typed in a Preeti font. It runs on
    # the text just before chunking (never on data/raw), only for the URLs the table lists, so
    # every other document's chunks stay byte-identical.
    try:
        table = legacy_repair.load_table()
    except legacy_repair.RepairTableError as exc:
        raise ExtractionError(str(exc)) from exc
    urls = {sha: plan["records"][sha]["url"] for sha in texts}
    texts, repair_stats = legacy_repair.repair_documents(texts, urls, table)
    usage = ocr_gate_usage(plan, out_dir / "ocr")
    try:
        rows, skipped, review, windowed = chunk_all(
            plan, tags["records"], texts, count_tokens or bge_m3_token_counter(), usage
        )
    except ChunkError as exc:
        raise ExtractionError(str(exc)) from exc
    index = build_index(rows, skipped, windowed)
    # Which gated OCR documents were chunked, and how many of their pages the gate let through.
    index["ocr_gate_usage"] = {sha: usage[sha] for sha in sorted(usage)}
    # Provenance: which reviewed table shaped this run's text, and how often each entry fired.
    index["legacy_english_repair"] = legacy_repair.provenance(table, repair_stats)

    chunks_dir = out_dir / CHUNKS_DIR
    chunks_dir.mkdir(parents=True, exist_ok=True)
    lines = (json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows)
    write_index(chunks_dir, CHUNKS_NAME, "".join(line + "\n" for line in lines))
    write_index(chunks_dir, SKIPPED_NAME, _dumps({"record_version": 1, "records": skipped}))
    write_index(chunks_dir, INDEX_NAME, _dumps(index))
    return chunks_dir, index, review


def _mb(n: int) -> str:
    return f"{n / 1_000_000:.2f} MB"


def report(index: dict, review: list[str]) -> None:
    c = index["counts"]
    p = c["chunk_token_percentiles"]
    print(f"{c['chunks']} chunks from {c['records_chunked']} records, {c['tokens']} tokens")
    skipped = ", ".join(f"{n} {why}" for why, n in c["records_skipped_by_reason"].items())
    print(f"{c['records_skipped']} records skipped: {skipped or 'none'}")
    print(
        f"chunk tokens: min {p['min']}, p50 {p['p50']}, p90 {p['p90']}, p99 {p['p99']}, "
        f"max {p['max']}"
    )
    print(
        f"text {_mb(c['text_bytes'])}, vectors (halfvec(1024), 2048 B each) "
        f"{_mb(c['estimated_vector_bytes'])}"
    )
    if c["records_with_token_window"]:
        print(
            f"hard token window used by {c['records_with_token_window']} records "
            f"({c['chunks_from_token_window']} chunks); listed in index.json token_window_records"
        )
    for field in ("by_document_type", "by_language"):
        print(f"{field.replace('by_', 'per ')}: chunks / tokens / text bytes")
        for name, b in c[field].items():
            print(f"  {name:<24}{b['chunks']:>8}{b['tokens']:>12}{b['text_bytes']:>14}")
    if review:
        print(f"\n!!! WARNING: {len(review)} item(s) need a person")
        for note in review:
            print(f"!!!   {note}")


def main(argv: list[str] | None = None) -> int:
    """Returns the exit code (see the module docstring): 0 clean, 1 could not run, 2 review."""
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "run_dir",
        type=Path,
        help="the PROCESSED run, e.g. data/processed/<domain>/<run> (under the processed root)",
    )
    args = parser.parse_args(argv)
    try:
        _, index, review = run(args.run_dir)
    except (ExtractionError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    report(index, review)
    return 2 if review else 0


if __name__ == "__main__":
    sys.exit(main())
