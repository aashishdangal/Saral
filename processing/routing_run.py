"""CLI: route every extracted document to ocr, preeti_convert or usable (decide only).

    .venv\\Scripts\\python.exe -m processing.routing_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 008c. Reads the 007b document records and 008b's sidecar (quality/unicode_damage.json) and
writes ONE sidecar, data/processed/<domain>/<run>/quality/routes.json, keyed by body_sha256.
Step 009 (OCR) and the chunker read it as a work list. Like 008b, an entry describes the extracted
TEXT LAYER of that body_sha256, and nothing is repaired here. No timestamps, so a second run is
byte-identical. Documents only: 007a's HTML records need no route.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from processing.extract_docs_run import INDEX_NAME
from processing.extract_run import ExtractionError, previous_hashes, write_index
from processing.routing import route_document
from processing.run_paths import processed_root, resolve_out_dir
from processing.unicode_damage_run import SIDECAR_NAME as DAMAGE_SIDECAR_NAME
from processing.unicode_damage_run import record_text

SIDECAR_NAME = "routes.json"


def route_record(path: Path, damage: dict) -> dict:
    """Read one 007b record and route it. Any problem names the offending file."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return {
            "url": record["url"],
            "title_hint": record["title_hint"],
            **route_document(record_text(record), record.get("pages", []), damage["severity"]),
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:  # ValueError covers JSONDecodeError
        raise ExtractionError(f"cannot read record {path}: {type(exc).__name__}: {exc}") from exc


def run(run_dir: Path, out_root: Path | None = None, raw_root_dir: Path | None = None) -> Path:
    run_dir = run_dir.resolve()
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    text_dir = out_dir / "text"
    hashes = sorted(previous_hashes(text_dir / INDEX_NAME))
    if not hashes and not (text_dir / INDEX_NAME).is_file():
        # A MISSING index means 007b never ran, which is the mistake this guard is for. An EMPTY
        # one means 007b ran and the site has no documents at all (election.gov.np: 11 pages, 0
        # PDFs) -- a site, not a mistake, so fall through and write the empty sidecar.
        raise ExtractionError(
            f"no {text_dir / INDEX_NAME}; run step 007b first (processing.extract_docs_run)"
        )
    quality_dir = out_dir / "quality"
    damage_path = quality_dir / DAMAGE_SIDECAR_NAME
    try:
        damage = json.loads(damage_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ExtractionError(
            f"cannot read {damage_path} ({type(exc).__name__}); run step 008b first"
        ) from exc

    entries: dict[str, dict] = {}
    for sha in hashes:
        if sha not in damage:
            raise ExtractionError(f"{damage_path} has no entry for {sha}; re-run step 008b")
        entries[sha] = route_record(text_dir / f"{sha}.json", damage[sha])

    # Temp file + os.replace (inside write_index): a crash never leaves a half-written sidecar.
    write_index(quality_dir, SIDECAR_NAME, json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
    report(entries)
    return quality_dir / SIDECAR_NAME


def report(entries: dict[str, dict]) -> None:
    print(f"{len(entries)} documents routed")
    for route in ("ocr", "preeti_convert", "usable"):
        group = sorted(
            (e for e in entries.values() if e["route"] == route),
            key=lambda e: e["title_hint"] or e["url"],
        )
        pages = sum(e["evidence"]["scan"]["pages_total"] for e in group)
        # For `ocr` the page total is the real size of step 009, so it is always printed.
        extra = f", {pages} pages to OCR" if route == "ocr" else ""
        print(f"\n{route}: {len(group)} documents{extra}")
        for entry in group:
            scan = entry["evidence"]["scan"]
            print(
                f"  {','.join(entry['reasons']):<28}{scan['pages_total']:>4} pp "
                f"{(entry['title_hint'] or entry['url'])[:50]}"
            )
    print(
        "\nNOTE: `usable` means 'no evidence found', NOT 'verified clean' (008b's floor still "
        "applies). `ocr` means 'needs OCR verification', NOT 'discard'. Thresholds are measured "
        "on one site's 17 documents."
    )


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    args = parser.parse_args(argv)
    try:
        run(args.run_dir)
    except (ExtractionError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
