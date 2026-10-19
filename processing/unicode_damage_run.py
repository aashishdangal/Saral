"""CLI: flag extracted documents whose Devanagari is valid-looking but wrong (detect only).

    .venv\\Scripts\\python.exe -m processing.unicode_damage_run data\\raw\\nepalpassport.gov.np\\2026-10-12T032237Z

Step 008b. Reads the document records step 007b wrote (text/index_documents.jsonl and the
text/<body_sha256>.json files it names) and writes ONE sidecar,
data/processed/<domain>/<run>/quality/unicode_damage.json, keyed by body_sha256.

Why a sidecar and not a new field on the 007b records: re-running extraction rewrites those
records and would silently wipe an added field. The sidecar survives, and step 009 reads it to
decide which PDFs to render and OCR. Nothing here repairs text; see unicode_damage.py for why.

CONSUMER CONTRACT: an entry describes the extracted TEXT LAYER of that body_sha256, not the
document. Today both `severe` and `partial` mean "do not chunk this text layer" (`severe` = needs
OCR verification, not "discard"). When step 009 produces OCR text for the same body_sha256, the
chunker must prefer that repaired record over the original, or a fixed document stays
quarantined forever.

Scope: documents only (PDF/.docx). The HTML records of step 007a do not have this font problem.
No timestamps, so a second run is byte-identical (idempotent).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from processing.extract_docs_run import INDEX_NAME
from processing.extract_run import ExtractionError, previous_hashes, write_index
from processing.run_paths import processed_root, resolve_out_dir
from processing.unicode_damage import I_TO_E_RATIO_THRESHOLD, detect_unicode_damage

SIDECAR_NAME = "unicode_damage.json"


def record_text(record: dict) -> str:
    """The same text the 007b record holds: joined page texts for a PDF, `text` for a .docx.

    `tables` is deliberately NOT scanned. 007b sets `tables_included_in_text: true` on every
    record because pdfplumber's extract_text() (and our .docx walk) already contain the table
    cells, so fee tables are covered by this text. Scanning `tables` too would count every cell
    twice and inflate the counts; do not "fix" that.
    """
    if record["kind"] == "pdf":
        return "\n".join(page["text"] for page in record["pages"])
    return record["text"]


def check_record(path: Path) -> dict:
    """Read one 007b record and run the detector. Any problem names the offending file."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return {
            "url": record["url"],
            "title_hint": record["title_hint"],
            **detect_unicode_damage(record_text(record)),
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:  # ValueError covers JSONDecodeError
        raise ExtractionError(f"cannot read record {path}: {type(exc).__name__}: {exc}") from exc


def run(run_dir: Path, out_root: Path | None = None, raw_root_dir: Path | None = None) -> Path:
    run_dir = run_dir.resolve()
    out_dir = resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)
    text_dir = out_dir / "text"
    # The index says which records are DOCUMENTS (text/ also holds 007a's HTML records).
    hashes = sorted(previous_hashes(text_dir / INDEX_NAME))
    if not hashes and not (text_dir / INDEX_NAME).is_file():
        # A MISSING index means 007b never ran, which is the mistake this guard is for. An EMPTY
        # one means 007b ran and the site has no documents at all (election.gov.np: 11 pages, 0
        # PDFs) -- a site, not a mistake, so fall through and write the empty sidecar.
        raise ExtractionError(
            f"no {text_dir / INDEX_NAME}; run step 007b first (processing.extract_docs_run)"
        )

    entries: dict[str, dict] = {}
    for sha in hashes:
        entries[sha] = check_record(text_dir / f"{sha}.json")

    quality_dir = out_dir / "quality"
    quality_dir.mkdir(parents=True, exist_ok=True)
    # Temp file + os.replace (inside write_index): a crash never leaves a half-written sidecar.
    write_index(quality_dir, SIDECAR_NAME, json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
    report(entries)
    return quality_dir / SIDECAR_NAME


def partial_explanation(i_matra: dict, ratio: str) -> str:
    """Why a document is `partial` rather than `severe` or `clean`, so the asymmetry is visible."""
    if i_matra["no_e_matra"]:
        return f"no े at all in {i_matra['devanagari_chars']} Devanagari characters"
    if i_matra["fired"]:
        return (
            f"ratio {ratio} is low but only {i_matra['e_count']} े "
            f"(< {i_matra['min_e_for_severe']}): too few to call severe"
        )
    if i_matra["ratio"] is None:
        return "ratio unavailable (too little text)"
    return f"ratio did NOT fire ({ratio})"


def report(entries: dict[str, dict]) -> None:
    print(f"{len(entries)} documents checked (ratio threshold {I_TO_E_RATIO_THRESHOLD})")
    print(
        f"{'severity':<18}{'ratio':>6}{'ि':>6}{'े':>6}{'devanagari':>11}{'bad forms':>10}{'dbl/1000':>9}  title"
    )
    for entry in sorted(
        entries.values(), key=lambda e: (e["severity"], e["title_hint"] or e["url"])
    ):
        evidence = entry["evidence"]
        i_matra = evidence["i_matra"]
        forms = evidence["known_bad_forms"]
        ratio = "-" if i_matra["ratio"] is None else f"{i_matra['ratio']:.2f}"
        title = (entry["title_hint"] or entry["url"])[:44]
        print(
            f"{entry['severity']:<18}{ratio:>6}{i_matra['i_count']:>6}{i_matra['e_count']:>6}"
            f"{i_matra['devanagari_chars']:>11}{sum(forms.values()):>10}"
            f"{evidence['doubled_consonants_per_1000']:>9}  {title}"
        )
        if entry["severity"] == "partial":
            print(f"        {partial_explanation(i_matra, ratio)}; lexicon: {forms or 'nothing'}")
    counts = {
        s: sum(e["severity"] == s for e in entries.values())
        for s in sorted({e["severity"] for e in entries.values()})
    }
    print("summary: " + ", ".join(f"{n} {s}" for s, n in counts.items()))
    print(
        "NOTE: no flag means 'no evidence found', NOT 'verified clean'. The ratio misses partial "
        "damage (a charter scores a healthy 1.07 and still reads 'नागररक'), and the lexicon only "
        "knows forms already seen. This step detects; step 009 repairs by OCR."
    )


def main(argv: list[str] | None = None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Nepali text on a cp1252 console
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path, help="e.g. data/raw/<domain>/<run>")
    args = parser.parse_args(argv)
    try:
        run(args.run_dir)
    except (ExtractionError, FileNotFoundError) as exc:  # ExtractionError names a bad record file
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
