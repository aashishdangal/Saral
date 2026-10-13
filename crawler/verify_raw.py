"""Check that a raw crawl run on disk is intact. Reads only; repairs nothing.

    python -m crawler.verify_raw                       # every run under the raw root (SARAL_RAW_DIR)
    python -m crawler.verify_raw data\\raw\\<domain>\\<run> [more runs or folders ...]
    python -m crawler.verify_raw --hash                # also re-hash every stored body (slow)

Why this exists: on 2026-10-13 the run donidcr.gov.np/2026-10-13T103904Z turned out to be
corrupt (binary garbage and NUL bytes in manifest.jsonl, 75 unreadable sidecars, and bodies whose
bytes no longer match their own file name), and we found out only because an unrelated script
choked. Steps 006 to 010b read manifest.jsonl as THE contract. A damaged line that nothing detects
is a government document silently missing, or a citation with no crawl date. So this check exists
and later steps are meant to be gated on it.

THREE SOURCES OF TRUTH THAT MUST AGREE (see crawler/pipelines.py)
  manifest.jsonl          one line per fetched URL
  <sha256>.<ext>.json     one sidecar per DISTINCT body (describes only the first URL)
  <sha256>.<ext>          the stored body; its name IS its sha256

DAMAGED IS NOT UNKNOWN
A run whose coverage.json says `in_progress: true` is being written right now (or was killed
mid-write). Its manifest may end in a half-written line and a body may exist a moment before
its manifest row; that is normal, so those are reported as UNKNOWN, never as damage. Anything wrong
BEFORE the last manifest line, anything wrong in an atomically-written sidecar, and a missing
file that a row points at, cannot be explained by a write in flight, so it is DAMAGED whether
or not the run is live. When coverage.json is missing we cannot tell, and the same ambiguous
things are UNKNOWN. Only a run that says it finished (`in_progress: false`) is held to the strict
rule that its manifest ends in a whole line and every body has a row.

Exit code: 0 every run CLEAN; 1 at least one run DAMAGED; 3 nothing damaged but some run is
IN PROGRESS or UNKNOWN (so it cannot be certified); 2 usage error. No network.

NOTHING IS REPAIRED. data/raw/ is never modified. For damage, a RECOVERY section says what
survives and what is gone, so a human can decide.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from crawler.crawl_report import COVERAGE_FILENAME
from crawler.pipelines import raw_root
from crawler.recover_coverage import MANIFEST_FILENAME

# 010b fails loudly without fetched_at; the others identify the page and its stored copy.
REQUIRED_FIELDS = ("url", "body_sha256", "stored_file", "fetched_at")
RUN_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{6}Z$")  # crawler.pipelines.run_dir_name
SHA256 = re.compile(r"^[0-9a-f]{64}$")
# A stored body is "<sha256>.<ext>"; its sidecar is that plus ".json". A JSON *body* is
# "<sha256>.json" (one suffix), which is why "ends in .json" alone cannot tell them apart.
# {16,64}: the very first runs (nepalpassport.gov.np, 2026-10-10T085659Z) named files by only the
# first 16 characters of the hash. Current code uses all 64.
BODY_NAME = re.compile(r"^[0-9a-f]{16,64}\.[A-Za-z0-9]+$")
SAMPLE_LIMIT = 5  # names listed per finding; the counts are always complete

DAMAGED = "damaged"  # cannot be explained by a write in flight
UNKNOWN = "unknown"  # would be damage in a finished run; a live or unjudgeable run may explain it


@dataclass
class Finding:
    severity: str
    message: str
    samples: list[str] = field(default_factory=list)


@dataclass
class ManifestScan:
    present: bool = False
    lines: int = 0  # non-blank lines
    parsed: int = 0
    unparsed: int = 0  # every line that is not a UTF-8 JSON object, including a torn tail
    nul_bytes: int = 0
    first_damage_offset: int | None = None  # byte offset of the first bad byte (mid-file damage)
    first_damage_line: int | None = None
    mid_file_bad: int = 0  # unparsed lines that are NOT a plain truncated last line
    torn_tail: bool = False
    rows: list[dict] = field(default_factory=list)  # parsed rows
    bad_line_shas: set[str] = field(default_factory=set)  # sha256 strings seen inside bad lines


@dataclass
class RunReport:
    run_dir: Path
    verdict: str = "CLEAN"
    coverage_in_progress: bool | None = None  # None: no usable coverage.json
    notes: list[str] = field(default_factory=list)
    manifest: ManifestScan = field(default_factory=ManifestScan)
    bodies: int = 0
    sidecars_parsed: int = 0
    sidecars_unparsed: int = 0
    hashed: int = 0
    findings: list[Finding] = field(default_factory=list)
    recovery: list[str] = field(default_factory=list)
    manifest_age_minutes: float | None = None
    # file name -> the OS error. A file the filesystem itself calls corrupted or unreadable:
    # always damage, whatever the crawler was doing.
    unreadable: dict[str, str] = field(default_factory=dict)

    @property
    def damaged(self) -> bool:
        return self.verdict == "DAMAGED"


# --- manifest ---------------------------------------------------------------------------------


def _judge_line(piece: bytes, unterminated: bool) -> tuple[dict | None, int | None, bool]:
    """(row, offset of first bad byte within the line, plain_truncation).

    plain_truncation means the line is exactly what a write cut short looks like: valid text with
    no NUL, just ending early, and only possible on the unterminated last line.
    """
    try:
        text = piece.decode("utf-8")
    except UnicodeDecodeError as error:
        # A cut inside a multi-byte Nepali character is still a plain truncation, but only at the
        # very end of the very last line.
        cut = unterminated and error.reason == "unexpected end of data" and error.end == len(piece)
        return None, error.start, cut
    if "\0" in text:
        return None, len(text[: text.index("\0")].encode("utf-8")), False
    try:
        row = json.loads(text)
    except json.JSONDecodeError as error:
        return None, len(text[: error.pos].encode("utf-8")), unterminated
    if not isinstance(row, dict):
        return None, 0, False
    return row, None, False


def _fault(error: OSError) -> str:
    return f"{type(error).__name__} {getattr(error, 'winerror', None) or error.errno}: " + (
        error.strerror or str(error)
    )


def _is_file(path: Path, unreadable: dict[str, str]) -> bool:
    """Path.is_file(), but a file the OS itself reports as corrupted (WinError 1392 was seen on a
    coverage.json on 2026-10-13) is recorded as a finding instead of crashing the whole sweep."""
    try:
        return path.is_file()
    except OSError as error:
        unreadable[path.name] = _fault(error)
        return False


def _read(path: Path, unreadable: dict[str, str]) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError as error:
        unreadable[path.name] = _fault(error)
        return None


def scan_manifest(path: Path, unreadable: dict[str, str] | None = None) -> ManifestScan:
    unreadable = {} if unreadable is None else unreadable
    scan = ManifestScan()
    if not _is_file(path, unreadable) and path.name not in unreadable:
        return scan
    scan.present = True
    raw = _read(path, unreadable)
    if raw is None:
        return scan
    scan.nul_bytes = raw.count(b"\0")
    pieces = raw.split(b"\n")
    ends_with_newline = raw.endswith(b"\n") or not raw
    if ends_with_newline:
        pieces.pop()  # the empty piece after the final newline is not a line
    offset = 0
    for number, piece in enumerate(pieces, start=1):
        start, offset = offset, offset + len(piece) + 1
        if not piece.strip():
            continue
        scan.lines += 1
        unterminated = number == len(pieces) and not ends_with_newline
        row, bad_at, plain_cut = _judge_line(piece, unterminated)
        if row is not None:
            scan.parsed += 1
            scan.rows.append(row)
            continue
        scan.unparsed += 1
        scan.bad_line_shas.update(m.decode() for m in re.findall(rb"[0-9a-f]{64}", piece))
        if plain_cut:
            scan.torn_tail = True
            continue
        scan.mid_file_bad += 1
        if scan.first_damage_offset is None:
            scan.first_damage_offset = start + (bad_at or 0)
            scan.first_damage_line = number
    return scan


def _stem(name: str) -> str:
    """The hash part of a stored file name: '<stem>.html' -> '<stem>'."""
    return name.split(".")[0]


def _row_problem(row: dict) -> str | None:
    """Why this parsed row cannot be trusted as a record, or None."""
    for name in REQUIRED_FIELDS:
        value = row.get(name)
        if not isinstance(value, str) or not value.strip():
            return f"missing or empty {name}"
    try:
        datetime.fromisoformat(row["fetched_at"])
    except ValueError:
        return "fetched_at is not a date"
    if not SHA256.match(row["body_sha256"]):
        return "body_sha256 is not 64 hex characters"
    stored = row["stored_file"]
    if (
        Path(stored).name != stored
        or not BODY_NAME.match(stored)
        or not row["body_sha256"].startswith(_stem(stored))
    ):
        # The file name is (the start of) the hash, so a row naming a file that its own hash does
        # not begin is wrong.
        return "stored_file does not match body_sha256"
    return None


# --- directory --------------------------------------------------------------------------------


def _load_coverage(run_dir: Path, unreadable: dict[str, str]) -> tuple[bool | None, str | None]:
    """(in_progress, problem). in_progress is None when coverage.json cannot say."""
    path = run_dir / COVERAGE_FILENAME
    exists = _is_file(path, unreadable)
    if path.name in unreadable:
        return None, "coverage.json cannot be read, so it is unknown whether this run finished"
    if not exists:
        return None, "no coverage.json, so it is unknown whether this run finished"
    raw = _read(path, unreadable)
    if raw is None:
        return None, "coverage.json cannot be read, so it is unknown whether this run finished"
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None, "coverage.json is unreadable, so it is unknown whether this run finished"
    flag = data.get("in_progress") if isinstance(data, dict) else None
    return (flag if isinstance(flag, bool) else None), None


def _sha256(path: Path, unreadable: dict[str, str]) -> str | None:
    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as error:
        unreadable[path.name] = _fault(error)
        return None


def _parse_json_object(path: Path, unreadable: dict[str, str]) -> dict | None:
    raw = _read(path, unreadable)
    try:
        data = json.loads(raw.decode("utf-8")) if raw is not None else None
    except ValueError:  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        return None
    return data if isinstance(data, dict) else None


def verify_run(run_dir: Path, full_hash: bool = False) -> RunReport:
    report = RunReport(run_dir=run_dir)
    add = report.findings.append

    unreadable = report.unreadable
    in_progress, coverage_problem = _load_coverage(run_dir, unreadable)
    report.coverage_in_progress = in_progress
    if coverage_problem:
        report.notes.append(coverage_problem)
    # An ambiguous finding is damage only when the run says it finished.
    ambiguous = DAMAGED if in_progress is False else UNKNOWN

    # Manifest FIRST, directory second. The pipeline writes body, then sidecar, then the manifest
    # line, so reading in the opposite order means every row we read has its files listed below;
    # a file with no row is then at worst a response in flight.
    manifest_path = run_dir / MANIFEST_FILENAME
    scan = report.manifest = scan_manifest(manifest_path, unreadable)
    if scan.present:
        try:
            report.manifest_age_minutes = (time.time() - manifest_path.stat().st_mtime) / 60
        except OSError as error:
            unreadable[MANIFEST_FILENAME] = _fault(error)

    bodies: dict[str, Path] = {}
    sidecars: dict[str, Path] = {}  # keyed by the body name each one describes
    part_files = 0
    others: list[str] = []
    try:
        entries = sorted(run_dir.iterdir())
    except OSError as error:
        unreadable["(directory listing)"] = _fault(error)
        entries = []
    for entry in entries:
        name = entry.name
        if name in (MANIFEST_FILENAME, COVERAGE_FILENAME) or not _is_file(entry, unreadable):
            continue
        if name.endswith(".part"):
            part_files += 1
        elif name.endswith(".json") and BODY_NAME.match(name[: -len(".json")]):
            sidecars[name[: -len(".json")]] = entry
        elif BODY_NAME.match(name):
            bodies[name] = entry
        else:
            others.append(name)
    report.bodies = len(bodies)

    if not scan.present:
        if bodies or sidecars:
            add(Finding(DAMAGED, "manifest.jsonl is missing but the run holds stored files"))
        else:
            report.notes.append("empty run directory (nothing was stored)")
    else:
        if scan.mid_file_bad:
            where = (
                f"first damage at byte {scan.first_damage_offset} (line {scan.first_damage_line})"
            )
            add(
                Finding(
                    DAMAGED, f"{scan.mid_file_bad} manifest line(s) are not valid JSON; {where}"
                )
            )
        if scan.nul_bytes:
            add(Finding(DAMAGED, f"manifest contains {scan.nul_bytes} NUL byte(s)"))
        if scan.torn_tail:
            add(
                Finding(
                    ambiguous,
                    "manifest ends in a half-written line"
                    + (" (a live or killed run does this)" if ambiguous == UNKNOWN else ""),
                )
            )

    # Rows that parse but cannot serve as records.
    good_rows: dict[str, list[dict]] = {}
    problems: dict[str, list[str]] = {}
    for row in scan.rows:
        problem = _row_problem(row)
        if problem:
            problems.setdefault(problem, []).append(str(row.get("url")))
        else:
            good_rows.setdefault(row["stored_file"], []).append(row)
    for problem, urls in problems.items():
        add(Finding(DAMAGED, f"{len(urls)} manifest row(s): {problem}", urls[:SAMPLE_LIMIT]))

    # Sidecars.
    good_sidecars: set[str] = set()
    bad_sidecars: list[str] = []
    mismatched: list[str] = []
    for body_name, path in sidecars.items():
        data = _parse_json_object(path, unreadable)
        if data is None:
            bad_sidecars.append(body_name)
            continue
        report.sidecars_parsed += 1
        claim = data.get("body_sha256")
        if data.get("stored_file") != body_name or not (
            isinstance(claim, str) and claim.startswith(_stem(body_name))
        ):
            mismatched.append(path.name)
        else:
            good_sidecars.add(body_name)
    report.sidecars_unparsed = len(bad_sidecars)
    if bad_sidecars:
        # Sidecars are replaced atomically, so a live reader never sees a half-written one.
        add(
            Finding(
                DAMAGED,
                f"{len(bad_sidecars)} sidecar(s) do not parse as UTF-8 JSON",
                [f"{n}.json" for n in bad_sidecars[:SAMPLE_LIMIT]],
            )
        )
    if mismatched:
        add(
            Finding(
                DAMAGED,
                f"{len(mismatched)} sidecar(s) disagree with the body they sit beside "
                "(stored_file or body_sha256 differs from the file name)",
                mismatched[:SAMPLE_LIMIT],
            )
        )

    # Cross-checks.
    missing_for_rows = sorted(set(good_rows) - set(bodies))
    if missing_for_rows:
        count = sum(len(good_rows[n]) for n in missing_for_rows)
        add(
            Finding(
                DAMAGED,
                f"{count} manifest row(s) point at {len(missing_for_rows)} stored file(s) "
                "that are not on disk",
                missing_for_rows[:SAMPLE_LIMIT],
            )
        )
    no_row = sorted(set(bodies) - set(good_rows))
    if no_row and scan.present:
        named = [n for n in no_row if any(sha.startswith(_stem(n)) for sha in scan.bad_line_shas)]
        add(
            Finding(
                ambiguous,
                f"{len(no_row)} stored body/bodies have no manifest row "
                f"({len(named)} are named inside a damaged manifest line)"
                + (" (may be responses in flight)" if ambiguous == UNKNOWN else ""),
                no_row[:SAMPLE_LIMIT],
            )
        )
    no_body = sorted(set(sidecars) - set(bodies))
    if no_body:
        add(
            Finding(
                DAMAGED,
                f"{len(no_body)} sidecar(s) have no stored body",
                [f"{n}.json" for n in no_body[:SAMPLE_LIMIT]],
            )
        )
    no_sidecar = sorted(set(bodies) - set(sidecars))
    if no_sidecar:
        add(
            Finding(
                ambiguous,
                f"{len(no_sidecar)} stored body/bodies have no sidecar",
                no_sidecar[:SAMPLE_LIMIT],
            )
        )
    if part_files:
        report.notes.append(f"{part_files} stray .part file(s): an interrupted or in-flight write")
    if others:
        report.notes.append(f"{len(others)} unrecognised file(s), e.g. {others[:3]}")

    # Hashes. A body's name is its sha256, so re-hashing proves it is still the bytes we fetched.
    # Always done for bodies whose sidecar is unreadable (the recovery analysis needs it); the
    # rest only on request, because it reads every byte of the run.
    to_hash = set(bodies) if full_hash else {n for n in bad_sidecars if n in bodies}
    corrupt: set[str] = set()
    for name in sorted(to_hash):
        report.hashed += 1
        # A body the OS cannot read at all is as lost as one with the wrong hash. The bytes must
        # match the file name AND whatever full hash a manifest row claims for them.
        actual = _sha256(bodies[name], unreadable)
        claims = {row["body_sha256"] for row in good_rows.get(name, [])}
        if actual is None or not actual.startswith(_stem(name)) or claims - {actual}:
            corrupt.add(name)
    if corrupt:
        add(
            Finding(
                DAMAGED,
                f"{len(corrupt)} stored body/bodies do not match their sha256 file name",
                sorted(corrupt)[:SAMPLE_LIMIT],
            )
        )
    if unreadable:
        add(
            Finding(
                DAMAGED,
                f"{len(unreadable)} file(s) the operating system could not read; this is a "
                "disk or filesystem fault, not a crawler fault",
                [f"{n}: {e}" for n, e in sorted(unreadable.items())[:SAMPLE_LIMIT]],
            )
        )

    if bad_sidecars or scan.mid_file_bad or corrupt or missing_for_rows or no_body:
        report.recovery = _recovery(
            scan, bodies, good_rows, good_sidecars, bad_sidecars, corrupt, full_hash
        )

    severities = {f.severity for f in report.findings}
    if DAMAGED in severities:
        report.verdict = "DAMAGED"
    elif in_progress is True:
        report.verdict = "IN PROGRESS"
    elif UNKNOWN in severities:
        report.verdict = "UNKNOWN"
    # else CLEAN. With no coverage.json that only means "nothing is wrong with what is on disk";
    # the note above says we could not confirm the run finished.
    return report


def _recovery(
    scan: ManifestScan,
    bodies: dict[str, Path],
    good_rows: dict[str, list[dict]],
    good_sidecars: set[str],
    bad_sidecars: list[str],
    corrupt: set[str],
    full_hash: bool,
) -> list[str]:
    """What survives. A body is a usable record only if its bytes are intact AND something
    readable still says when and from where it was fetched."""
    lines: list[str] = []
    bad_present = [n for n in bad_sidecars if n in bodies]
    intact = [n for n in bad_present if n not in corrupt]
    lines.append(
        f"unreadable sidecars: {len(bad_sidecars)}. Their bodies: {len(bad_present)} on disk, "
        f"{len(intact)} hash-verified intact, {len(bad_present) - len(intact)} corrupt, "
        f"{len(bad_sidecars) - len(bad_present)} missing."
    )
    if full_hash:
        lines.append(
            f"all {len(bodies)} bodies were re-hashed: {len(corrupt)} corrupt in total "
            f"(corrupt bodies cannot be used and must be re-fetched)."
        )
    else:
        lines.append("bodies with a readable sidecar were NOT re-hashed (run with --hash).")

    # A record needs BOTH intact bytes and something readable that says when it was fetched. The
    # sidecar is unreadable for these bodies, so only a readable manifest row can supply the date.
    corrupt_bad = [n for n in bad_present if n in corrupt]
    usable = [n for n in intact if n in good_rows]
    undated = [n for n in intact if n not in good_rows]
    lines.append(
        f"of the {len(bad_present)} bodies behind unreadable sidecars: {len(usable)} are still "
        "usable (intact bytes, and fetched_at survives in a readable manifest row)."
    )
    lines.append(
        f"{len(undated)} have intact bytes but neither a readable manifest row nor a readable "
        "sidecar: their fetched_at is lost for good. Without a crawl date they cannot be cited, "
        "so these URLs must be re-fetched."
    )
    lines.append(
        f"{len(corrupt_bad)} have corrupt bytes (the hash no longer matches): the content is "
        f"gone whatever the manifest says ({len([n for n in corrupt_bad if n in good_rows])} still "
        "have a readable row, which only tells us which URL to re-fetch)."
    )
    rebuildable = sorted(n for n in good_sidecars if n not in good_rows)
    lines.append(
        f"a manifest row could be rebuilt from a readable sidecar for {len(rebuildable)} "
        "bodies that have no readable manifest row. Caveat: a sidecar describes only the FIRST "
        "URL that produced a body. A URL that got an already-stored body has a manifest row "
        "(duplicate: true) but no sidecar of its own, so if that row's line is damaged, the "
        "URL, its fetched_at and its link to the body are gone and it must be re-fetched."
    )
    lines.append(
        f"{scan.unparsed} damaged manifest line(s) cannot be counted as records: garbage can "
        "swallow line breaks, so the number of rows they held is unknown."
    )
    return lines


# --- finding runs -----------------------------------------------------------------------------


def find_runs(paths: list[Path]) -> list[Path]:
    """Expand arguments into run directories (data/raw/<domain>/<UTC timestamp>).

    A run is found by its name, not by holding a manifest, so a run whose manifest has vanished is
    still checked (and reported) instead of being skipped in silence.
    """
    runs: list[Path] = []
    for path in paths:
        if RUN_NAME.match(path.name) or (path / MANIFEST_FILENAME).is_file():
            runs.append(path)
        elif path.is_dir():
            runs.extend(find_runs(sorted(c for c in path.iterdir() if c.is_dir())))
    return runs


# --- output -----------------------------------------------------------------------------------


def format_report(report: RunReport) -> str:
    scan = report.manifest
    lines = [f"{report.run_dir.parent.name}/{report.run_dir.name}  [{report.verdict}]"]
    if report.coverage_in_progress is not None:
        age = report.manifest_age_minutes
        lines.append(
            f"  coverage.json: in_progress={str(report.coverage_in_progress).lower()}"
            + (f"; manifest last written {age:.0f} min ago" if age is not None else "")
        )
    if scan.present:
        first = (
            f"first damage at byte {scan.first_damage_offset} (line {scan.first_damage_line})"
            if scan.first_damage_offset is not None
            else "no mid-file damage"
        )
        lines.append(
            f"  manifest.jsonl: {scan.lines} lines, {scan.parsed} parse, {scan.unparsed} do not"
            f"{' (one is a half-written last line)' if scan.torn_tail else ''}, "
            f"{scan.nul_bytes} NUL bytes, {first}"
        )
    else:
        lines.append("  manifest.jsonl: MISSING")
    lines.append(
        f"  sidecars: {report.sidecars_parsed} parse, {report.sidecars_unparsed} do not; "
        f"{report.bodies} stored bodies; "
        + (
            f"{report.hashed} re-hashed"
            if report.hashed
            else "no body re-hashed (use --hash to verify sha256)"
        )
    )
    for note in report.notes:
        lines.append(f"  note: {note}")
    for finding in report.findings:
        lines.append(f"  {finding.severity.upper()}: {finding.message}")
        for sample in finding.samples:
            lines.append(f"      {sample}")
    if report.recovery:
        lines.append("  RECOVERY (report only; nothing was changed):")
        lines.extend(f"    - {text}" for text in report.recovery)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m crawler.verify_raw",
        description="Verify raw crawl runs. Read-only; exit 0 clean, 1 damaged, 3 not certifiable.",
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, help="run dirs or folders; default: raw root"
    )
    parser.add_argument(
        "--hash", action="store_true", help="re-hash every stored body against its sha256 name"
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # URLs in samples may be Nepali
        sys.stdout.reconfigure(encoding="utf-8")

    paths = args.paths or [raw_root()]
    missing = [p for p in paths if not p.is_dir()]
    if missing:
        print(f"error: not a directory: {missing[0]}", file=sys.stderr)
        return 2
    runs = find_runs(paths)
    if not runs:
        print("error: no run directories found", file=sys.stderr)
        return 2

    started = time.perf_counter()
    reports = []
    for run in runs:
        try:
            report = verify_run(run, full_hash=args.hash)
        except OSError as error:  # last resort: one unreadable run must not hide the others
            report = RunReport(run_dir=run, verdict="DAMAGED")
            report.findings.append(Finding(DAMAGED, f"verification aborted: {_fault(error)}"))
        reports.append(report)
        print(format_report(report))
    counts = {}
    for report in reports:
        counts[report.verdict] = counts.get(report.verdict, 0) + 1
    summary = ", ".join(f"{n} {v}" for v, n in sorted(counts.items()))
    print(f"\n{len(reports)} run(s): {summary}  ({time.perf_counter() - started:.1f}s)")
    if counts.get("DAMAGED"):
        return 1
    return 0 if set(counts) == {"CLEAN"} else 3


if __name__ == "__main__":
    sys.exit(main())
