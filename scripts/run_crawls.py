r"""Run every Phase 1 crawl concurrently, bounded by one wall-clock deadline.

WHY THIS EXISTS
---------------
The first Phase 1 crawl was run one site at a time. That is the slowest possible arrangement and
it is slow for a reason that has nothing to do with being polite: a crawler at 1 request / 2 s
spends almost all of its wall-clock time *waiting*. Fifteen sites waiting one after another take
fifteen times longer than fifteen sites waiting at the same time, and the servers cannot tell the
difference, because each one is still being asked once every 2 s (or 10 s).

MEASURED, not assumed (2026-10-15): a 60 s run of nepalpassport.gov.np made 29 requests to
nepalpassport.gov.np -- one per 2.03 s, exactly the configured floor -- and 17 requests to its
asset host verification1.nepalpassport.gov.np in the same window. Two hosts, two independent
delay budgets. Scrapy meters DOWNLOAD_DELAY per domain, so running different domains in parallel
does not make any single server's rate go up.

THE ONE WAY PARALLELISM COULD BREAK POLITENESS
----------------------------------------------
If two sites share a host, running them at the same time doubles that host's rate. Today
donidcr.gov.np and dotm.gov.np both pull documents from giwmscdnone.gov.np. So lanes are computed
by *shared host*, not written down: sites that touch a common host go in one lane and run one
after another. A site added to sites.toml later that shares a host with an existing site is
grouped automatically, instead of quietly hammering a CDN that nobody remembered.

HOW THE NIGHT IS BOUNDED
------------------------
Every spider is launched with -s CLOSESPIDER_TIMEOUT. crawler/jobdir.py is explicit that a
graceful stop (CLOSESPIDER_*) leaves a resumable job while a hard kill does not, so a run that
hits the deadline closes cleanly, writes its coverage.json, and can be resumed another night.
JOBDIR is never passed: jobdir.py refuses an externally supplied one, and it is right to.

Run:
    .venv\Scripts\python.exe scripts/run_crawls.py --dry-run
    .venv\Scripts\python.exe scripts/run_crawls.py --deadline 12h --max-parallel 8

CONTINUING, NOT RESTARTING
--------------------------
A site that was stopped still has its pages on disk, and restarting it from the seed re-fetches
every one of them at that site's own Crawl-delay -- hours of requests to learn nothing. With
--reconstruct-from <run> each spider instead continues that run and appends to the same run
directory, so the window is spent only on URLs we do not have:

    .venv\Scripts\python.exe scripts/run_crawls.py --deadline 6h \
        --reconstruct-from 2026-10-16T165127Z --only nepalpolice.gov.np customs.gov.np

Per site, the mechanism is whichever one that site's state on disk allows -- `resume=` for a
run that stopped cleanly and saved its queue, `reconstruct_from=` for one that was hard-killed.
crawler/jobdir.py refuses the wrong one, and refusing it kills that spider in seconds, so the
choice is made here from the disk rather than left to the operator to remember per site.

Preview one site's rebuilt frontier first; it writes nothing:
    .venv\Scripts\python.exe -m crawler.frontier <domain> data\raw\<domain>\<run>

Launch it from your OWN terminal, not from inside an agent or IDE task runner. The nepalpolice
run was hard-killed by a background-process memory reaper, and a hard kill is the one ending that
cannot be resumed.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import re
import subprocess
import sys
import time
import tomllib
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Imported after the sys.path line above: scripts/ is not a package, so the repo root has to
# be on the path before crawler/ can be found. raw_root() is the one thing shared with the
# crawler here, and crawler/pipelines.py is pure stdlib, so this pulls in no Scrapy.
from crawler.jobdir import (
    INTERRUPTED,
    JOB_FILENAME,
    QUEUE_STATE_FILE,
    JobDirError,
    check_reconstructable,
    state_root,
)
from crawler.pipelines import raw_root

REPO = Path(__file__).resolve().parent.parent
SITES_TOML = REPO / "crawler" / "sites.toml"
# A spider needs enough time to fetch robots.txt and make progress worth recording. Below this
# the run would cost a server two requests and tell us nothing, so the site is skipped instead.
# CHOSEN, NOT MEASURED.
MIN_USEFUL_SECONDS = 60


class RunCrawlsError(Exception):
    """A configuration problem the operator must fix before anything is launched."""


# ---------------------------------------------------------------------------
# Pure helpers: everything below is deterministic and unit-tested without a network.
# ---------------------------------------------------------------------------


def parse_duration(text: str) -> int:
    """Turn '12h' / '90m' / '3600s' / '3600' into seconds.

    Why not accept a bare float of hours: '12' is ambiguous between 12 seconds and 12 hours, and
    getting it wrong means either a pointless run or a crawl that is still going at breakfast. A
    bare number is read as seconds, the same unit CLOSESPIDER_TIMEOUT itself uses.
    """
    if text is None:
        raise RunCrawlsError("duration is missing")
    cleaned = str(text).strip().lower()
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([hms]?)", cleaned)
    if not match:
        raise RunCrawlsError(
            f"cannot read duration {text!r}; use forms like 12h, 90m, 3600s or 3600"
        )
    value = float(match.group(1))
    unit = match.group(2) or "s"
    seconds = int(value * {"h": 3600, "m": 60, "s": 1}[unit])
    if seconds <= 0:
        raise RunCrawlsError(f"duration {text!r} is not positive")
    return seconds


def load_sites(path: Path = SITES_TOML) -> dict[str, dict]:
    """Read crawler/sites.toml and return {domain: config}."""
    with open(path, "rb") as handle:
        data = tomllib.load(handle)
    sites = data.get("sites")
    if not sites:
        raise RunCrawlsError(f"no [sites.*] blocks found in {path}")
    return sites


def hosts_for(config: dict) -> set[str]:
    """The hosts this site CRAWLS, which is what decides whether two sites may run at once.

    host and allowed_hosts are crawled in full: thousands of requests, so two sites sharing one
    must be sequential. That is what this module exists to prevent.

    asset_hosts are deliberately NOT counted, and that is a change from the first version.
    An asset host receives document requests only, and MEASURED on the 2026-10-16 crawl that is a
    tiny, bounded number: the eight sites on the shared CMS found about 420 document links to
    giwmscdnone/giwmscdntwo between them (dofe 179, ocr 102, donidcr 103, nepalconsular 13,
    customs 15, ird 5, mofa 2), which over a 12-hour window is roughly one request every two
    minutes, and each spider still meters its own at that site's download_delay.

    Counting them instead put all eight CMS sites in ONE lane, serialising eight complete site
    crawls against eight DIFFERENT servers so that ~420 requests to one CDN would be spaced out.
    Each site would have got an eighth of the window. That trades a large certain loss for a small
    improbable one, so the rule now follows the requests that actually dominate.

    A shared asset host is still worth knowing about, so plan() warns when lanes share one.
    """
    hosts = {config["host"]}
    hosts.update(config.get("allowed_hosts", []))
    return hosts


def shared_asset_hosts(lanes: list[list[str]], sites: dict[str, dict]) -> dict[str, list[str]]:
    """Asset hosts that more than one LANE will fetch from, so they can be reported.

    Not a reason to serialise (see hosts_for), but a reader of the plan should see that two
    concurrent lanes will both pull documents from one server.
    """
    owners: dict[str, set[int]] = {}
    for index, lane in enumerate(lanes):
        for domain in lane:
            for host in sites[domain].get("asset_hosts", []):
                owners.setdefault(host, set()).add(index)
    return {
        host: sorted(d for i in sorted(indexes) for d in lanes[i])
        for host, indexes in sorted(owners.items())
        if len(indexes) > 1
    }


def build_lanes(sites: dict[str, dict]) -> list[list[str]]:
    """Group domains so that any two sharing a host end up in the same lane.

    Union-find over hosts. Sites in one lane run sequentially; different lanes run at the same
    time. Transitive by construction: if A shares a host with B and B with C, all three collapse
    into one lane even though A and C touch nothing in common.
    """
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    # Tie every domain to each host it CRAWLS; two domains on one host share a root.
    for domain, config in sites.items():
        marker = "domain:" + domain
        find(marker)
        for host in hosts_for(config):
            union(marker, "host:" + host)

    # One asymmetric case still collides. An asset host is normally a separate upload server that
    # nothing else touches, which is why hosts_for() ignores it. But if site A's asset host IS a
    # host that site B crawls in full, then A's document fetches land on a server B is already
    # working through, and the two must not run at once. Not true of any site configured today
    # (the CDNs and verification1 are crawled by nobody), so this is a guard, not a fix.
    crawled_by = {host: domain for domain, config in sites.items() for host in hosts_for(config)}
    for domain, config in sites.items():
        for host in config.get("asset_hosts", []):
            owner = crawled_by.get(host)
            if owner is not None and owner != domain:
                union("domain:" + domain, "domain:" + owner)

    lanes: dict[str, list[str]] = {}
    for domain in sites:
        lanes.setdefault(find("domain:" + domain), []).append(domain)
    # Sort inside a lane for a stable, readable plan; lane order is decided by order_lanes.
    return [sorted(group) for group in lanes.values()]


def lane_weight(lane: list[str], sites: dict[str, dict]) -> float:
    """Rough seconds a lane would need if it ran to its full budget.

    CHOSEN, NOT MEASURED: budget x delay is an upper bound, not a prediction -- a small site stops
    early when it runs out of links. It is only used to decide what to START first, where being
    roughly right is enough: begin the work that cannot finish, so it gets the whole window.
    """
    total = 0.0
    for domain in lane:
        config = sites[domain]
        total += config.get("max_requests", 50000) * config.get("download_delay", 2.0)
    return total


def order_lanes(lanes: list[list[str]], sites: dict[str, dict]) -> list[list[str]]:
    """Heaviest lane first, so the big sites get the most of the window.

    Tie-broken by the first domain name so a dry-run plan is reproducible.
    """
    return sorted(lanes, key=lambda lane: (-lane_weight(lane, sites), lane[0]))


def resolve_parallelism(requested: int, lane_count: int) -> int:
    """How many lanes to run at once. 0 (the default) means all of them.

    Why all of them by default: a lane that does not get a slot does not start late, it very
    likely never starts at all. Every lane is given the whole window, so the first lanes to take
    a slot hold it until the deadline and never hand it back. With 14 lanes and 8 slots the six
    unlucky lanes crawl nothing -- and because the ordering starts the heaviest lanes first, the
    ones left out would be the big 2 s sites that carry most of the content.

    The processes are network-bound and nearly idle (one request in flight each, frontier on
    disk), so running all 14 costs far less memory than it looks. --max-parallel is kept for a
    machine that cannot take it.
    """
    if requested < 0:
        raise RunCrawlsError("--max-parallel cannot be negative")
    return lane_count if requested == 0 else min(requested, lane_count)


def timeout_for(seconds_left: int, sites_left_in_lane: int) -> int:
    """Share what is left of the window across the sites still queued in this lane.

    A lane is sequential, so its remaining time has to cover every site still to come; giving the
    first one everything would starve the rest.
    """
    if sites_left_in_lane <= 0:
        raise RunCrawlsError("a lane cannot have zero sites left")
    return max(0, int(seconds_left // sites_left_in_lane))


def build_command(
    domain: str,
    timeout_seconds: int,
    python: str = sys.executable,
    reconstruct_from: str | None = None,
    resume: str | None = None,
) -> list[str]:
    """The exact argv for one site's crawl.

    No JOBDIR: crawler/jobdir.py refuses an externally supplied one, because it would let a new
    run inherit an old frontier and write a manifest describing neither crawl.

    reconstruct_from continues a HARD-KILLED run instead of starting from the seed: the spider
    rebuilds that run's frontier from the pages already stored and appends to the same run
    directory (crawler/frontier.py). It is not `-a resume=`, which jobdir.py refuses for a run
    that never closed cleanly. One run name serves every site because this launcher stamps all
    of a night's runs with the same name.
    """
    if reconstruct_from and resume:
        # The spider refuses both together, and it is right to: they are different mechanisms.
        raise RunCrawlsError(f"{domain}: give resume= or reconstruct_from=, not both")
    command = [
        python,
        "-m",
        "scrapy",
        "crawl",
        "gov_site",
        "-a",
        f"domain={domain}",
    ]
    if reconstruct_from:
        command += ["-a", f"reconstruct_from={reconstruct_from}"]
    elif resume:
        command += ["-a", f"resume={resume}"]
    command += ["-s", f"CLOSESPIDER_TIMEOUT={timeout_seconds}"]
    return command


def missing_run_dirs(domains: list[str], run_name: str, raw: Path) -> list[str]:
    """Domains that have no <raw>/<domain>/<run_name> directory to continue.

    Checked for EVERY site before anything is launched. A typo in the run name would otherwise
    start one crawl per site that reconstructs an empty frontier, finishes in seconds, reports a
    clean stop, and quietly throws the whole window away.
    """
    return [domain for domain in domains if not (raw / domain / run_name).is_dir()]


def continuation_for(
    domain: str,
    run_name: str,
    raw: Path | None = None,
    state: Path | None = None,
) -> tuple[str, str]:
    """How THIS site must continue `run_name`: ("reconstruct_from" | "resume", why).

    The two mechanisms are not interchangeable and the operator cannot be expected to know which
    each site needs. A run that stopped CLEANLY has a saved Scrapy queue, and crawler/jobdir.py
    refuses to rebuild a frontier for it -- correctly, because resuming loses nothing while a
    reconstruction only guesses from the stored pages. A run that was hard-killed has no queue
    and can only be reconstructed. Which case a site is in is a fact on disk.

    Getting it wrong is not a warning: the spider raises JobDirError and exits within seconds, so
    one site in the wrong state silently costs that site the whole window. Measured on
    2026-10-17, when a 60 s validation run left moest.gov.np cleanly closed and the next launch
    killed it instantly while the operator believed five sites were crawling.

    Raises RunCrawlsError with jobdir's own words for a run that can be neither resumed nor
    reconstructed (finished, belonging to another domain, or still running). Changes nothing.
    """
    state = state or state_root(raw)
    try:
        check_reconstructable(domain, run_name, root=state, raw=raw)
    except JobDirError as exc:
        path = (state / domain / run_name) / JOB_FILENAME
        if path.is_file():
            try:
                meta = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
            if meta.get("status") == INTERRUPTED and (path.parent / QUEUE_STATE_FILE).is_file():
                return "resume", "stopped cleanly, queue saved -- resuming loses nothing"
        raise RunCrawlsError(f"{domain}: {exc}") from exc
    return "reconstruct_from", "hard-killed, no saved queue -- frontier rebuilt from stored pages"


def continuation_plan(
    domains: list[str],
    run_name: str,
    raw: Path | None = None,
    state: Path | None = None,
) -> tuple[dict[str, str], list[str]]:
    """{domain: mechanism} for every site, plus the problems, so one run reports them all."""
    mechanisms: dict[str, str] = {}
    problems: list[str] = []
    for domain in domains:
        try:
            mechanisms[domain], _ = continuation_for(domain, run_name, raw, state)
        except RunCrawlsError as exc:
            problems.append(str(exc))
    return mechanisms, problems


def plan(sites: dict[str, dict], deadline_seconds: int) -> list[tuple[list[str], list[int]]]:
    """Pair each ordered lane with the timeout each of its sites would get at launch.

    This is the dry-run view. Real timeouts are recomputed as the night progresses, because a site
    that finishes early hands its unused time to whatever runs after it in the same lane.
    """
    lanes = order_lanes(build_lanes(sites), sites)
    out = []
    for lane in lanes:
        timeouts = []
        left = deadline_seconds
        for index, _domain in enumerate(lane):
            slot = timeout_for(left, len(lane) - index)
            timeouts.append(slot)
            left -= slot
        out.append((lane, timeouts))
    return out


# ---------------------------------------------------------------------------
# Impure: launching processes.
# ---------------------------------------------------------------------------


def run_lane(
    lane: list[str],
    ends_at: float,
    log_dir: Path,
    python: str,
    results: dict[str, tuple[int, Path]],
    continue_run: str | None = None,
    mechanisms: dict[str, str] | None = None,
) -> None:
    """Crawl one lane's sites one after another until the lane is done or the deadline passes."""
    for index, domain in enumerate(lane):
        seconds_left = int(ends_at - time.monotonic())
        slot = timeout_for(seconds_left, len(lane) - index)
        log_path = log_dir / f"{domain}.log"
        if slot < MIN_USEFUL_SECONDS:
            print(f"  SKIP {domain}: only {slot}s left, below the {MIN_USEFUL_SECONDS}s floor")
            results[domain] = (-1, log_path)
            continue
        how = (mechanisms or {}).get(domain, "reconstruct_from") if continue_run else None
        command = build_command(
            domain,
            slot,
            python,
            reconstruct_from=continue_run if how == "reconstruct_from" else None,
            resume=continue_run if how == "resume" else None,
        )
        print(f"  START {domain} (timeout {slot}s) -> {log_path}")
        with open(log_path, "w", encoding="utf-8") as log:
            # A non-zero exit is information we record and report, never a reason to raise: one
            # site failing must not take down the other thirteen crawls. check=False is deliberate.
            completed = subprocess.run(
                command, check=False, cwd=REPO, stdout=log, stderr=subprocess.STDOUT
            )
        results[domain] = (completed.returncode, log_path)
        print(f"  DONE  {domain} exit={completed.returncode}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--deadline", default="12h", help="total wall-clock window (default 12h)")
    parser.add_argument(
        "--max-parallel",
        type=int,
        default=0,
        help="lanes running at once; 0 (default) runs every lane, see resolve_parallelism",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan, launch nothing")
    parser.add_argument("--only", nargs="*", help="limit to these domains (for a smoke test)")
    parser.add_argument(
        "--reconstruct-from",
        metavar="RUN",
        help=(
            "continue this existing run instead of starting from the seed: each spider rebuilds "
            "the frontier from the pages already stored under data/raw/<domain>/RUN and appends "
            "to it (crawler/frontier.py). Use it after a hard kill, which -a resume= refuses."
        ),
    )
    args = parser.parse_args(argv)

    try:
        deadline_seconds = parse_duration(args.deadline)
        sites = load_sites()
    except RunCrawlsError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.only:
        unknown = [d for d in args.only if d not in sites]
        if unknown:
            print(f"ERROR: not in sites.toml: {', '.join(unknown)}", file=sys.stderr)
            return 2
        sites = {d: sites[d] for d in args.only}

    mechanisms: dict[str, str] = {}
    if args.reconstruct_from:
        absent = missing_run_dirs(sorted(sites), args.reconstruct_from, raw_root())
        if absent:
            print(
                f"ERROR: no run {args.reconstruct_from!r} on disk for: {', '.join(absent)}."
                f"{chr(10)}       Nothing was launched. Check the run name against "
                f"{raw_root() / absent[0]}, or leave those sites out with --only.",
                file=sys.stderr,
            )
            return 2
        mechanisms, problems = continuation_plan(sorted(sites), args.reconstruct_from)
        if problems:
            print(
                "ERROR: these sites cannot continue that run. Nothing was launched.",
                file=sys.stderr,
            )
            for problem in problems:
                print(f"       {problem}", file=sys.stderr)
            print(
                "       Leave them out with --only, or follow the advice above for each.",
                file=sys.stderr,
            )
            return 2

    scheduled = plan(sites, deadline_seconds)
    try:
        parallelism = resolve_parallelism(args.max_parallel, len(scheduled))
    except RunCrawlsError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.reconstruct_from:
        tally = Counter(mechanisms.values())
        detail = ", ".join(f"{n} by {name}=" for name, n in sorted(tally.items()))
        how = f"continuing run {args.reconstruct_from} ({detail})"
    else:
        how = "fresh from the seed"
    print(
        f"{len(sites)} sites in {len(scheduled)} lanes, "
        f"{parallelism} at a time, window {deadline_seconds}s, {how}"
    )
    if parallelism < len(scheduled):
        starved = len(scheduled) - parallelism
        print(
            f"WARNING: {starved} lane(s) have no slot. Every lane is given the whole window, so "
            f"a lane that starts holds its slot until the deadline -- those {starved} will very "
            f"likely crawl nothing. Raise --max-parallel or shorten --deadline."
        )
    sharing = shared_asset_hosts([lane for lane, _ in scheduled], sites)
    for host, domains in sharing.items():
        print(
            f"NOTE: {len(domains)} sites fetch documents from the shared asset host {host} "
            f"({', '.join(domains)}). They are NOT serialised: an asset host receives document "
            f"requests only, which is a small fraction of a crawl, and each spider still meters "
            f"its own at that site's download_delay. See hosts_for()."
        )
    for lane, timeouts in scheduled:
        shared = " (shares a crawled host, so sequential)" if len(lane) > 1 else ""
        print(f"lane{shared}:")
        for domain, slot in zip(lane, timeouts):
            print(f"    {domain:<28} timeout {slot}s")
            if args.dry_run:
                chosen = mechanisms.get(domain, "reconstruct_from")
                print(
                    "      "
                    + " ".join(
                        build_command(
                            domain,
                            slot,
                            sys.executable,
                            reconstruct_from=(
                                args.reconstruct_from if chosen == "reconstruct_from" else None
                            ),
                            resume=args.reconstruct_from if chosen == "resume" else None,
                        )
                    )
                )
    if args.dry_run:
        return 0

    stamp = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H%M%SZ")
    log_dir = REPO / "logs" / f"crawl-{stamp}"
    log_dir.mkdir(parents=True, exist_ok=True)
    print(f"logs: {log_dir}")
    if args.reconstruct_from:
        # Measured twice on 2026-10-17: this silence was read as a hang and answered with
        # Ctrl+C, which on Windows reaches the whole console process group and killed all
        # five spiders, not just this launcher. A reconstructing spider replays every stored
        # page through parse() before its first request and prints nothing here while it does.
        print(
            "\nEach site rebuilds its frontier from the pages already stored BEFORE it makes\n"
            "its first request, and prints nothing to this window while it does. Expect some\n"
            "minutes of silence (nepalpolice.gov.np replays about 5,000 pages). Not a hang.\n"
            "DO NOT press Ctrl+C here: it reaches every spider, not just this launcher, and\n"
            "a killed spider cannot be resumed. Watch progress from ANOTHER window:\n"
            f"    Get-Content {log_dir}\\<site>.log -Tail 20 -Wait\n"
        )

    ends_at = time.monotonic() + deadline_seconds
    results: dict[str, tuple[int, Path]] = {}
    lanes = [lane for lane, _ in scheduled]
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallelism) as pool:
        futures = [
            pool.submit(
                run_lane,
                lane,
                ends_at,
                log_dir,
                sys.executable,
                results,
                args.reconstruct_from,
                mechanisms,
            )
            for lane in lanes
        ]
        for future in concurrent.futures.as_completed(futures):
            future.result()

    print("\n=== summary ===")
    failures = 0
    for domain in sorted(results):
        code, log_path = results[domain]
        label = "skipped" if code == -1 else f"exit {code}"
        if code not in (0, -1):
            failures += 1
        print(f"  {domain:<28} {label:<10} {log_path}")
    print(f"\n{len(results)} sites, {failures} with a non-zero exit.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
