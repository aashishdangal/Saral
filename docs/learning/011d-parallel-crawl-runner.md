# 011d – Running every crawl at once (without being rude)

**Phase:** 1 · **Issue:** — · **PR:** — · **Date:** 2026-10-15

## What we did

Added `scripts/run_crawls.py`, one command that crawls all 15 Phase 1 sites at the same time
inside a single wall-clock window, and `tests/test_run_crawls.py` to cover its planning logic.
Sites that share a server are grouped into a "lane" and run one after another; everything else
runs side by side. Each spider is launched with a timeout so the whole thing stops by morning and
every run stays resumable.

## Why we did it

The `D:` drive failed on 2026-10-15 and everything under `data/raw/` was gitignored, so the entire
Phase 1 corpus is gone and has to be crawled again from scratch. That made the cost of the old
approach impossible to ignore: the first crawl ran **one site at a time**.

Here is the thing to understand, because it is the whole idea behind this step. A polite crawler
is not slow because it is doing hard work — it is slow because it is **waiting**. At one request
every 2 seconds, our process spends roughly 1.99 of those 2 seconds doing nothing at all. Fifteen
sites waiting in turn take fifteen times longer than fifteen sites waiting simultaneously, and
not one server can tell the difference, because each is still only asked once every 2 seconds.

So the speed-up here costs the government servers exactly nothing. That is why it is allowed.
`CLAUDE.md` says "never hammer a government server", and we don't: what changed is that our own
idle time now overlaps.

## New concepts

- **Wall-clock time vs. work:** "wall-clock" is time as a clock on the wall measures it, including
  waiting. A crawl of 1,000 pages at 2 s/page is ~33 minutes of wall-clock time but only a few
  seconds of actual computing. When a program is mostly waiting, running more of them at once is
  nearly free.

- **I/O-bound vs. CPU-bound:** a *CPU-bound* program is limited by how fast the processor can
  think (e.g. resizing 10,000 photos); running 14 at once on 16 cores helps, then stops helping. An
  *I/O-bound* program is limited by waiting for something external — a network reply, a disk. Our
  crawlers are I/O-bound, so 14 at once is cheap. This is why the default is "run every lane".

- **Per-domain rate limiting:** Scrapy's `DOWNLOAD_DELAY` is applied *per domain*, not per process
  and not globally. Each hostname gets its own stopwatch. Measured during a real two-site parallel
  run: `nepalpassport.gov.np` averaged 2.52 s between requests, its asset host
  `verification1.nepalpassport.gov.np` 2.03 s, and `ssf.gov.np` 2.01 s — all at or above the 2 s
  floor, *while running at the same time*. That measurement is the licence for this whole step.

- **Union-find (disjoint sets):** an algorithm for "which of these things belong in the same
  group?" when the groupings are indirect. Start with everyone in their own group; each time you
  learn two things are connected, merge their groups. We use it to answer: *which sites touch a
  common server?* It handles chains automatically — if A and B share a host, and B and C share a
  different host, all three end up in one group, even though A and C share nothing. That
  transitivity is the reason to use the algorithm instead of just comparing pairs.

- **Graceful stop vs. hard kill:** a *graceful* stop asks the program to finish up, so it can
  flush its state to disk; a *hard kill* removes it from memory mid-sentence. For Scrapy this is
  the difference between a crawl you can resume tomorrow and one you cannot — it only writes the
  file naming its queue buckets on a clean close. `crawler/jobdir.py` documents this, and it is
  why we stop runs with `CLOSESPIDER_TIMEOUT` rather than killing them.

## How it works

- `scripts/run_crawls.py` → `hosts_for()`: every host a site touches — `host` plus `asset_hosts`
  plus `allowed_hosts`. An asset host is a real server receiving real requests, so it counts.
- → `build_lanes()`: union-find over those hosts. Returns a list of lanes; a lane is a list of
  domains that must not run simultaneously. Today it finds exactly one collision — `donidcr.gov.np`
  and `dotm.gov.np` both fetch documents from `giwmscdnone.gov.np`. **This is computed, never
  written down**, so a site added later that happens to share a CDN is grouped automatically
  instead of quietly doubling that CDN's request rate.
- → `order_lanes()` / `lane_weight()`: heaviest lane first, weight being `max_requests × delay`.
  That is an upper bound, not a prediction (marked CHOSEN, NOT MEASURED in the code) — it only
  decides what to *start* first, where roughly right is good enough.
- → `resolve_parallelism()`: `0` (the default) means run every lane.
- → `timeout_for()`: splits the remaining window across the sites still queued in a lane, so a
  two-site lane gives each 6 hours of a 12-hour night rather than starving the second.
- → `build_command()`: the argv, ending in `-s CLOSESPIDER_TIMEOUT=<seconds>`. It deliberately
  never passes `-s JOBDIR=`, which `crawler/jobdir.py` refuses anyway — an externally supplied
  JOBDIR would let a fresh run inherit a stale frontier and write a manifest describing neither
  crawl.
- → `run_lane()` / `main()`: a thread pool runs lanes concurrently, each lane's sites in sequence,
  one log file per domain under `logs/`, then a summary of exit codes.

## Alternatives we didn't choose

- **Lower the delay, or raise `CONCURRENT_REQUESTS_PER_DOMAIN`.** The obvious way to make a crawl
  faster, and the one actually forbidden: it is the definition of hammering the server. Rejected
  outright. Everything in this step exists to get the speed-up *without* touching it.
- **One Scrapy process crawling all 15 domains.** Scrapy would still rate-limit per domain, so it
  would be polite — but a crash takes down all fifteen crawls, one JOBDIR mixes fifteen frontiers,
  and the existing `-a domain=` interface and its per-run directories would have to be rebuilt.
  Separate processes keep each site's failure, log and resume story its own.
- **Hardcode `["donidcr.gov.np", "dotm.gov.np"]` as the one sequential pair.** Shorter, and correct
  *today*. It silently becomes wrong the moment someone adds a sixteenth site sharing a host, and
  the symptom would be a government CDN being asked twice as often as promised — the kind of bug
  nobody notices until someone complains.
- **A default of 8 parallel lanes.** This was the first attempt, and the dry run killed it: with
  14 lanes and 8 slots, and every lane given the full window, the first 8 lanes hold their slots
  until the deadline and the other 6 never start. Worse, because heaviest-first puts the slow
  10 s-delay sites at the front, the lanes left out would have been `moha` and `nepalpolice` — the
  two biggest sources of content. The default is now "all lanes", with a warning printed if a
  limit would starve one.

## Try it yourself

```powershell
.venv\Scripts\Activate.ps1

# See the plan. Launches nothing.
python scripts\run_crawls.py --dry-run

# Expect: "15 sites in 14 lanes, 14 at a time, window 43200s", and donidcr + dotm in one
# lane marked "(shares a host, so sequential)" with 21600s each.

# A short real run of two sites, writing somewhere disposable:
$env:SARAL_RAW_DIR = "$env:TEMP\saral-smoke\raw"
python scripts\run_crawls.py --deadline 90s --only nepalpassport.gov.np ssf.gov.np
```

The two-site run finishes in about 99 seconds, not 180 — that difference *is* the point of the
step. Logs land in `logs\crawl-<timestamp>\<domain>.log`.

## Problems we hit

- **The 8-lane default starved the big sites.** Caught by reading the `--dry-run` output rather
  than by a test: the plan was correct, the *consequence* of it was not. Fixed by defaulting to
  every lane and warning when a limit would leave lanes without a slot. A good argument for making
  a planner print its plan in a form a human can actually check.
- **`ruff` rejected `subprocess.run` without `check=`.** The repo already had the answer in
  `scripts/fetch_intermediates.py`: a non-zero exit is information to record, not a reason to
  raise — one site failing must not take down the other thirteen. Added `check=False` with a
  comment saying why.
- **`scripts/` is not an importable package**, so `tests/test_run_crawls.py` loads the module by
  path with `importlib.util.spec_from_file_location` rather than adding an `__init__.py` and
  changing the repo layout.

## What's next

Run it: the Phase 1 re-crawl, launched from a normal terminal rather than from an agent or IDE
task runner — a hard kill is the one ending that cannot be resumed, and that is exactly how the
first `nepalpolice` run was lost. After that, step **012 (chunking)**, which was the next step
before the drive failed and which needs crawled data to consume.

## Check your understanding

1. Running 15 crawls at once sounds five times ruder than running 3. Why isn't it?
2. `donidcr.gov.np` and `dotm.gov.np` are different websites. Why must they not run at the same
   time, when `ird.gov.np` and `ocr.gov.np` may?
3. Why stop a crawl with `CLOSESPIDER_TIMEOUT` instead of just killing the process at 6 a.m.?

<details>
<summary>Answers</summary>

1. Because the rate limit is applied **per domain**, not across the crawl. Each site is still
   asked once every 2 seconds; no single server sees more traffic than before. What overlaps is
   our own waiting. Rudeness is measured per server, and that number does not change.
2. Because they are not fully different: both fetch documents from the shared host
   `giwmscdnone.gov.np`. Run together, that one server gets two requests per delay window instead
   of one. `ird` and `ocr` share no host, so their stopwatches are genuinely independent.
3. Because Scrapy only writes the state needed to resume — the file naming its queue buckets —
   when it closes **cleanly**. A killed crawl leaves a JOBDIR that looks resumable but has lost
   its frontier, so the next run would find an empty queue and cheerfully report finishing a crawl
   of nothing. `CLOSESPIDER_TIMEOUT` is a graceful stop, so tomorrow night can pick up where
   tonight left off.

</details>
