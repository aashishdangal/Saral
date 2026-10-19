"""CLI: extract text from the kept HTML pages of one crawl run, with provenance.

    .venv\\Scripts\\python.exe -m processing.extract_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Reads manifest.jsonl, classification.jsonl (step 006) and the stored HTML (read-only). Writes
data/processed/<domain>/<run>/text/<body_sha256>.json per kept HTML item plus text/index.jsonl.
No timestamps anywhere, so a second run is byte-identical (idempotent).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
from pathlib import Path

from processing.classify_run import read_manifest
from processing.extract_html import (
    chrome_blocks,
    document_frequency,
    embedded_document_url,
    page_blocks,
    remove_chrome,
    threshold_gap_violations,
    to_segments,
)
from processing.filtering import content_kind
from processing.run_paths import (
    ExtractionError,
    processed_root,
    resolve_out_dir,
)
from processing.site_rules import (
    DEFAULT_RULES_PATH,
    SiteConfigError,
    load_extraction_settings,
)

# Only files this step wrote are ever deleted: <64 hex chars>.json.
_OWN_FILE_RE = re.compile(r"^[0-9a-f]{64}\.json$")


def previous_hashes(index_path: Path) -> set[str]:
    """body_sha256 of every record this extractor wrote LAST time, read from its own index.

    007a (HTML) and 007b (documents) share the text/ directory but each keeps its own index
    (index.jsonl / index_documents.jsonl). A run may delete only files named in ITS OWN previous
    index: "any <sha>.json not in my current set" would erase the other extractor's records.
    A missing index means nothing was written before, so there is nothing to delete.
    """
    if not index_path.is_file():
        return set()
    hashes = set()
    with index_path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                hashes.add(json.loads(line)["body_sha256"])
            except (ValueError, KeyError, TypeError):
                continue  # a damaged line: leaving a stale file behind is the safe failure
    return hashes


def foreign_hashes(text_dir: Path, own_index_name: str) -> set[str]:
    """body_sha256 listed in the OTHER extractors' indexes in this folder (index*.jsonl)."""
    hashes: set[str] = set()
    for other in text_dir.glob("index*.jsonl"):
        if other.name != own_index_name:
            hashes |= previous_hashes(other)
    return hashes


def check_no_collision(text_dir: Path, own_index_name: str, current: set[str]) -> None:
    """Raise if one of the files we are about to write belongs to another extractor.

    Two extractors share <sha>.json names, so equal hashes would silently overwrite each other.
    Judged against the OTHER indexes rather than "file exists but is not in my previous index":
    leftovers of an interrupted run of our own are legitimately in that state and must not block
    a re-run.
    """
    clash = current & foreign_hashes(text_dir, own_index_name)
    if clash:
        raise ExtractionError(f"{len(clash)} records collide with another extractor's: {min(clash)}")


def write_index(text_dir: Path, name: str, content: str) -> None:
    """Write the index through a temp file + os.replace, so it is never half-written."""
    temp = text_dir / f"{name}.tmp"
    temp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(temp, text_dir / name)


def delete_stale(text_dir: Path, previous: set[str], current: set[str]) -> None:
    """Delete <sha>.json files that this extractor wrote before and no longer produces."""
    for sha in previous - current:
        stale = text_dir / f"{sha}.json"
        if _OWN_FILE_RE.match(stale.name) and stale.is_file():
            stale.unlink()


# Sidecar names shared by the steps that read 008c's routes and write per-route record folders
# (ocr/, preeti/). Defined once here so no step can drift to a different spelling.
ROUTES_NAME = "routes.json"  # written by 008c under quality/
SIDECAR_INDEX_NAME = "index.jsonl"  # the index inside ocr/ and preeti/ (007b's differs on purpose)


def load_json(path: Path, hint: str) -> object:
    """Read one of our own JSON files; any problem names the file and the step that makes it."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # ValueError covers JSONDecodeError
        raise ExtractionError(f"cannot read {path} ({type(exc).__name__}); {hint}") from exc


def read_classification(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def run(
    run_dir: Path,
    rules_path: Path = DEFAULT_RULES_PATH,
    out_root: Path | None = None,
    show: str | None = None,
    raw_root_dir: Path | None = None,
) -> Path:
    run_dir = run_dir.resolve()
    domain = run_dir.parent.name
    # Before the config lookup: a wrong path must be reported as a wrong path, not as a missing
    # rules table for whatever domain name happened to be in it.
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    settings = load_extraction_settings(domain, rules_path)
    rows = read_manifest(run_dir)
    classes = read_classification(out_dir / "classification.jsonl")
    # classification.jsonl is 1:1 with the manifest, in order (step 006 enforces it).
    if [c["url"] for c in classes] != [r["url"] for r in rows]:
        raise ExtractionError("classification.jsonl does not match manifest.jsonl; re-run step 006")

    def read_html(row: dict) -> str | None:
        stored = run_dir / row["stored_file"]
        if row.get("status") != 200 or content_kind(row.get("content_type", "")) != "html":
            return None
        if not stored.is_file():
            return None
        return stored.read_text(encoding="utf-8", errors="replace")

    # Document frequency is measured over EVERY distinct fetched HTML page of the run (skipped
    # ones too: gallery and homepage pages carry the same chrome and make the count more
    # reliable). "Distinct" = by body hash, so a page fetched twice does not vote twice.
    pool: dict[str, str] = {}
    for row in rows:
        html = read_html(row)
        if html is not None:
            pool.setdefault(row["body_sha256"], html)
    if len(pool) < settings.chrome_min_pages:
        raise ExtractionError(
            f"only {len(pool)} distinct HTML pages; chrome detection needs "
            f">= {settings.chrome_min_pages} (chrome_min_pages)"
        )
    blocks_by_sha = {sha: page_blocks(html, settings.payload_min_chars) for sha, html in pool.items()}
    pages = list(blocks_by_sha.values())
    chrome = chrome_blocks(pages, settings.chrome_df_share)
    frequencies = document_frequency(pages)
    # Guard 1: no block may sit near the threshold (see site_rules.toml). Without it a drifting
    # FAQ share silently deletes ~69 KB of answers and the run still looks fine.
    near = threshold_gap_violations(frequencies, settings.chrome_df_share, settings.df_gap_margin)
    if near:
        examples = "; ".join(f"{f:.2f}: {t[:40]!r}" for t, f in near[:3])
        raise ExtractionError(
            f"{len(near)} blocks have a document frequency within {settings.df_gap_margin} of "
            f"chrome_df_share={settings.chrome_df_share} ({examples}). Re-measure the "
            "histogram and move the threshold into the gap."
        )
    # Guard 2: the number of chrome blocks should be about what it was when calibrated.
    expected = settings.expected_chrome_blocks
    if abs(len(chrome) - expected) > settings.chrome_blocks_tolerance * expected:
        raise ExtractionError(
            f"{len(chrome)} chrome blocks, expected about {expected} "
            f"(+-{settings.chrome_blocks_tolerance:.0%}); the site layout or the page mix changed"
        )
    # Repeated-but-not-chrome text: kept, but flagged (see site_rules.toml for the measurement).
    shared = chrome_blocks(pages, settings.shared_df_share) - chrome

    kept = [
        (row, cls)
        for row, cls in zip(rows, classes)
        if cls["label"] != "skip" and read_html(row) is not None
    ]
    seen_sha: set[str] = set()
    by_sha: dict[str, dict] = {}
    duplicate_count = 0
    records: list[dict] = []
    for row, cls in kept:
        sha = row["body_sha256"]
        if sha in seen_sha:
            # Two kept URLs serving one body. ONE record per body -- they would overwrite each
            # other's <sha>.json -- carrying every other URL so no citation is lost. This is the
            # resolution dedup.group_exact_duplicates' docstring promised and CLAUDE.md rule 4
            # asks for. MEASURED: 11 of 17 Phase 1 sites do it, immigration 173 times.
            by_sha[sha]["duplicate_urls"] = sorted(
                {*by_sha[sha].get("duplicate_urls", []), row["url"]}
            )
            duplicate_count += 1
            continue
        seen_sha.add(sha)
        survivors, removed = remove_chrome(blocks_by_sha[sha], chrome)
        segments = to_segments(survivors)
        char_count = sum(len(s["text"]) for s in segments)
        final_url = row.get("final_url") or row["url"]
        document_url = embedded_document_url(pool[sha], final_url)
        flags = []
        if document_url:
            flags.append(settings.document_flag)
        elif char_count < settings.short_text_chars:
            flags.append(settings.short_text_flag)
        shared_chars = sum(len(b.text) for b in survivors if b.text in shared)
        if shared_chars:
            flags.append(settings.shared_flag)
        records.append(
            {
                "url": row["url"],
                "final_url": final_url,
                "title_hint": row.get("title_hint"),
                "label": cls["label"],
                "reason": cls["reason"],
                "body_sha256": sha,
                "document_url": document_url,
                "char_count": char_count,
                "blocks_removed": removed,
                "shared_chars": shared_chars,
                "flags": flags,
                "segments": segments,
            }
        )
        by_sha[sha] = records[-1]

    # Reconciliation: every kept item is a record or a duplicate URL folded onto one.
    # Explicit raise: `python -O` strips asserts.
    if len(records) + duplicate_count != len(kept):
        raise ExtractionError(
            f"{len(records)} records + {duplicate_count} duplicate URLs "
            f"for {len(kept)} kept HTML items"
        )

    text_dir = out_dir / "text"
    text_dir.mkdir(parents=True, exist_ok=True)
    previous = previous_hashes(text_dir / "index.jsonl")
    check_no_collision(text_dir, "index.jsonl", {r["body_sha256"] for r in records})
    # Order: write new files, delete stale ones, THEN replace the index. A crash before the last
    # step leaves the old index (which still lists the files to delete), so the next run finishes
    # the job; overwriting the index first would orphan the stale files forever.
    for record in records:
        body = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        (text_dir / f"{record['body_sha256']}.json").write_text(body, encoding="utf-8", newline="\n")
    shared_doc = shared_blocks_document(shared, frequencies, pool_size=len(pool), kept=blocks_by_sha, kept_shas=seen_sha)
    (text_dir / "shared_blocks.json").write_text(
        json.dumps(shared_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    index = "".join(json.dumps(_index_entry(r), ensure_ascii=False) + "\n" for r in records)
    delete_stale(text_dir, previous, {r["body_sha256"] for r in records})  # never data/raw
    write_index(text_dir, "index.jsonl", index)

    report(records, blocks_by_sha, chrome, settings, len(pool), show)
    return text_dir / "index.jsonl"


def shared_blocks_document(shared, frequencies, pool_size, kept, kept_shas) -> dict:
    """The repeated-but-not-chrome blocks, for step 010 (dedup) to collapse.

    Step 010 should not re-derive this: it gets, per block, a stable hash of its text, the
    share of the run's pages carrying it, and how many KEPT pages carry it. The text is kept in
    full (about 70 KB for the FAQ) so the file is self-contained. Sorted by hash: deterministic.
    """
    kept_pages = {text: 0 for text in shared}
    for sha in kept_shas:
        for text in {b.text for b in kept[sha]} & shared:
            kept_pages[text] += 1
    entries = [
        {
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "page_share": round(frequencies[text], 4),
            "kept_pages": kept_pages[text],
            "text": text,
        }
        for text in shared
    ]
    entries.sort(key=lambda e: e["sha256"])
    return {"pool_pages": pool_size, "blocks": entries}


def _index_entry(record: dict) -> dict:
    """The index carries everything except the text itself, so it stays small and greppable."""
    return {k: v for k, v in record.items() if k != "segments"}


def report(records, blocks_by_sha, chrome, settings, pool_size, show) -> None:
    counts = sorted(r["char_count"] for r in records)
    print(f"{len(records)} kept HTML items extracted; chrome pool = {pool_size} distinct pages")
    print(
        f"chrome: {len(chrome)} distinct blocks on >= {settings.chrome_df_share:.0%} of pages; "
        f"{sum(r['blocks_removed'] for r in records)} block removals across the kept items"
    )
    print(
        f"surviving characters: min {counts[0]}, median {statistics.median(counts)}, max {counts[-1]}"
    )
    # The same distribution without the repeated text: what each page adds on its own.
    own = sorted(r["char_count"] - r["shared_chars"] for r in records)
    print(f"page-specific characters (shared text excluded): min {own[0]}, "
          f"median {statistics.median(own)}, max {own[-1]}")
    flagged = [r for r in records if r["flags"]]
    for flag in sorted({f for r in flagged for f in r["flags"]}):
        urls = [r["url"] for r in flagged if flag in r["flags"]]
        print(f"flag {flag}: {len(urls)}")
        if flag == settings.shared_flag:
            continue  # dozens of pages; listing them all would bury the others
        for r in flagged:
            if flag in r["flags"]:
                print(f"  {r['char_count']:>6}  {r['url']}  doc={r['document_url']}")
    if show:
        for r in records:
            if show in r["url"]:
                print(f"--- {r['url']} ({r['char_count']} chars)")
                for segment in r["segments"]:
                    print(f"[{segment['source']}]\n{segment['text']}")


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH)
    parser.add_argument("--show", help="print the extracted text of URLs containing this string")
    args = parser.parse_args(argv)
    try:
        run(args.run_dir, args.rules, show=args.show)
    except FileNotFoundError as exc:
        # The usual cause is a missing classification.jsonl.
        print(f"ERROR: {exc.filename} not found. Run step 006 first:\n"
              f"  .venv\\Scripts\\python.exe -m processing.classify_run {args.run_dir}", file=sys.stderr)
        sys.exit(1)
    except (ExtractionError, SiteConfigError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
