# 011 – One config-driven spider, and an honest account of what it did not crawl

**Phase:** 1 · **Date:** 2026-10-13 · Committed straight to `main` (no issue, no PR)

## What we did
We replaced the 165-line `passports` spider with one parameterised spider, `gov_site`. It reads a
block per site from `crawler/sites.toml`, so all 15 Phase 1 domains are configured and `passports`
is now a 15-line alias. Around that core we built, in order: a per-run request budget and a
`coverage.json` report; priority ordering (text and documents before images); report snapshots
written during the crawl, plus a tool that rebuilds a report for a crawl that died; a response size
cap and a disk-backed, resumable queue (`JOBDIR`); and a `no_links_discovered` verdict. Tests went
from 805 to **1015 passed, 1 skipped**, and ruff is clean.

This step is mostly about knowing honestly what was and was not crawled. Four of its six parts exist
because a real crawl went wrong in a way that would have stayed invisible.

## Why we did it
Phase 1 needs about 15 federal sites. Copying the passport spider 14 times would have produced about
2,300 lines of near-duplicate code, and the copies would drift apart. A fix in one (the soft-200
guard from [005](005-first-spider.md), say) would silently survive in the rest. Most of these sites
run the same content-management system, so what differs is data: the host, the download delay, and
whether a sitemap exists. Data belongs in a config file, not in Python.

The harder problem is that a crawl can finish, hit a limit, or die, and from the outside a
"finished" crawl of nothing looks exactly like a finished crawl of everything. The four incidents
under "Problems we hit" are why the report exists.

## New concepts
- **Config versus code.** A config file is data: `download_delay = 10.0` says how slow to be. Code is
  behaviour. [TOML](https://toml.io) is a plain-text settings format that Python reads with the
  standard `tomllib`. The loader in `crawler/site_config.py` rejects **unknown keys**. A typo such as
  `asset_host` would otherwise fall back to its default and quietly crawl without the document host.
  For the same reason `verify_tls = false` is refused: there is no such key, and there never will be.
- **Replay-based regression testing.** A raw run is a recording: every body plus a manifest that says
  which page led to which URL. `crawler/replay.py` feeds each stored body back through the spider's
  `parse()` offline and compares its decisions with the manifest. It makes **no network requests** and
  writes nothing. This is why the rewrite was safe: we proved the new spider makes the same decisions
  as the old one on 151 real pages. Two numbers must stay at zero: manifest rows the spider would not
  have requested, and decision fields that differ (depth, referer, title, discovery source, language).
- **Scrapy's duplicate filter registers a URL when it is queued, not when it is fetched.** Scrapy keeps
  a set of "seen" fingerprints. Suppose a page links `/ne/passport-fee` and later `/passport-fee`, and
  the site redirects `/ne/...` to `/...` (7 recorded redirects show this in `final_url`). Whichever
  form enters the queue first is the one requested; the other is dropped as already seen. So discovery
  order decides what gets requested. Replay reproduces that order, and it still predicts 5 `/ne/` URLs
  that the manifest never shows. The old and new spiders were compared on all 151 pages: 3,894
  produced requests matched on URL, callback, errback, meta and method. So those 5 are a queue-order
  artefact that both spiders share, not a regression. Replay therefore still prints `DIFFERENCES
  FOUND` and exits 1. We do not round that down to a pass.
- **A request budget is a time bound, not a judgement about content.** `max_requests` counts page
  requests sent. The budget is enforced in a downloader middleware, `BudgetGate`, which calls
  `CoverageTracker.admit()`. Once it is spent, further requests are refused and the run stops cleanly.
  Retries and redirect hops count as one request and are never refused mid-flight. The budget does
  **not** skip news or images, because a recorded finding for ird.gov.np says the PAN and VAT material
  lives in PDFs and dated notices. A crawl-time "skip news" rule could drop the very notice that
  defines a fee. Deciding what is service content is [step 006](006-page-filtering.md)'s job, made on
  stored pages.
- **Priority is ordering, never skipping.** Scrapy dequeues the *highest* number first. Seeds and
  sitemaps get 1000; HTML pages and documents get 0; archives and video get -50; images get -100. A
  service-looking path (`/services`, or the Nepali word for "charter") gets +10. That boost is smaller
  than the 100-point gap, so a boosted image can never outrank a plain page. Images stay in the queue
  because government sites often publish a scanned notice as a JPEG. Any URL with an unknown extension
  counts as text, because promoting a page by mistake is cheaper than demoting one.
- **Honest reporting: `stopped_because`.** Every finished run gets one verdict. Each of these has a
  different meaning and needs a different reader response:
  - `budget_exhausted`: at least one request was refused. Coverage is **partial**.
  - `nothing_left_to_fetch`: the queue ran dry. It is still bounded by depth and by failures, so it does
    not mean "fully archived".
  - `outage`: no seed got any HTTP answer. This says nothing about the site's content.
  - `interrupted`: the run ended some other way (Ctrl-C, `CLOSESPIDER_*`). `close_reason` says which.
  - `no_links_discovered`: a seed answered, but no followable link was found anywhere. The crawl never
    had a frontier.
  
  Snapshots and reconstructions add two more values, `running` and `unknown_process_died`. Conflating
  these would let us claim coverage we do not have. Read as "finished", a budget stop claims the site
  is complete. Read as "empty", an outage claims the site has no content.
- **Unknown must never be written as a negative claim.** After a hard kill, the counts lived only in
  the dead process's memory. `crawler/recover_coverage.py` therefore writes `null` for them, never `0`
  and never `false`. A `0` looks like a measurement ("none were refused"). A `null` admits ignorance,
  and `reconstruction.unknown_fields` lists every such field. It is the same rule as the "no evidence
  found, not clean" verdict in [008b](008b-unicode-damage.md).
- **Intermediate certificates versus trust anchors.** A site's certificate is signed by an
  *intermediate*, which is signed by a *root* your machine trusts. Two sites, immigration.gov.np and
  election.gov.np, send the leaf without its intermediate, so verification fails. The fix is to save
  the CA's published intermediate as PEM and list it as `extra_ca_bundle`. `build_ca_bundle()` appends
  it to certifi's roots in a temp file. The intermediate is not a trust anchor by itself: the chain
  must still end at a root that certifi already trusts. Verification stays on. Until the file exists
  the spider stops before its first request.
- **Pickling and the disk-backed queue.** `JOBDIR` makes Scrapy keep its pending requests on disk
  instead of in RAM. To write a request to disk, Scrapy *pickles* it, meaning it turns the Python
  object into bytes. A request whose `meta` holds something unpicklable (a lambda, an open file) cannot
  be written. Scrapy does **not** raise an error in that case. It keeps the request in memory and
  counts it in `scheduler/unserializable`. The disk queue then quietly stops being a disk queue, so
  `closed()` logs an error when that count is non-zero. This is the lesson of
  [005c](005c-asset-documents.md) again: a fallback that never raises hides things.

## How it works
- `crawler/sites.toml`: one `[sites."<domain>"]` block per site. Keys: `host` (required),
  `extra_seeds`, `asset_hosts`, `allowed_hosts`, `download_delay` (floor 2.0 s), `depth_limit`,
  `max_requests`, the two size keys, `sitemap`, `extra_ca_bundle`.
- `crawler/site_config.py` → `crawl_config_from_dict()`: validates each key and returns a frozen
  `CrawlConfig`. It imports no Scrapy and no `processing/` code. The crawler never reads cleaning rules.
- `crawler/spiders/gov_site.py` → `GovSiteSpider`: `from_crawler()` applies the site's settings and CA
  bundle; `_begin_job()` picks a fresh or resumed JOBDIR; `_policy()` decides follow, document or skip
  for each link; `parse()` yields the page and its followable links, in priority order; `closed()`
  writes the final report and logs the verdict.
- `crawler/spiders/passports.py`: the alias that keeps `scrapy crawl passports` working.
- `crawler/priority.py` → `request_priority()`, `priority_class()`: the ordering rules, pure functions.
- `crawler/crawl_report.py` → `CoverageTracker.admit()` (the budget), `maybe_snapshot()` (snapshots
  every 25 responses or 30 seconds), `build_report()` and `stopped_because()` (the verdict),
  `oversize_from_exception()` (size-cap detection).
- `crawler/jobdir.py` → `start_new_job()`, `resume_job()`, `mark_status()`: the saved state under
  `data/crawl_state/<domain>/<run>/`, with a `saral-job.json` status file. A resume is refused unless
  the status is `interrupted`.
- `crawler/recover_coverage.py` → `reconstruct()`: rebuilds a report from `manifest.jsonl` alone.
- `crawler/replay.py` → `replay()`: the offline comparison. `main()` exits 1 on any difference.
- `crawler/settings.py`: `DOWNLOAD_VERIFY_CERTIFICATES = True` (never off), `DOWNLOAD_DELAY_JITTER = 0`,
  and the notice that this machine has no memory ceiling.

## Problems we hit: four things a real crawl taught us
1. **moha.gov.np: the budget ran out.** The pilot (budget 1,500) stored 1,442 pages and 854 MB. It
   left 12,661 URLs behind the depth-5 limit and refused 145 requests. Images took 389 of the 1,442
   pages (27%), so the budget bought photographs ahead of pages. That is why priority ordering exists.
   The coder estimates the pilot covered roughly a tenth of this site. The default budget was then
   raised to 5,000, and later to 50,000 with depth 15, once the goal became crawling every site out.
2. **nepalpolice.gov.np: killed outright.** Claude Code's background-process reaper stopped the crawl
   when the machine ran low on memory. Its own note says the kill says nothing about the command's
   memory use. `closed()` never ran, so **no coverage report was written**: 759 pages and 190 MB on
   disk, with nothing saying what they represented. That is why snapshots exist, and why
   `recover_coverage` can rebuild a report from the manifest.
3. **Hard kills cannot be resumed.** Scrapy writes its queue state (`requests.queue/active.json`) and
   its seen-set only on a clean close. A SIGKILL leaves `requests.seen` at 0 bytes. Stock Scrapy would
   reopen that job, find an empty frontier, and report a finished crawl of nothing. The
   `saral-job.json` gate now refuses to resume a killed job. Graceful stops do resume.
4. **nepal.gov.np: one page, reported as finished.** Its homepage is a 9.7 KB Next.js shell (a React
   web framework that often embeds its page data as JSON inside the HTML) with 3 links, all to assets.
   The page does carry a payload (6 chunks, 5,542 decoded characters, as [005b](005b-crawler-discovery.md)
   describes), but it yields **0 links**. The content loads through client-side API calls. The report
   said `nothing_left_to_fetch`, which was literally true and completely misleading for a national
   portal. The fix is the `no_links_discovered` verdict plus a `discovery` block. That block records
   links found per source, links followed, and payload size, so a reader sees the actual diagnosis:
   the payload existed and held no link data.

## Alternatives we didn't choose
- **Skip news and images at crawl time.** Rejected for the reasons above. The budget bounds time; step
  006 judges content on stored pages.
- **One spider module per site.** Rejected: 14 copies drift, and a fix would survive in only some.
- **Put the crawl config in `processing/site_rules.toml`.** Rejected. The crawler must not import
  `processing/`. The only contract between the two stages is `data/raw/`.
- **A `verify_tls` switch for the broken-chain sites.** Rejected. A site we cannot verify is a site we
  do not crawl yet.
- **A memory limit through Scrapy's `MEMUSAGE_LIMIT_MB`.** Not possible here: that extension imports
  the `resource` module, which does not exist on Windows, so it silently does nothing.
- **Rely on Scrapy's default JOBDIR resume.** Rejected for the reason in incident 3.

## Try it yourself
These commands are for PowerShell. Set `PYTHONUTF8` so Nepali prints correctly (see
[008a](008a-preeti-conversion.md)). A live crawl needs `CRAWLER_CONTACT` in `.env`.

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = "1"

# 1. Offline replay of a stored passport run. No network. Replace <run> with a folder name
#    under data\raw\nepalpassport.gov.np.
.venv\Scripts\python.exe -m crawler.replay nepalpassport.gov.np data\raw\nepalpassport.gov.np\<run>
echo $LASTEXITCODE

# 2. A short live crawl of one site (ssf.gov.np has no Crawl-delay, so it uses the 2 s default).
.venv\Scripts\python.exe -m scrapy crawl gov_site -a domain=ssf.gov.np -s CLOSESPIDER_PAGECOUNT=20

# 3. Read the newest run's verdict.
$run = Get-ChildItem data\raw\ssf.gov.np | Sort-Object Name | Select-Object -Last 1
Get-Content "$($run.FullName)\coverage.json" -Raw -Encoding UTF8 | ConvertFrom-Json | Select-Object stopped_because, budget_exhausted, in_progress
```

What to expect, and where each figure comes from:
- **Command 1 (quoted from the step's replay run):** `in the manifest but NOT requested by the spider: 0`,
  `requested by the spider but NOT in the manifest: 5` (the `/ne/` URLs), `decision fields that differ: 0`,
  then `DIFFERENCES FOUND` and exit code `1`. The 5 extras are expected. The two zeros are the
  regression proof.
- **Command 2 (not run while writing this note; from the code):** the close reason is
  `closespider_pagecount`, which is not `finished`, so the verdict will be `interrupted`. The log will
  say `RUN ENDED EARLY`. Resuming it with `-a resume=<run>` is allowed, because a graceful stop is resumable.
- **Command 3 (from the code):** `stopped_because` `interrupted`, `budget_exhausted` `False` and
  `in_progress` `False`. A finished run with no refusals writes `False`, not `null`.
- **For comparison, a full run measured in this step:** `ssf.gov.np` gave 417 pages and 263 MB, with
  `nothing_left_to_fetch`, `dropped.by_depth` at 0 and the budget untouched. Of its pages, 237 were
  text, 158 documents, and 22 images fetched last, after the budget had room left.

## Honest limits
- **Phase 1 is 15 sites, and about 3½ are genuinely crawled.** moha is roughly a tenth complete.
  nepalpolice is partial and must be crawled again, because a hard kill cannot be resumed. nepal.gov.np
  needs discovery work of its own before its content can be reached. immigration.gov.np and
  election.gov.np are blocked until their intermediates are saved. election's leaf certificate may
  simply have expired on 2026-10-10. That is not yet checked.
- **`schema_version` is still 1, while fields were added.** Three report shapes now exist on disk: nine
  passport runs with no report at all, moha without `in_progress`, and the current shape. Testing
  `in_progress is False` therefore **misclassifies moha as unfinished**, even though it closed cleanly
  at its budget. This is a known defect and it is not fixed yet.
- **`max_requests = 50000` and `depth_limit = 15` are chosen, not measured.** Only the passport site's
  depth and size are known. Its depth stays pinned at 5, because raising it would change the replay
  baseline.
- **There is no memory ceiling on this machine.** The size cap and the disk queue bound the exposure.
  They are hardening against an unbounded risk, not a fix for a diagnosed leak. We have **not** shown
  that the crawler caused the nepalpolice kill.
- **Oversize detection parses Scrapy's message text**, because Scrapy has no dedicated exception class.
  A Scrapy upgrade that rewords the message will make a test fail.
- **CLAUDE.md asks for crawl status in the database, and that is unmet.** There is no crawl-status
  table. `coverage.json` and `manifest.jsonl` are the record for now.

## What's next
The planner decides the order. The open items from this step are: fix `schema_version` before anyone
reads these reports programmatically, re-crawl nepalpolice, save the two missing intermediates, and
design discovery for nepal.gov.np. Step 012 (chunking) remains the first consumer of the dedup and
tagging outputs, and it does not depend on this step.

## Check your understanding
1. A crawl is killed with SIGKILL. Why does `recover_coverage` write `refused_by_budget: null` and not
   `0`, and what would a `0` claim that a `null` does not?
2. A replay reports 5 URLs requested by the spider but absent from the manifest. Why is this not a
   regression, and why does `replay` still exit with code 1?
3. Two sites send an incomplete certificate chain. Someone proposes adding `verify_tls = false` to their
   config blocks. Why does the loader reject that, and what is the correct fix?

<details>
<summary>Answers</summary>

1. A `0` says "none were refused", which is a measurement. The counts lived in the dead process's memory,
   so no one knows that. A `null` says "unknown", and `unknown_fields` lists it. A `0` would let a reader
   believe the crawl stayed within budget when it may not have.
2. Scrapy's duplicate filter registers a URL when it is queued. Replay reproduces the queue order, and a
   redirected `/ne/` URL is requested under one form and recorded under the other. The old and new spiders
   behave identically on all 3,894 produced requests, so it is shared behaviour, not a regression. Replay
   exits 1 because it reports the difference honestly. A pass would hide the 5 URLs.
3. `verify_tls` is not an allowed key, so the loader raises `CrawlConfigError` on any unknown key. The
   correct fix is to save the CA's published intermediate as PEM and list it in `extra_ca_bundle`.
   Verification stays on, and the chain must still end at a root that certifi trusts.
</details>
