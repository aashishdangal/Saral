"""Where a crawl keeps its unfinished work (Scrapy's JOBDIR), and the rules for resuming it.

Why a JOBDIR at all (hardening, not a diagnosed fix). Without one, Scrapy keeps the whole frontier
(every queued Request) and the "already seen" set in RAM. The moha run reported 12,661 URLs dropped
by the depth-5 limit, and the default depth is now 7, so that frontier grows with the site. A
JOBDIR swaps the in-memory queue for a disk-backed one (and writes the seen-set to disk), which
bounds that part of memory. We have NOT shown it was what exhausted memory when the nepalpolice
crawl was killed: that kill came from Claude Code's background-process reaper, whose own note says
it says nothing about the command's memory use. This is an unbounded exposure being closed.

THE TRAP: ACCIDENTAL RESUME
---------------------------
Scrapy resumes automatically whenever JOBDIR already holds state. Our run directories are
timestamped, so a JOBDIR keyed only by domain would let a NEW crawl silently pick up an OLD
frontier and write those pages into the new run directory: a manifest that is a blend of two
crawls and a coverage report that describes neither. Three rules prevent it:

  1. A fresh run ALWAYS gets a brand-new directory named after its own run timestamp, and refuses
     to start if that directory already exists (mkdir with exist_ok=False). It can never inherit.
  2. Resuming is explicit: `-a resume=<run name>`, nothing else. The run name is validated, the
     saved state must belong to the SAME domain, and the matching raw run directory must exist.
  3. A JOBDIR set from outside (-s JOBDIR=..., a settings file) is refused, because it would
     bypass rules 1 and 2 (the pages would land in a new raw run while an old frontier resumed).

WHAT CAN ACTUALLY BE RESUMED (verified, not assumed)
----------------------------------------------------
Scrapy writes the file that names its queue buckets (requests.queue/active.json) and the queue's
size header ONLY WHEN THE CRAWL CLOSES CLEANLY. So:

    graceful stop (Ctrl-C once, CLOSESPIDER_*, a normal finish)  -> resumable
    hard kill (SIGKILL / TerminateProcess / OOM killer / reaper) -> the queue is NOT recoverable

A hard-killed JOBDIR still has files in it, and Scrapy would happily open it, find an empty
frontier and report a "finished" crawl of nothing. So each job records its own status in
saral-job.json (running -> finished | interrupted, written when the spider closes) and a resume is
refused unless the status is "interrupted". A job still marked "running" was killed (or is STILL
RUNNING in another window); either way resuming it is wrong, and the message says so. A job that
"finished" had an empty frontier: there is nothing to resume, start a new run.

WHERE IT LIVES
--------------
    <data>/crawl_state/<domain>/<run name>/        (sibling of data/raw; SARAL_STATE_DIR overrides)

Not inside data/raw/<domain>/<run>/ on purpose. Steps 006-010b read that directory as a contract
(manifest.jsonl plus <sha>.<ext> files); pickled requests and a seen-set are not crawled data, and
nothing downstream should ever have to know to skip them. Raw data is permanent and untouchable;
crawl state is disposable bookkeeping that can be deleted once a run has finished. The name is the
raw run's name, so the pair is easy to match by eye. (`crawl_state/` and `data/` are gitignored.)

Pure Python, no Scrapy import, so tests and tools can use it without a crawl.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from crawler.pipelines import raw_root, run_dir_name

JOB_FILENAME = "saral-job.json"
# Written by Scrapy's scheduler on a CLEAN close only; its absence proves the queue was not saved.
QUEUE_STATE_FILE = Path("requests.queue") / "active.json"
MANIFEST_FILENAME = "manifest.jsonl"
COVERAGE_FILENAME = "coverage.json"

RUNNING = "running"
INTERRUPTED = "interrupted"
FINISHED = "finished"

# Exactly what pipelines.run_dir_name produces. Checked on resume so a hand-typed value can never
# be a path ("..\\other") that points somewhere else.
_RUN_NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{6}Z$")


class JobDirError(RuntimeError):
    """The crawl state is not safe to start or resume from; the message says why and what to do."""


@dataclass(frozen=True)
class Job:
    domain: str
    run_name: str  # also the name of the raw run directory
    path: Path  # what Scrapy gets as JOBDIR
    resumed: bool
    segment: int  # 1 for a fresh run, 2 for its first resume, ...


def state_root(raw: Path | None = None) -> Path:
    configured = os.getenv("SARAL_STATE_DIR")
    if configured:
        return Path(configured)
    return (raw or raw_root()).parent / "crawl_state"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _write_meta(path: Path, meta: dict) -> None:
    # Temp name then rename (as write_report does): a kill mid-write must never leave a truncated
    # file that the next resume would read as "no status".
    target = path / JOB_FILENAME
    part = target.with_name(target.name + ".part")
    part.write_text(
        json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    os.replace(part, target)


def _read_meta(path: Path) -> dict:
    target = path / JOB_FILENAME
    try:
        meta = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise JobDirError(
            f"{path} has no readable {JOB_FILENAME}, so we cannot tell which crawl it belongs to "
            "or how it ended. Refusing to resume from it; start a fresh run instead."
        ) from error
    if not isinstance(meta, dict):
        raise JobDirError(f"{target} is not a job record. Refusing to resume from it.")
    return meta


def start_new_job(domain: str, now: datetime, root: Path | None = None) -> Job:
    """A fresh, empty JOBDIR for this run. Never reuses an existing directory."""
    root = root or state_root()
    run_name = run_dir_name(now)
    path = root / domain / run_name
    try:
        # exist_ok=False is the whole point: "fresh" must mean "nothing here yet".
        path.mkdir(parents=True)
    except FileExistsError as error:
        raise JobDirError(
            f"{path} already exists, so this would not be a fresh run (two crawls of {domain} "
            "started in the same second?). Not reusing it: Scrapy would resume whatever it "
            "holds. Wait a moment and start again, or resume it explicitly with -a "
            f"resume={run_name}."
        ) from error
    _write_meta(
        path,
        {
            "schema_version": 1,
            "domain": domain,
            "run_name": run_name,
            "status": RUNNING,
            "segment": 1,
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        },
    )
    return Job(domain=domain, run_name=run_name, path=path, resumed=False, segment=1)


def resume_job(
    domain: str, run_name: str, root: Path | None = None, raw: Path | None = None
) -> Job:
    """Validate an explicit resume request and mark the job running again.

    Every check that can refuse runs BEFORE anything is changed on disk.
    """
    root = root or state_root()
    raw = raw or raw_root()
    if not _RUN_NAME_RE.match(run_name):
        raise JobDirError(
            f"resume={run_name!r} is not a run name. Use the folder name of the raw run, "
            "e.g. 2026-10-13T064131Z."
        )
    path = root / domain / run_name
    if not path.is_dir():
        owners = sorted(p.parent.name for p in root.glob(f"*/{run_name}") if p.is_dir())
        if owners:
            raise JobDirError(
                f"Run {run_name} belongs to {', '.join(owners)}, not to {domain}. Refusing to "
                f"resume it as {domain}: that would mix two sites' pages into one run."
            )
        raise JobDirError(f"No saved crawl state for {domain} run {run_name} (looked in {path}).")

    meta = _read_meta(path)
    if meta.get("domain") != domain or meta.get("run_name") != run_name:
        raise JobDirError(
            f"{path} says it belongs to domain {meta.get('domain')!r}, run {meta.get('run_name')!r}"
            f"; you asked to resume {domain!r}, run {run_name!r}. Refusing."
        )
    status = meta.get("status")
    if status == FINISHED:
        raise JobDirError(
            f"Run {run_name} already finished: its frontier is empty, so there is nothing to "
            "resume (a run that stopped at its budget also drained its queue by refusing it). "
            "Start a new run instead."
        )
    if status != INTERRUPTED:
        raise JobDirError(
            f"Run {run_name} is marked {status!r}, not 'interrupted'. Either that crawl is STILL "
            "RUNNING (resuming would corrupt it), or it was killed hard. Scrapy saves its queue "
            "only on a clean close, so a killed crawl's frontier cannot be recovered and a resume "
            "would fetch nothing and report a finished crawl. Start a new run, or use "
            "`python -m crawler.replay` to list what the dead run had not fetched yet."
        )
    if not (path / QUEUE_STATE_FILE).is_file():
        raise JobDirError(
            f"Run {run_name} is marked interrupted but {QUEUE_STATE_FILE} is missing, so its "
            "queue was not saved. Refusing: a resume would silently start from an empty queue."
        )
    raw_run = raw / domain / run_name
    if not (raw_run / MANIFEST_FILENAME).is_file():
        raise JobDirError(
            f"The saved state exists but {raw_run / MANIFEST_FILENAME} does not, so there is no "
            "raw run to continue. Refusing to start a new raw run on top of an old frontier."
        )

    segment = int(meta.get("segment", 1)) + 1
    meta.update(status=RUNNING, segment=segment, updated_at=_now_iso())
    _write_meta(path, meta)
    return Job(domain=domain, run_name=run_name, path=path, resumed=True, segment=segment)


def mark_status(job: Job, status: str) -> None:
    """Record how this process ended (called from spider.closed). A hard kill never gets here,
    which is exactly how a killed job is told apart from an interrupted one."""
    meta = _read_meta(job.path)
    meta.update(status=status, updated_at=_now_iso())
    _write_meta(job.path, meta)


def begin_resumed_report(raw_run: Path, job: Job) -> dict:
    """Keep the earlier coverage report, and return the baselines a resumed tracker starts from.

    A coverage report counts ONE process. If the resumed process wrote over coverage.json the
    earlier process's numbers would vanish and the file would describe only the tail of the run,
    so the old one is moved to coverage.segment-N.json first (never deleted). Two baselines are
    taken from the manifest, which is the one record that outlives a killed process:
      - seeds already answered, so a resumed run (whose seeds are filtered as already seen) is
        not reported as an OUTAGE;
      - rows already stored, charged against the budget as a lower bound on requests spent, so a
        resume cannot hand out a second full budget. (A lower bound: robots.txt fetches and
        retries are not in the manifest.)
    """
    # Local import: recover_coverage pulls in Scrapy via crawl_report; start_new_job should not.
    from crawler.recover_coverage import _read_manifest

    existing = raw_run / COVERAGE_FILENAME
    taken = sorted(raw_run.glob("coverage.segment-*.json"))
    if existing.is_file():
        os.replace(existing, raw_run / f"coverage.segment-{len(taken) + 1}.json")
    previous = sorted(p.name for p in raw_run.glob("coverage.segment-*.json"))

    rows, _unreadable = _read_manifest(raw_run / MANIFEST_FILENAME)
    seeds = sum(1 for row in rows if row.get("discovered_via") == "seed")
    return {
        "segment": job.segment,
        "previous_reports": previous,
        "manifest_rows_before": len(rows),
        "seeds_answered_before": seeds,
        "budget_carried_over": len(rows),
        "note": (
            "This report covers the process that ran after the resume. Counters are that "
            "process's own; seeds.answered includes seeds answered before; the budget already "
            "spent is carried over from the manifest (a lower bound). The whole run is the "
            "manifest; earlier processes' reports are in previous_reports."
        ),
    }
