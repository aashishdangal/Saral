# Crawl coverage — what we have actually extracted

**Generated 2026-10-13** from the files on disk, not from memory or notes.

This file records **what we really fetched**. [`crawl-targets.md`](crawl-targets.md) records where we
*intend* to look; this one records what came back. The two must not be confused: a site listed as a
target is not a site we have.

**Nothing here is a verified fact about a government service.** These are counts of files we fetched.
Whether their contents are correct, current, or safe to publish is decided later in the pipeline, and
no fee is publishable without the human check in [009b](learning/009b-fee-tables.md).

<!-- BEGIN GENERATED: measured -->

**Generated 2026-10-19** by `scripts/update_crawl_coverage.py`, from the files on disk. Re-run it after every crawl; do not hand-edit anything between the generated markers.

**Totals on disk:** 36,091 MB across 136,493 files.

**Phase 1 is 17 federal sites: 1 complete, 16 partial, 0 not started.** A site is called complete only when its own report says the frontier was genuinely exhausted — never because it has data.

| # | Site | Service | Pages | MB | State |
|---|---|---|---|---|---|
| 1 | `nepalpassport.gov.np` | passport | 151 | 53 | **partial** — 1,170 by the host policy |
| 2 | `donidcr.gov.np` | national ID, birth/death/marriage | 992 | 433 | **partial** — 3,538 by the host policy |
| 3 | `dotm.gov.np` | driving licence | 284 | 50 | **partial** — 1,404 by the host policy |
| 4 | `ird.gov.np` | PAN, VAT | 2,670 | 399 | **partial** — 250 past the depth limit, 19,613 by the host policy |
| 5 | `moha.gov.np` | citizenship rules | 2,079 | 984 | **partial** — 18,028 by the host policy |
| 6 | `ocr.gov.np` | company registration | 321 | 108 | **partial** — 1,424 by the host policy |
| 7 | `dofe.gov.np` | labour permit | 975 | 747 | **partial** — 533 past the depth limit, 15,861 by the host policy |
| 8 | `immigration.gov.np` | visas | 682 | 182 | **partial** — 4,207 by the host policy |
| 9 | `mofa.gov.np` | attestation | 2,498 | 682 | **partial** — 1,840 past the depth limit, 24,301 by the host policy |
| 10 | `nepalconsular.gov.np` | attestation | 121 | 18 | **partial** — 941 by the host policy |
| 11 | `nepalpolice.gov.np` | police clearance | 14,675 | 7,284 | **partial** — 479,722 by the host policy |
| 12 | `election.gov.np` | voter registration | 11 | 0 | **complete** |
| 13 | `ssf.gov.np` | social security | 889 | 400 | **partial** — 8,732 by the host policy |
| 14 | `customs.gov.np` | customs, baggage | 2,109 | 1,308 | **partial** — 599 past the depth limit, 6,136 by the host policy |
| 15 | `moest.gov.np` | education equivalence, foreign-study NOC | 1,206 | 300 | **partial** — 134 past the depth limit, 2,180 by the host policy |
| 16 | `mowcsc.gov.np` | social security allowance, senior citizen and disability ID | 1,201 | 961 | **partial** — 15,607 by the host policy |
| 17 | `opmcm.gov.np` | Hello Sarkar grievances, cross-government | 1,252 | 937 | **partial** — 170 past the depth limit, 14,689 by the host policy |

### Measured per site

| Site | Run | HTML | PDF | Images | Budget | Behind depth | Refused |
|---|---|---|---|---|---|---|---|
| `nepalpassport.gov.np` | `2026-10-16T131103Z` | 129 | 16 | 0 | 50,000 | 0 | 0 |
| `donidcr.gov.np` | `2026-10-16T165127Z` | 670 | 308 | 0 | 50,000 | 0 | 0 |
| `dotm.gov.np` | `2026-10-16T131103Z` | 269 | 4 | 0 | 50,000 | 0 | 0 |
| `ird.gov.np` | `2026-10-16T165127Z` | 2,647 | 10 | 0 | 50,000 | 250 | 0 |
| `moha.gov.np` | `2026-10-16T131103Z` | 1,336 | 332 | 409 | 50,000 | 0 | 0 |
| `ocr.gov.np` | `2026-10-16T131104Z` | 229 | 62 | 0 | 50,000 | 0 | 0 |
| `dofe.gov.np` | `2026-10-16T165127Z` | 695 | 270 | 0 | 50,000 | 533 | 0 |
| `immigration.gov.np` | `2026-10-16T131103Z` | 327 | 354 | 0 | 50,000 | 0 | 0 |
| `mofa.gov.np` | `2026-10-16T165127Z` | 2,442 | 37 | 0 | 50,000 | 1,840 | 0 |
| `nepalconsular.gov.np` | `2026-10-16T131103Z` | 94 | 15 | 0 | 50,000 | 0 | 0 |
| `nepalpolice.gov.np` | `2026-10-16T165127Z` | 12,374 | 1,667 | 607 | 50,000 | 0 | 0 |
| `election.gov.np` | `2026-10-16T131103Z` | 11 | 0 | 0 | 50,000 | 0 | 0 |
| `ssf.gov.np` | `2026-10-16T131103Z` | 482 | 292 | 115 | 50,000 | 0 | 0 |
| `customs.gov.np` | `2026-10-16T165127Z` | 1,683 | 259 | 0 | 50,000 | 599 | 0 |
| `moest.gov.np` | `2026-10-16T165127Z` | 1,122 | 56 | 0 | 50,000 | 134 | 0 |
| `mowcsc.gov.np` | `2026-10-16T165127Z` | 806 | 387 | 0 | 50,000 | 0 | 0 |
| `opmcm.gov.np` | `2026-10-16T165127Z` | 783 | 457 | 0 | 50,000 | 170 | 0 |

`unknown` is not zero. Those counters lived only in a crawl process that died, so the report records them as `null` rather than asserting a value.

<!-- END GENERATED: measured -->

## Per-site detail

### 1. `nepalpassport.gov.np` — complete, and the only site processed end to end
- Best run `2026-10-12T032237Z`: **151 pages, 52.9 MB** (129 HTML, 16 PDF, 6 .docx). 9 runs exist;
  the earlier eight are from step 005's development.
- No `coverage.json`: this run predates the report. Its completeness is established by step 007a's
  measurements instead.
- **Processed:** 119 text records, 12 OCR'd documents, 1 Preeti conversion (quarantined), 7 fee-table
  worksheets. Dedup cut 5,878,631 characters to **371,312**; 118 records are tagged and cleared for
  chunking, 1 excluded.

### 5. `moha.gov.np` — roughly a tenth of the site
- Run `2026-10-13T050442Z`: **1,442 pages, 854 MB** (750 HTML, 301 PDF, 389 images).
- `stopped_because: budget_exhausted`, with **12,661 URLs left behind the depth-5 limit** and 145
  refused by the budget. 0 failures.
- It ran under the **old 1,500 budget and depth 5**; both were raised afterwards (now 50,000 / depth 15),
  and priority ordering did not exist yet — which is why **27% of its budget went to images**.
- Needs re-crawling under the current settings to get past that wall.

### 9. `nepal.gov.np` — one page, and that is all we can reach

> **Removed from the Phase 1 set on 2026-10-16** (developer's decision). It no longer appears in the generated table above. This diagnosis is kept because it is the evidence behind that decision; see note 9 in [`crawl-targets.md`](crawl-targets.md).
- Run `2026-10-13T074724Z`: **1 page, 9.7 KB.** The homepage is a Next.js shell with 3 hrefs, all of
  them assets.
- The flight payload is present (6 chunks, 5,542 decoded characters) but yields **0 links** — unlike
  the passport site, this payload carries no link data. Content loads through client-side API calls.
- Its report says `nothing_left_to_fetch`, which is **literally true and misleading**: the frontier
  was empty because we never found one. A re-crawl now reports `no_links_discovered` with the
  discovery counts as evidence.
- **Needs its own discovery work**, the same kind [005b](learning/005b-crawler-discovery.md) did for
  the passport site. Guessing its API paths would be inventing facts about a government site.

### 12. `nepalpolice.gov.np` — partial, and must be crawled again
- Run `2026-10-13T064131Z`: **759 pages, 190 MB** (511 HTML, 247 PDF, 1 .docx), **0 images** — the
  priority ordering working, against moha's 27%.
- Killed by Claude Code's background-process memory reaper, so `closed()` never ran and no report was
  written. The report on disk was **reconstructed** afterwards and says `unknown_process_died`, with
  every unknowable counter `null` rather than `0`.
- **A hard kill cannot be resumed** — Scrapy flushes `requests.seen` only on a clean close — so this
  needs a fresh crawl, not a resume.

### 14. `ssf.gov.np` — complete
- Run `2026-10-13T074727Z`: **417 pages, 263 MB** (237 HTML, 158 PDF, 22 images).
- `stopped_because: nothing_left_to_fetch`, with `dropped.by_depth: 0` and the budget untouched —
  nothing behind a wall, so this one is genuinely finished.
- The 22 images were fetched **last**, after all text and documents, because budget remained. That is
  priority working as ordering rather than skipping.

### 2, 3. `donidcr.gov.np`, `dotm.gov.np` — in progress
- Started `2026-10-13T0833`, both at 10 s per request by their own robots.txt. Live reports say
  `stopped_because: running`, `in_progress: true`.
- A report left saying `in_progress: true` after a crawl stops means **the run died**, not that it is
  still alive. Read it together with `written_at`.

### 8, 13. `immigration.gov.np`, `election.gov.np` — blocked on certificates
- `immigration` has 3 empty runs from 2026-10-10. `election` has never been attempted.
- Both send an **incomplete certificate chain**. The fix is to supply the missing intermediate so
  verification still ends at a real root — **never** to disable verification, and there is
  deliberately no such option in the config.
- The spider **fails closed**: without `crawler/certs/<domain>.pem` it refuses to start.
- `crawl-targets.md` noted election's leaf certificate as expiring 2026-10-10. **If it has expired,
  no intermediate will fix it** and that site is blocked until the government renews it. Not checked.

### 4, 6, 7, 10, 11, 15 — not started
`ird.gov.np`, `ocr.gov.np`, `dofe.gov.np`, `mofa.gov.np`, `nepalconsular.gov.np`, `customs.gov.np`.
All six set `Crawl-delay: 10` in their own robots.txt, so at the 50,000-request cap each is up to
~139 hours (about 5.8 days) if it runs to the cap. Crawls are resumable, so these are meant to be
stopped and continued rather than finished in one sitting. Expect some to be JS-driven like `nepal.gov.np`; the `no_links_discovered` verdict exists
so that shows up instead of passing for a finished crawl.

## Reading the reports

`stopped_because` is the field that matters, and the distinctions are deliberate:

| Value | Meaning |
|---|---|
| `nothing_left_to_fetch` | the frontier was genuinely exhausted |
| `budget_exhausted` | **we stopped early** — a request was actually refused |
| `no_links_discovered` | a seed answered but no followable link was ever found |
| `outage` | no seed answered at all — says nothing about the site's content |
| `interrupted` | Ctrl-C or a non-clean close |
| `running` | a mid-crawl snapshot, **not** a finished run |
| `unknown_process_died` | reconstructed after a hard kill; counters are partly unknowable |

Two rules for any code that reads these:

- **An unknown is `null`, never `0` or `false`.** A reconstruction cannot know whether a run hit its
  budget, so it writes `null`; `false` would assert we were not cut short. Every such field is listed
  in `reconstruction.unknown_fields`.
- **Test `is False`, not falsiness** — `null` is falsy, and treating "unknown" as "fine" is the exact
  mistake the null rule prevents.

## Known defects in this data

- **`schema_version` is still 1 across three different report shapes.** The nine passport runs have
  no report at all; `moha` has no `in_progress` field; the rest are current. A reader testing
  `in_progress is False` **misclassifies moha as unfinished**, though it closed cleanly at its budget.
  Tracked as step 011c.
- **`max_requests = 50000` and `depth_limit = 15` are chosen, not measured.** Only the passport site's
  depth was ever measured, which is why it stays pinned at 5.
- **No memory ceiling on this machine.** Scrapy's `MEMUSAGE` guard cannot fire without the `resource`
  module, which Windows lacks.
- **Coverage is not recorded in the database.** CLAUDE.md requires it; there is no crawl-status table
  yet, so these JSON files are the only record.
