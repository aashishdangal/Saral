"""CLI: tag every record of one crawl run with the metadata the database needs (tag only).

    .venv\\Scripts\\python.exe -m processing.metadata_run data\\processed\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 010b. Reads 010a's dedup/plan.json, the 007a/007b text (and the OCR / Preeti sidecars the plan
names as authoritative), 007a's shared_blocks.json and the RAW manifest.jsonl (only for each
record's `fetched_at`), and writes ONE file, data/processed/<domain>/<run>/metadata/tags.json, keyed
by body_sha256. Step 012 copies the tags onto chunks and step 013 uploads them. No text is
rewritten, the database is not touched, and nothing outside metadata/ is written (data/raw/ is only
read). No timestamps and sorted keys, so a second run is byte-identical.

The argument must be the PROCESSED run directory, and it must sit under the processed root
(SARAL_PROCESSED_DIR, default data/processed). Its last two parts (<domain>/<run>) also pick the raw
manifest under the raw root. A path that is anywhere else is refused with both paths named, instead
of being silently swapped for the one under the root.

Language is measured on the text step 012 will actually chunk: the authoritative text with the
shared blocks the plan strips from that record already removed (see `authoritative_texts`).

Exit codes (a script that trusts the exit code must be able to tell these apart):
    0  clean: tags.json was written and every language was decided from the body or the title.
    1  could not run: a missing input (plan.json, the manifest, the text index), a record with no
       manifest date, a plan with pipeline gaps (`ocr_missing`, `preeti_missing`, `route_unknown`),
       a run directory that is not under the processed root, or a bad config; no metadata/
       directory was written.
    2  tags.json written, but at least one language is `site_default`: a pure guess in a NOT NULL
       column that a person should look at. Do not treat the file as fully measured.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from crawler.pipelines import raw_root
from processing.classify_run import processed_root
from processing.dedup import OCR, PREETI, TEXT, remove_lines
from processing.dedup_run import PLAN_NAME, load_records, load_sidecar
from processing.extract_run import ExtractionError, load_json, write_index
from processing.metadata import SOURCE_SITE_DEFAULT, MetadataError, build_tags
from processing.site_rules import (
    DEFAULT_RULES_PATH,
    MetadataSettings,
    SiteConfigError,
    load_metadata_settings,
)

TAGS_NAME = "tags.json"
MANIFEST_NAME = "manifest.jsonl"
SHARED_BLOCKS_NAME = "shared_blocks.json"
# The CLI reports how many body shares sit this close to a cut-off. It never fails the run: it only
# tells a person which labels a small change to a page could flip.
NEAR_CUT_OFF = 0.02


def load_fetched_at(manifest_path: Path) -> dict[tuple[str, str], str]:
    """(body_sha256, url) -> fetched_at for every manifest row.

    Keyed by BOTH because one body can have been fetched under two URLs (the manifest has one such
    pair); the plan names a URL, and the date must be that URL's.

    If the same pair appears twice the LATEST fetch is kept. The same hash means the content was
    identical both times, so the later fetch is the most recent confirmation that the page was live,
    and `crawl_date` is "when we last fetched it" (db/migrations/001_initial_schema.sql); citations
    show it as "last crawled". The values are compared as datetimes, not strings, because string
    order is only right while every row has the same offset and format. Taking the max is also
    independent of file order.
    """
    if not manifest_path.is_file():
        raise ExtractionError(f"no {manifest_path}; the crawl's manifest is needed for crawl_date")
    fetched: dict[tuple[str, str], tuple[datetime, str]] = {}
    with manifest_path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                key, when = (row["body_sha256"], row["url"]), row["fetched_at"]
            except (ValueError, KeyError, TypeError) as exc:
                raise ExtractionError(
                    f"{manifest_path} line {number}: {type(exc).__name__}: {exc}"
                ) from exc
            if not when:
                continue  # a row without a date proves nothing; build_tags reports the gap
            try:
                parsed = datetime.fromisoformat(when)
                if key not in fetched or parsed > fetched[key][0]:
                    fetched[key] = (parsed, when)
            except (TypeError, ValueError) as exc:
                # ValueError: not a timestamp. TypeError: naive vs timezone-aware cannot be ordered.
                raise ExtractionError(
                    f"{manifest_path} line {number}: fetched_at {when!r} cannot be compared "
                    f"with the other fetches of {row['url']}: {exc}"
                ) from exc
    # The original string is kept (not the parsed value) so crawl_date is copied unchanged.
    return {key: raw for key, (_, raw) in fetched.items()}


def load_block_texts(text_dir: Path) -> dict[str, str]:
    """block sha256 -> block text, from 007a's shared_blocks.json."""
    document = load_json(
        text_dir / SHARED_BLOCKS_NAME, "run step 007a first (processing.extract_run)"
    )
    try:
        return {block["sha256"]: block["text"] for block in document["blocks"]}
    except (KeyError, TypeError) as exc:
        raise ExtractionError(f"{SHARED_BLOCKS_NAME} lacks {exc}; re-run step 007a") from exc


def authoritative_texts(
    plan: dict, text_dir: Path, ocr_dir: Path, preeti_dir: Path
) -> dict[str, str]:
    """sha -> the text step 012 will chunk, for every record the plan includes in chunking.

    That is the plan's authoritative text MINUS the shared blocks the plan lists in the record's
    `strip_block_shas` (010a removes the FAQ body from every /process/ carrier except the canonical
    one). Language must be measured on this stripped text: measured on the unstripped one, a
    carrier would be labelled from the shared FAQ it no longer holds, while `language_source:
    "body"` claims the evidence is its own body. `remove_lines` is dedup.py's own function, so the
    stripping here is exactly the one 010a used for its numbers.
    """
    records = load_records(text_dir)
    document_shas = {r["body_sha256"] for r in records if r["kind"] == "document"}
    layers = {
        TEXT: {},
        OCR: load_sidecar(ocr_dir, document_shas, "OCR (009)", "complete"),
        PREETI: load_sidecar(preeti_dir, document_shas, "Preeti (008d)", "safe_to_chunk"),
    }
    for row in sorted(records, key=lambda r: (r["body_sha256"], r["url"])):
        layers[TEXT].setdefault(row["body_sha256"], {"text": row["text"]})
    included = {sha: e for sha, e in plan["records"].items() if e["include_in_chunking"]}
    # shared_blocks.json is only needed when some record actually strips something.
    needs_blocks = any(e["strip_block_shas"] for e in included.values())
    block_texts = load_block_texts(text_dir) if needs_blocks else {}
    texts = {}
    for sha, entry in included.items():
        layer = layers[entry["authoritative_text"]]
        if sha not in layer:
            raise ExtractionError(
                f"{entry['url']}: the plan names {entry['authoritative_text']!r} text, which "
                "is not on disk; re-run the step that makes it, then step 010a"
            )
        unknown = [b for b in entry["strip_block_shas"] if b not in block_texts]
        if unknown:
            raise ExtractionError(
                f"{entry['url']}: the plan strips shared block(s) {unknown[:3]} that "
                f"{SHARED_BLOCKS_NAME} does not hold; re-run step 007a, then step 010a"
            )
        drop = {block_texts[b] for b in entry["strip_block_shas"]}
        texts[sha] = remove_lines(layer[sha]["text"], drop)
    return texts


def run(
    run_dir: Path,
    out_root: Path | None = None,
    settings: MetadataSettings | None = None,
    raw_root_dir: Path | None = None,
) -> tuple[Path, dict]:
    """Write metadata/tags.json; returns (its path, the tags that were written)."""
    run_dir = run_dir.resolve()
    domain, run_name = run_dir.parent.name, run_dir.name
    out_dir = ((out_root or processed_root()) / domain / run_name).resolve()
    if run_dir != out_dir:
        # Only <domain>/<run> of the argument decide where to read and write. If the path given
        # points somewhere else, silently using the other one would read and rewrite files the
        # caller never named, so stop and show both.
        raise ExtractionError(
            f"the run directory you gave is {run_dir}, but this step works on {out_dir} "
            f"(the processed root {out_root or processed_root()} + <domain>/<run>). "
            f"Pass that directory, or set SARAL_PROCESSED_DIR to the folder that holds {domain}."
        )
    settings = settings or load_metadata_settings(domain)

    # Everything is read and checked BEFORE metadata/ is created, so a failed run leaves no folder.
    plan = load_json(out_dir / "dedup" / PLAN_NAME, "run step 010a first (processing.dedup_run)")
    fetched = load_fetched_at((raw_root_dir or raw_root()) / domain / run_name / MANIFEST_NAME)
    text_dir = out_dir / "text"
    texts = authoritative_texts(plan, text_dir, out_dir / "ocr", out_dir / "preeti")
    crawl_dates = {
        sha: fetched[(sha, entry["url"])]
        for sha, entry in plan["records"].items()
        if entry["include_in_chunking"] and (sha, entry["url"]) in fetched
    }
    try:
        tags = build_tags(plan, texts, crawl_dates, settings)
    except MetadataError as exc:
        raise ExtractionError(str(exc)) from exc

    metadata_dir = out_dir / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    # sort_keys + no timestamps: deterministic. Temp file + os.replace (inside write_index).
    write_index(
        metadata_dir,
        TAGS_NAME,
        json.dumps(tags, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    report(tags)
    return metadata_dir / TAGS_NAME, tags


def near_cut_off(tags: dict, margin: float = NEAR_CUT_OFF) -> list[dict]:
    """Records whose measured body share is within `margin` of either cut-off.

    Uses the stored (3 dp) `language_share`, so the count can be re-derived from tags.json alone.
    The distance is rounded before comparing: 0.6 - 0.58 is 0.02000000000000002 in floating point,
    which would wrongly sit "outside" a margin of exactly 0.02.
    """
    cuts = (tags["settings"]["language_ne_min_share"], tags["settings"]["language_en_max_share"])
    return [
        record
        for record in tags["records"].values()
        if record["language_share"] is not None
        and any(round(abs(record["language_share"] - cut), 6) <= margin for cut in cuts)
    ]


def report(tags: dict) -> None:
    c = tags["counts"]
    print(f"{c['records']} records tagged, {c['excluded']} excluded (not chunked, so not tagged)")
    print("language: " + ", ".join(f"{n} {lang}" for lang, n in c["language"].items()))
    print(
        "  decided by: "
        + ", ".join(f"{n} {src}" for src, n in c["language_source"].items())
        + "  (body = measured; title = measured on the title; site_default = a guess)"
    )
    # Informational only: never changes the exit code.
    cuts = tags["settings"]
    print(
        f"  {len(near_cut_off(tags))} records within {NEAR_CUT_OFF} of a cut-off "
        f"(ne >= {cuts['language_ne_min_share']}, en <= {cuts['language_en_max_share']}): their "
        "label could flip if the page changes; see language_share in tags.json"
    )
    typed = [f"{n} {kind}" for kind, n in c["document_type"].items()]
    typed.append(f"{c['document_type_null']} null (not yet classified)")
    print("document_type: " + ", ".join(typed))
    for record in tags["records"].values():
        if record["document_type"] is None:
            print(f"  NULL type: {(record['title'] or record['source_url'])[:60]}")
    guesses = [r for r in tags["records"].values() if r["language_source"] == SOURCE_SITE_DEFAULT]
    if guesses:
        print(
            f"\n!!! WARNING: {len(guesses)} record(s) have a language that is only the site default"
        )
        for record in guesses:
            print(f"!!!   {record['language']}: {record['source_url']}")
        print("!!! Neither the body nor the title could be measured; check them by hand.")


def has_guesses(tags: dict) -> bool:
    """True if any record's language is only the site default (no body or title could be read)."""
    return tags["counts"]["language_source"][SOURCE_SITE_DEFAULT] > 0


def main(argv: list[str] | None = None) -> int:
    """Returns the exit code (see the module docstring): 0 clean, 1 could not run, 2 guesses."""
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "run_dir",
        type=Path,
        help="the PROCESSED run, e.g. data/processed/<domain>/<run> (under the processed root)",
    )
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES_PATH)
    args = parser.parse_args(argv)
    try:
        domain = args.run_dir.resolve().parent.name
        _, tags = run(args.run_dir, settings=load_metadata_settings(domain, args.rules))
    except (ExtractionError, SiteConfigError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    # The file is already on disk; the exit code is what stops a script treating it as measured.
    return 2 if has_guesses(tags) else 0


if __name__ == "__main__":
    sys.exit(main())
