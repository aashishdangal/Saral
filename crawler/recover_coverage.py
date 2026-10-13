"""Rebuild the best honest coverage.json for a crawl that died without writing one.

    python -m crawler.recover_coverage data\\raw\\<domain>\\<run>            # write coverage.json
    python -m crawler.recover_coverage data\\raw\\<domain>\\<run> --dry-run  # print it, write nothing
    python -m crawler.recover_coverage data\\raw\\<domain>\\<run> --force    # replace an existing one

Why this exists: coverage.json used to be written only when the spider closed, and a hard kill
(SIGKILL, the OOM killer) skips that. data/raw/nepalpolice.gov.np/2026-10-13T064131Z was left with
759 manifest rows, 190 MB of pages and no report, so nothing downstream could tell whether the
crawl finished, hit its budget or died. New crawls now write snapshots (crawler/crawl_report.py);
this tool is for the runs that predate them or lost even those.

THE RULE THIS FILE EXISTS TO KEEP: UNKNOWN IS NOT A NEGATIVE CLAIM
------------------------------------------------------------------
The manifest records what was fetched. It cannot record what the dead process knew only in memory:
which requests the budget refused, which responses were too big to store (`oversize`), how many
links discovery found, how many links Scrapy dropped for depth or as already seen, how many requests failed, what the config was.
A reconstruction therefore writes those as `null`:

    budget_exhausted: null      not false. `false` asserts "we were NOT cut short", which a
                                reconstruction cannot know; the process may well have hit its budget.
    refused_by_budget, oversize.*, dropped.*, discovery.*, failures.*, requests.*, config,
                                max_requests: null
                                not 0. `0` asserts "none happened"; the counts died with the process.
    stopped_because: "unknown_process_died"

It fills in only what the manifest proves: pages_fetched, responses_by_status, soft_200, seeds
answered (and their statuses), the fetched count per priority class, and the first and last
`fetched_at`. Even those are "as stored": the response in flight at the moment of the kill never
reached the manifest, and a half-written last line is skipped and counted, not guessed at.

This follows the codebase's existing spirit: `dropped` is already `null` rather than `0` when
Scrapy's stats are unavailable, and the 008b detector reports "no evidence found", never "clean".

It never touches the manifest or any stored page. It writes one file, coverage.json, atomically,
and refuses to replace an existing one unless --force is given. No network.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from crawler.crawl_report import COVERAGE_FILENAME, SCHEMA_NOTES, SCHEMA_VERSION, write_report
from crawler.priority import PRIORITY_CLASSES, priority_class

MANIFEST_FILENAME = "manifest.jsonl"
STOPPED_BECAUSE = "unknown_process_died"

# Every field this tool leaves null because the manifest cannot say. Written into the report
# (`reconstruction.unknown_fields`) so a reader does not have to guess which nulls are deliberate,
# and checked against the real report by a test so the list cannot drift from the code.
UNKNOWN_FIELDS = (
    "started_at",
    "ended_at",
    "close_reason",
    "budget_exhausted",
    "max_requests",
    "requests.counted_against_budget",
    "requests.robots_txt",
    "requests.refused_by_budget",
    "refused_sample",
    "oversize.total",
    "oversize.limit_bytes",
    "oversize.sample",
    "resume",
    "seeds.total",
    "failures.total",
    "failures.by_reason",
    "failures.sample_urls",
    "dropped.by_depth",
    "dropped.offsite",
    "dropped.already_seen",
    "discovery.documents_scanned",
    "discovery.links_found.total",
    "discovery.links_found.by_source",
    "discovery.links_followed",
    "discovery.rejected_by_host_policy",
    "discovery.payload.pages_with_payload",
    "discovery.payload.chunks",
    "discovery.payload.decoded_chars",
    "priority_classes.<class>.requests",
    "priority_classes.<class>.refused",
    "config",
)


class RecoveryError(Exception):
    """Nothing was written; the message says why and what to do."""


def _read_manifest(path: Path) -> tuple[list[dict], int]:
    """(rows, unreadable_line_count). A kill can leave a truncated last line; skip, never guess."""
    rows: list[dict] = []
    unreadable = 0
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                unreadable += 1
                continue
            if isinstance(row, dict):
                rows.append(row)
            else:
                unreadable += 1
    return rows, unreadable


def _timestamp(value) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def reconstruct(run_dir: Path, now: datetime | None = None) -> dict:
    """Build the report dict from run_dir/manifest.jsonl. Raises RecoveryError if it cannot."""
    manifest = run_dir / MANIFEST_FILENAME
    if not manifest.is_file():
        raise RecoveryError(
            f"{run_dir} has no {MANIFEST_FILENAME}; this is not a raw run directory."
        )
    rows, unreadable = _read_manifest(manifest)

    statuses: Counter = Counter()
    seed_statuses: Counter = Counter()
    fetched_by_class: Counter = Counter()
    soft_200 = 0
    seed_rows = 0
    host: str | None = None
    moments: list[tuple[datetime, str]] = []
    for row in rows:
        statuses[str(row.get("status"))] += 1
        soft_200 += row.get("soft_200") is True
        url = row.get("url") or ""
        # The manifest `url` is the URL as requested, the one the live tracker classified.
        fetched_by_class[priority_class(url)] += 1
        if row.get("discovered_via") == "seed":
            seed_rows += 1
            seed_statuses[str(row.get("status"))] += 1
            host = host or urlparse(url).hostname
        moment = _timestamp(row.get("fetched_at"))
        if moment is not None:
            moments.append((moment, row["fetched_at"]))

    first = min(moments)[1] if moments else None
    last = max(moments)[1] if moments else None
    written_at = (now or datetime.now(UTC)).astimezone(UTC).isoformat()

    return {
        "schema_version": SCHEMA_VERSION,
        # data/raw/<domain>/<run>: the directory name is the domain (the pipeline makes it so).
        "domain": run_dir.resolve().parent.name,
        "host": host,
        "started_at": None,
        "ended_at": None,
        "written_at": written_at,
        "close_reason": None,
        "stopped_because": STOPPED_BECAUSE,
        "in_progress": False,
        "reconstructed": True,
        # Known only when the manifest holds a seed row. With none, the run may simply have died
        # before its first answer, so "no seed answered" is NOT claimed either: null.
        "outage": False if seed_rows else None,
        "seed_answered": True if seed_rows else None,
        "budget_exhausted": None,
        "max_requests": None,
        "requests": {"counted_against_budget": None, "robots_txt": None, "refused_by_budget": None},
        "refused_sample": None,
        # Oversize responses are refused before they are stored, so the manifest cannot show them:
        # unknown, not zero. (A zero here would say "nothing was too big" about a run that died.)
        "oversize": {"total": None, "limit_bytes": None, "sample": None},
        "resume": None,
        "pages_fetched": len(rows),
        "responses_by_status": dict(statuses),
        "soft_200": soft_200,
        "seeds": {"total": None, "answered": seed_rows, "statuses": dict(seed_statuses)},
        "failures": {"total": None, "by_reason": None, "sample_urls": None},
        "dropped": {"by_depth": None, "offsite": None, "already_seen": None},
        # What the dead process's discovery had found is gone with it. Null, not 0: a 0 here would
        # say "found nothing", which is exactly the claim stopped_because="no_links_discovered"
        # makes, and a reconstruction must never be able to make it by accident.
        "discovery": {
            "documents_scanned": None,
            "links_found": {"total": None, "by_source": None},
            "links_followed": None,
            # Null as a whole: the hosts the dead process rejected died with it. A zero total here
            # would say "the host policy threw nothing away", the claim this field exists to test.
            "rejected_by_host_policy": None,
            "payload": {"pages_with_payload": None, "chunks": None, "decoded_chars": None},
        },
        "priority_classes": {
            name: {"requests": None, "fetched": fetched_by_class[name], "refused": None}
            for name in PRIORITY_CLASSES
        },
        "config": None,
        "reconstruction": {
            "source": MANIFEST_FILENAME,
            "run_directory_name": run_dir.resolve().name,
            "manifest_rows": len(rows),
            "unreadable_manifest_lines": unreadable,
            "first_fetched_at": first,
            "last_fetched_at": last,
            "unknown_fields": list(UNKNOWN_FIELDS),
            "note": (
                "Counts are what reached manifest.jsonl; a response in flight when the process "
                "died is not in it. Every null is UNKNOWN (the process's in-memory counters died "
                "with it), not zero and not false. last_fetched_at is only a lower bound on when "
                "the process died. This run may or may not have hit its budget."
            ),
        },
        "schema_notes": SCHEMA_NOTES,
    }


def _describe_existing(target: Path) -> str:
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "an unreadable coverage.json"
    if data.get("in_progress"):
        return (
            f"an in-progress snapshot written at {data.get('written_at')} (a crawl that was "
            "killed leaves exactly this; its counters are more complete than a reconstruction)"
        )
    return f"a report with stopped_because={data.get('stopped_because')!r}"


def recover(run_dir: Path, force: bool = False, dry_run: bool = False) -> tuple[dict, Path | None]:
    """Reconstruct, and write unless dry_run. Returns (report, path written or None)."""
    target = run_dir / COVERAGE_FILENAME
    if target.exists() and not force and not dry_run:
        raise RecoveryError(
            f"{target} already exists ({_describe_existing(target)}). Not overwriting it. "
            "Pass --force to replace it with a reconstruction."
        )
    report = reconstruct(run_dir)
    if dry_run:
        return report, None
    return report, write_report(run_dir, report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m crawler.recover_coverage",
        description="Rebuild coverage.json for a crawl run that died before writing one.",
    )
    parser.add_argument("run_dir", type=Path, help="data/raw/<domain>/<run timestamp>")
    parser.add_argument("--force", action="store_true", help="replace an existing coverage.json")
    parser.add_argument("--dry-run", action="store_true", help="print the report, write nothing")
    args = parser.parse_args(argv)

    if not args.run_dir.is_dir():
        print(f"error: {args.run_dir} is not a directory", file=sys.stderr)
        return 2
    try:
        report, written = recover(args.run_dir, force=args.force, dry_run=args.dry_run)
    except RecoveryError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if written is None:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        info = report["reconstruction"]
        print(f"Wrote {written}")
        print(
            f"  {report['pages_fetched']} manifest rows, {info['unreadable_manifest_lines']} "
            f"unreadable; first fetch {info['first_fetched_at']}, last {info['last_fetched_at']}"
        )
        print(
            "  stopped_because = unknown_process_died; budget_exhausted, refused_by_budget, "
            "dropped.* and failures.* are null (UNKNOWN, not zero and not false)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
