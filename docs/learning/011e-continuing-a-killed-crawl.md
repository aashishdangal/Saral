# 011e – Continuing a killed crawl from the launcher

**Phase:** 1 · **Issue:** — · **PR:** — (straight to `main`) · **Date:** 2026-10-17

## What we did

`scripts/run_crawls.py` gained `--reconstruct-from <run>`: it continues an existing run instead
of starting from the seed, appending to the same run directory. The flag names the run, and the
launcher works out **per site** which of the two continuation mechanisms that site's state on disk
actually allows -- `resume=` for a run that stopped cleanly and saved its Scrapy queue,
`reconstruct_from=` for one that was hard-killed. Before anything is launched it checks every
selected site and refuses with exit 2, listing all the problems at once, if any site can continue
by neither. Without the flag the behaviour is byte-for-byte what it was.

## Why we did it

Five Phase 1 sites were left partial because the 011b attempt was hard-killed at 2h50 of a 10h
window. The machinery to continue such a run already existed — `crawler/frontier.py`, reached by
`-a reconstruct_from=<run>` on the spider — but the *launcher* could not pass it. So continuing
five sites meant five hand-written `scrapy crawl` commands, which throws away the one thing the
launcher exists to provide: lanes computed from shared hosts, so that two sites crawling one
server are never run at the same time.

The alternative was worse than inconvenient. Restarting those five from the seed costs 2.8–3.1
hours *per site* just to re-fetch pages we already have, because the rate is fixed by each site's
own `Crawl-delay`. A fresh run in a short window genuinely ends with **less** data on disk than
it started with.

## New concepts

- **Reconstructed frontier vs. resume.** A *resume* (`-a resume=`) continues a Scrapy queue that
  was saved when a crawl closed cleanly; nothing is lost. A *reconstructed frontier* is for a
  crawl that never closed: its queue died with the process, so we replay the stored pages through
  the spider's own `parse()`, collect every URL they link to, subtract everything already in the
  manifest, and use the remainder. It is an informed reassembly, not a recovery — `frontier.py`'s
  docstring lists exactly what it can get wrong. `crawler/jobdir.py` refuses to resume a
  hard-killed job by design, which is why the second mechanism has to exist.
- **Hard kill vs. graceful stop.** A graceful stop (`CLOSESPIDER_TIMEOUT` firing) runs Scrapy's
  close, writes the queue and `coverage.json`, and leaves a resumable run. A hard kill — an OOM
  reaper, `TerminateProcess`, a power cut — skips all of that. Every stop in this project that
  needed reconstruction was a hard kill, and every one that was launched with a timeout was not.
- **Pre-flight validation.** Checking an operator's input *before* starting work, rather than
  letting each worker fail on its own. Here a mistyped run name would start one crawl per site
  that reconstructs an *empty* frontier, finishes in seconds, reports a clean stop, and silently
  spends none of the window. That failure looks like success, which is the worst kind.

## How it works

- `scripts/run_crawls.py` → `build_command(domain, timeout, python, reconstruct_from, resume)`:
  inserts `-a reconstruct_from=<run>` **or** `-a resume=<run>` between the domain argument and the
  timeout setting, and is unchanged when neither is asked for. It raises rather than build both,
  because the spider refuses the combination and finding that out costs a launch. Still never sets
  `JOBDIR` — `jobdir.py` refuses an externally supplied one, because it would let a fresh run
  inherit a stale frontier.
- `continuation_for(domain, run, raw, state)` → `("resume" | "reconstruct_from", why)`: asks
  `crawler/jobdir.py` itself, via `check_reconstructable()`, which is read-only and cheap. If that
  refuses, the job record is read: status `interrupted` **and** a saved queue file means the run
  stopped cleanly and must be resumed. Anything else — finished, another domain's, or written to
  in the last 15 minutes and therefore possibly still live — is raised with jobdir's own wording.
  jobdir stays the authority on what may be continued; this function only routes the answer.
- `continuation_plan(domains, ...)` collects both the mechanisms and the problems, so one launch
  names every site that needs attention instead of stopping at the first.
- `missing_run_dirs(domains, run_name, raw)`: returns every domain with
  no `<raw>/<domain>/<run_name>` **directory**. It is a pure function over a path, so the test
  builds a tiny tree in `tmp_path` and never touches `data/`. `is_dir()` rather than `exists()`,
  so a stray *file* named like a run is still reported as missing.
- `main()` calls it for every selected site before `plan()`, prints every absent site in one
  message, and returns 2 without launching anything.
- `run_lane()` passes the run name through to each `build_command` call in its lane.
- The import of `raw_root` from `crawler/pipelines.py` needs the repo root on `sys.path`, because
  `scripts/` is a folder of entry points, not a package. `crawler/pipelines.py` is pure stdlib,
  so this pulls in no Scrapy.

## Alternatives we didn't choose

- **A separate script for continuing runs.** This is what existed informally — five pasted
  `scrapy crawl` commands. It duplicates lane computation or, more likely, skips it, and skipping
  it is exactly how a shared CDN gets hammered by four spiders at once.
- **Resume automatically when a run directory exists.** Tempting and wrong: the launcher would
  append to whatever run happened to be newest, and that run's manifest would then describe two
  different crawls. A test now pins the default to a fresh crawl.
- **Make the operator name the mechanism (`--resume` vs `--reconstruct-from`).** This is what the
  first version effectively did, and it cost a launch the same day (below). The mechanism is not a
  preference: it is a fact about each site's state, and the two cannot be mixed in one flag when
  five sites are launched together. Reading it from disk is both easier and the only correct
  option. One flag now means "continue this run", and the launcher works out how per site.
- **Duplicate jobdir's decision in the launcher.** Faster to write and guaranteed to drift. The
  launcher asks `check_reconstructable()` and only interprets the refusal.
- **Per-site run names (`--reconstruct-from site=run,...`).** Not needed: the launcher stamps
  every site in one night with the same run name, so one name addresses them all. If per-site
  names are ever needed, the validation already reports which sites lack the name given.
- **Accepting "latest run" as the argument.** It reads nicely and hides the one fact the operator
  must confirm. The 011b runs are a case in point: for two sites an older directory holds *more*
  manifest rows while holding *fewer* real pages, because it was crawled under both `host` and
  `www.host`. "Latest" would have been right here and wrong for a reason nobody would have seen.

## Try it yourself

```powershell
.venv\Scripts\Activate.ps1

# What would be launched, and the exact argv per site. Writes nothing, crawls nothing.
.venv\Scripts\python.exe scripts\run_crawls.py --dry-run --deadline 6h `
    --reconstruct-from 2026-10-16T165127Z `
    --only nepalpolice.gov.np customs.gov.np ird.gov.np mofa.gov.np moest.gov.np

# A mistyped run name is refused before any spider starts (exit code 2).
.venv\Scripts\python.exe scripts\run_crawls.py --dry-run `
    --reconstruct-from 2026-10-16T165128Z --only moest.gov.np

# How many URLs one site would actually fetch. Writes nothing.
.venv\Scripts\python.exe -m crawler.frontier moest.gov.np data\raw\moest.gov.np\2026-10-16T165127Z
```

Expect the dry run to print five independent lanes, each argv carrying
`-a reconstruct_from=2026-10-16T165127Z`, and the header to end with
`continuing run 2026-10-16T165127Z (reconstructed frontier)`. Expect the typo to print
`ERROR: no run '2026-10-16T165128Z' on disk for: moest.gov.np` and launch nothing.

## Problems we hit

**The outstanding-URL estimates in the handover were wrong for two sites, and the preview said
so.** `moest` was believed to have 442 URLs left; its rebuilt frontier holds **46**. The 442 was
its *depth-limit drop* count (402 links behind `depth_limit = 15`), which is a different number
that happens to sit next to it in the report. `ird` was believed to have 955 and has 789. Running
`crawler.frontier` for all five before launching cost a few minutes and moved `moest` from "needs
over an hour" to "finishes in eight minutes" — which changes what a short window is worth doing.

**A 60-second graceful run was used to prove the mechanism before committing hours to it.** It
reported `scheduler/enqueued: 46`, matching the preview exactly, and `dupefilter/filtered: 280`,
confirming that the stored pages' fingerprints were pre-loaded so nothing already on disk was
re-fetched. It appended into the existing run directory (manifest 1,078 → 1,083) and created no
new one.

**The validation run invalidated the thing it validated, and cost the first launch.** The 60 s
`moest` run closed *gracefully*, which is the whole point of `CLOSESPIDER_TIMEOUT` — and a graceful
close saves the Scrapy queue. So `moest` stopped being a hard-killed run and became a cleanly
stopped one, for which `jobdir.py` rightly refuses `reconstruct_from`. The next launch passed
`reconstruct_from` to all five sites; `moest` raised `JobDirError` and died in seconds while the
operator reasonably believed five sites were crawling. Nothing was lost — a graceful stop is the
*better* state to be in — but it is a sharp lesson: **proving a mechanism works can change the
state the mechanism depends on, so re-read the state afterwards, not before.** It is also what
turned the per-site choice from a nicety into the fix, because the same thing will happen to any
site whose window ends on a timeout.

**`ruff format` does not pass on `tests/test_run_crawls.py` and did not before this change.**
Three spots at `HEAD` are already non-conforming. Only the one line this step added was
normalised; reformatting the rest would have buried a small change in unrelated diff noise.
`ruff check` passes on both files.

## What's next

The nine-CLI `processed_root()` chore (note 011f): `ocr_run`, `preeti_run`, `routing_run`,
`tables_run`, `unicode_damage_run`, `extract_run`, `extract_docs_run`, `classify_run` and
`dedup_run` all take only `<domain>/<run>` from their path argument and silently write under the
configured processed root. Processing this corpus runs all nine, and there is no second copy of
the corpus.

## Check your understanding

1. Why can't `-a resume=` continue any of the five partial sites?
2. A mistyped run name would still have *run* five crawls. Why is that worse than a crash?
3. Why does the launcher group sites into lanes by shared host, and why does continuing a run not
   change that grouping?
4. A crawl is stopped by its `CLOSESPIDER_TIMEOUT` after a 6-hour window. Which mechanism
   continues it the next night, and why is it not the one this note is named after?

<details>
<summary>Answers</summary>

1. All five were hard-killed. Scrapy writes its queue and its "already seen" set only during a
   clean close, so there is no saved job state to continue, and `crawler/jobdir.py` refuses to
   pretend otherwise. `reconstruct_from` rebuilds a frontier from the stored pages instead.
2. A crash is loud and leaves the window available. A mistyped run name produces an *empty*
   reconstructed frontier per site: each spider starts, finds nothing to fetch, closes cleanly,
   and writes a `coverage.json` that says it stopped with nothing left. That reads as a finished
   crawl, so the operator believes the night's work happened when it did not — and the window
   is gone. Hence the check before launch.
3. Scrapy meters `DOWNLOAD_DELAY` per domain, so two sites crawling the *same* host at once halve
   the interval that host sees — the one way parallelism breaks politeness. Lanes are computed by
   union-find over the hosts each site crawls, so sites sharing one run sequentially. Continuing
   a run changes only each spider's starting frontier, not which hosts it will touch, so the
   lanes are identical either way.
4. `resume=`. A timeout is a *graceful* stop: Scrapy runs its close, saves the queue and the
   "already seen" set, and the job is marked `interrupted` with a queue file on disk. Resuming
   that loses nothing, whereas a reconstructed frontier only guesses from the stored pages and
   re-tries anything that failed. `reconstruct_from` is for the runs that never got to close.
   Every site the launcher stops on a deadline therefore wants `resume=` next time, which is why
   the launcher decides per site instead of being told once.
</details>
