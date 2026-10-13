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

A DIFFERENT MECHANISM FOR A KILLED RUN: RECONSTRUCT, DON'T RESUME
-----------------------------------------------------------------
Everything above stands: a killed job's Scrapy state is never resumed, and `resume_job` still
refuses it. What `reconstruct_job` below offers is NOT a way around that refusal. It never opens
the dead queue or the dead seen-set. It moves the dead state aside, makes a brand-new JOBDIR with
the same name, and fills it with one thing: a seen-set built from the manifest, which is the one
record that survived. The crawl is then seeded with a frontier worked out from the stored pages
(crawler/frontier.py, which lists exactly what that can and cannot know). The pages land in the
same raw run, and the coverage report says so (`resume.kind == "reconstructed_frontier"`).

Pure Python, no Scrapy import, so tests and tools can use it without a crawl.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from crawler.pipelines import raw_root, run_dir_name

JOB_FILENAME = "saral-job.json"
# Written by Scrapy's scheduler on a CLEAN close only; its absence proves the queue was not saved.
QUEUE_STATE_FILE = Path("requests.queue") / "active.json"
MANIFEST_FILENAME = "manifest.jsonl"
COVERAGE_FILENAME = "coverage.json"

# How long a run's manifest and coverage.json must have been silent before we believe its process
# is dead. A job marked "running" is either killed or STILL RUNNING, and rebuilding the frontier of
# a live crawl would corrupt it, so this is the only evidence we have. CHOSEN, NOT MEASURED: a live
# crawl writes the manifest on every response and a snapshot at least every 30 s of activity; the
# slowest gaps we know of are a 60 s AutoThrottle delay or a 30 s timeout retried 3 times, a few
# minutes at most. 15 minutes is a comfortable multiple. (Windows also refuses to move a state
# directory a live process holds open, a second, accidental guard.)
MIN_IDLE_SECONDS = 15 * 60
# Scrapy's duplicate filter stores each fingerprint as a 2-byte big-endian length + the bytes.
# That file format is a Scrapy implementation detail; tests/test_crawler_frontier.py loads our file
# through Scrapy's real RFPDupeFilter, so a Scrapy change turns a test red instead of silently
# re-downloading every page.
SEEN_FILE = "requests.seen"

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
    # True when the frontier was reassembled from the manifest after a hard kill, rather than a
    # saved queue being continued. Implies resumed.
    reconstructed: bool = False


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
            "would fetch nothing and report a finished crawl. This refusal stands. If the "
            "process really is dead, `-a reconstruct_from=<run>` starts a FRESH crawl from a "
            "frontier rebuilt out of the stored pages (it does not revive this job's queue; "
            "preview it with `python -m crawler.frontier`). Otherwise start a new run."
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


def begin_resumed_report(raw_run: Path, job: Job, frontier_facts: dict | None = None) -> dict:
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

    `frontier_facts` is given only for a RECONSTRUCTED resume (see reconstruct_job). The block's
    `kind` then reads "reconstructed_frontier" instead of "graceful", so a reader of coverage.json
    can tell a continued queue from a reassembled one.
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
    baseline = {
        "kind": "reconstructed_frontier" if frontier_facts is not None else "graceful",
        "frontier_reconstructed": frontier_facts is not None,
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
    if frontier_facts is not None:
        baseline["frontier"] = frontier_facts
        baseline["frontier_note"] = RECONSTRUCTED_NOTE
    return baseline


RECONSTRUCTED_NOTE = (
    "The previous process was killed, so its queue was lost. This run's frontier was "
    "RECONSTRUCTED (not recovered) by replaying the stored pages and collecting every URL they "
    "link to that is not in the manifest (crawler/frontier.py). It holds only what is "
    "discoverable from stored pages, under today's parser, host policy and depth limit. The dead "
    "process's counters (failures, oversize, refused, dropped, discovery) are gone. A URL that "
    "failed, was too big or was refused before the kill looks identical to one never tried, so "
    "it was queued again. A finish is therefore nothing_left_in_reconstructed_frontier, never "
    "nothing_left_to_fetch."
)


def check_reconstructable(
    domain: str,
    run_name: str,
    root: Path | None = None,
    raw: Path | None = None,
    now: float | None = None,
) -> dict | None:
    """Raise JobDirError unless `run_name` is a dead run we may rebuild a frontier for.

    Returns the dead job's record (None if its state directory is gone). Changes nothing. Cheap,
    so callers run it BEFORE the slow replay, and reconstruct_job runs it again.
    """
    root = root or state_root()
    raw = raw or raw_root()
    if not _RUN_NAME_RE.match(run_name):
        raise JobDirError(
            f"reconstruct_from={run_name!r} is not a run name. Use the folder name of the raw "
            "run, e.g. 2026-10-13T064131Z."
        )
    raw_run = raw / domain / run_name
    if not (raw_run / MANIFEST_FILENAME).is_file():
        raise JobDirError(
            f"{raw_run / MANIFEST_FILENAME} does not exist, so there are no stored pages to "
            f"rebuild a frontier from (is {run_name} a {domain} run?). Refusing."
        )
    path = root / domain / run_name
    meta = None
    if path.is_dir():
        meta = _read_meta(path)
        if meta.get("domain") != domain or meta.get("run_name") != run_name:
            raise JobDirError(
                f"{path} says it belongs to domain {meta.get('domain')!r}, run "
                f"{meta.get('run_name')!r}; you asked about {domain!r}, run {run_name!r}. Refusing."
            )
        status = meta.get("status")
        if status == FINISHED:
            raise JobDirError(
                f"Run {run_name} finished cleanly: its frontier was empty, so there is nothing "
                "to rebuild. Start a new run instead."
            )
        if status == INTERRUPTED and (path / QUEUE_STATE_FILE).is_file():
            raise JobDirError(
                f"Run {run_name} stopped CLEANLY and its queue was saved. Continue it with "
                f"-a resume={run_name}: that loses nothing, whereas reconstruct_from= only "
                "guesses the frontier from the stored pages."
            )
    # Marked running, interrupted without a queue, or no state at all: killed, as far as the disk
    # can say. But "running" also describes a crawl that is going on right now.
    times = [
        p.stat().st_mtime
        for p in (raw_run / MANIFEST_FILENAME, raw_run / COVERAGE_FILENAME)
        if p.is_file()
    ]
    idle = (now if now is not None else time.time()) - max(times)
    if idle < MIN_IDLE_SECONDS:
        raise JobDirError(
            f"Run {run_name} wrote to its manifest or coverage.json {int(idle)} s ago (under "
            f"{MIN_IDLE_SECONDS // 60} minutes). It may STILL BE RUNNING, and rebuilding the "
            "frontier of a live crawl would corrupt it. If it really is dead, wait and retry."
        )
    return meta


def reconstruct_job(
    domain: str,
    run_name: str,
    seen_keys: Iterable[str],
    root: Path | None = None,
    raw: Path | None = None,
    now: float | None = None,
) -> Job:
    """A brand-new JOBDIR for a killed run, pre-loaded with the pages it had already fetched.

    The dead run's state directory (if any) is moved to `<run>.dead-N`, never reused and never
    deleted: Scrapy would otherwise open its half-written queue and seen-set as if they were
    good, the exact trap this module exists to prevent. The new directory takes the run's name so
    the raw run and its crawl state still pair up by eye, and the crawl appends to the same raw
    run. `seen_keys` are hex request fingerprints (crawler.replay.url_key); they become the
    duplicate filter's starting set, which is what stops fetched pages being fetched again.
    """
    root = root or state_root()
    old_meta = check_reconstructable(domain, run_name, root, raw, now)
    path = root / domain / run_name
    archived = None
    if path.is_dir():
        n = 1
        while (root / domain / f"{run_name}.dead-{n}").exists():
            n += 1
        archived = f"{run_name}.dead-{n}"
        try:
            os.replace(path, root / domain / archived)
        except OSError as error:  # on Windows: a live process still holds files in there
            raise JobDirError(
                f"Could not move the old crawl state {path} aside ({error}). Is that crawl still "
                "running? Nothing was changed."
            ) from error
    path.mkdir(parents=True)
    with (path / SEEN_FILE).open("wb") as handle:
        for key in seen_keys:
            fingerprint = bytes.fromhex(key)
            handle.write(len(fingerprint).to_bytes(2, "big") + fingerprint)
    segment = int((old_meta or {}).get("segment", 1)) + 1
    _write_meta(
        path,
        {
            "schema_version": 1,
            "domain": domain,
            "run_name": run_name,
            "status": RUNNING,
            "segment": segment,
            "reconstructed_frontier": True,
            "dead_state_moved_to": archived,
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        },
    )
    return Job(
        domain=domain,
        run_name=run_name,
        path=path,
        resumed=True,
        segment=segment,
        reconstructed=True,
    )
