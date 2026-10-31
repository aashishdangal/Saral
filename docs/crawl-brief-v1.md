# Crawl brief: Saral V1 coverage (for a Claude Code web session)

Written 2026-10-31 from `docs/coverage-scope.md`. The developer runs this crawl in a **Claude Code
web (cloud) session** so the home PC can be off. Everything after the crawl (processing, OCR,
chunking, embedding, loading) still runs **locally**, as CLAUDE.md requires.

Read first, in this order: `CLAUDE.md`, `docs/coverage-scope.md`, this brief,
`crawler/sites.toml` (its header documents every config key), `docs/crawl-targets.md`
(how recon was done for the existing 17 sites), `scripts/run_crawls.py` (how parallel runs are
bounded and resumed).

---

## 0. Hard rules (non-negotiable)

1. **Official government sources only.** No news, blogs, wikis or third-party guides.
2. **Politeness:** respect `robots.txt`; at least 2 s between requests per domain (`download_delay`
   cannot go below 2.0; honour any larger `Crawl-delay`); the Saral User-Agent with its contact
   address (already set in the crawler). Never parallelise requests to one host.
3. **Never guess a URL.** `extra_seeds` may only contain URLs that were actually opened and
   returned real content in this session. A guessed `/citizen-charter` is a made-up fact.
4. **`data/` never goes to GitHub** (CLAUDE.md). No `git add` of anything under `data/`, no Git
   LFS, no release assets, no second repo. Nothing secret in any file or log.
5. **Do not commit or push anything.** Config and recon changes are delivered as a patch (step 5)
   and reviewed and committed locally by the planner.
6. **Privacy:** do not crawl or keep lists of named individuals (candidate lists, staff transfer
   lists, sanctions lists, injured lists). For DAO "office cards" keep the office and the chief
   district officer's TITLE, not personal phone numbers or personal details.
7. **When something is unclear or a check fails, stop and report.** Do not improvise around it.

## 1. Step 0: environment checks (stop on any failure)

| Check | How | If it fails |
|---|---|---|
| Python 3.12 and requirements install | `python -m venv .venv`; install `requirements.txt` (Linux paths in the cloud are fine) | report |
| Scrapy runs | `scrapy crawl gov_site -a domain=ocr.gov.np -s CLOSESPIDER_PAGECOUNT=5` | report the error |
| **Outbound access to .gov.np** | fetch the homepage of `moha.gov.np`, `dotm.gov.np`, `nepalpassport.gov.np` with the crawler's User-Agent | **stop**: some Nepali government sites block foreign datacenter IPs; report which ones |
| TLS intermediates | `crawler/certs/` + `scripts/fetch_intermediates.py` (immigration/election need them) | report |
| **Disk space** | `df -h` | the last full crawl of 17 sites was **36 GB raw**; report the free space before starting |
| **Delivery channel: Google Drive via rclone** (developer's choice, 2026-10-31; setup in section 6) | install rclone; confirm the `gdrive` remote works from the environment variables: `rclone lsd gdrive:` then upload and delete a tiny test file | **stop and ask**; never fall back to GitHub (rule 4) |

## 2. Scope of the crawl

### A. Existing sites to re-crawl or extend

| Site | Why | What to do |
|---|---|---|
| `dotm.gov.np` | Driving licence and vehicle registration procedures are missing (only 102 chunks today) | Recon first: find the public procedure / citizen-charter / FAQ pages. The application portals (`applydl.dotm.gov.np`, `applydlnew.dotm.gov.np`) are login/application systems: crawl only public information pages there, never forms behind login. Add verified pages as `extra_seeds`; add a portal host to `allowed_hosts` only if it serves public info pages. |
| `ocr.gov.np` | Company registration procedure thin (88 chunks) | Recon for the procedure, fee schedule and charter; seed what is verified. |
| `donidcr.gov.np` | Vital registration (birth/death/marriage/migration) citizen-facing steps; NID appointments and corrections | Recon; seed verified procedure pages. |
| `moest.gov.np` | Study-abroad no-objection letter (NOC) procedure | Recon; seed the verified NOC pages. |
| `nepalpolice.gov.np` | Confirm the police-clearance procedure page is captured | Recon; seed it if found. |
| `nepalpassport.gov.np` | Freshness only. Its `depth_limit = 5` is **measured and pinned**: do NOT raise it. | A normal re-crawl. |

### B. New federal sites (domains are `TODO_VERIFY`: confirm each by opening it)

| Service | Expected domain | Recon to do before adding |
|---|---|---|
| Land registration (malpot) | `dolma.gov.np` | Is it the Department of Land Management and Archive? robots.txt, Crawl-delay, sitemap, server- vs client-rendered (as in `docs/crawl-targets.md`). |
| Business / industry registration | `doind.gov.np` | Same recon. |
| Health insurance enrolment | `hib.gov.np` | Same recon. |
| Senior citizen / social security allowance | `mofaga.gov.np` | Same recon; find the allowance eligibility/process pages. |

Add each confirmed site as a `[sites."<domain>"]` block in `crawler/sites.toml` with only measured
values (defaults otherwise), and record its recon in `docs/crawl-targets.md` in the same format as
the existing rows. A site that only renders in a browser (as `nepal.gov.np` did) is **not**
crawled: record the finding and move on.

### C. District Administration Offices (77): office card + citizen charter only

1. **Find the official list first.** Locate moha.gov.np's list of District Administration Offices
   (or an equally official directory). Record the page URL. Build the DAO site list **from that
   page**, never from a guessed pattern like `dao<district>.moha.gov.np` (`TODO_VERIFY`).
2. For each DAO site: verify it opens, then crawl **only**:
   - the contact / about page (address, phone, email, office hours, chief district officer's title);
   - the citizen charter (नागरिक बडापत्र) page and the charter document it links to.
   Use a small, stated budget per DAO (e.g. `depth_limit = 3`, `max_requests = 1500`: CHOSEN, not
   measured; say so in the config comment) and record per-DAO coverage.
3. **Shared hosts:** if the DAO sites share a document host (e.g. `giwmscdnone.gov.np`, already
   shared by donidcr and dotm), `scripts/run_crawls.py` puts them in one lane and runs them
   serially. That is correct (politeness), but it makes the DAO crawl long. Estimate the time
   before starting and report it.
4. Notices, news, tenders, staff lists, photo galleries on DAO sites are **out of scope**.

### D. Local levels (753): contacts only

1. Find an official directory of all local levels (MoFAGA's local-level list, `TODO_VERIFY`, or an
   equally official source). Record its URL.
2. Crawl **only the directory pages** needed to capture, per local level: name, type
   (metropolitan / sub-metropolitan / municipality / rural municipality), district, province,
   official website, phone, email.
3. **Do not crawl the 753 municipal websites** in this brief.

## 3. How to run

- One site: `scrapy crawl gov_site -a domain=<domain>` (see the `sites.toml` header for resume and
  reconstruct).
- Many sites, bounded: `python scripts/run_crawls.py --dry-run` first, then
  `python scripts/run_crawls.py --deadline <hours>h --max-parallel <n>`. Runs stop cleanly at the
  deadline and can be continued later with `--reconstruct-from <run>` (see the script's docstring).
- Raw output lands in `data/raw/<domain>/<run>/` with a `coverage.json` per run. **Never modify
  raw files.**

Suggested order (value first, so a partial result is still useful): A (dotm, ocr, donidcr, moest,
nepalpolice) → B (the four new sites) → D (local-level directory) → C (DAOs) → A (nepalpassport
refresh).

## 4. What to report (a file `crawl-report-v1.md` inside the delivered archive)

Per site: domain, recon findings (robots, delay, sitemap, rendering), seeds used and how each was
verified, pages and documents fetched, `coverage.json` status (finished / budget_exhausted /
deadline), anything blocked, and raw size. For C and D: the URL of the official list used, how
many of the 77 DAOs and 753 local levels were captured, and which were not (with why). Problems
and anything that needs a human decision, listed separately.

## 5. Delivery

1. `tar` + compress `data/raw/<each crawled domain>/<each new run>/` (only the runs made in this
   session) into one or more archives, plus `crawl-report-v1.md`.
2. `git diff > crawl-config-v1.patch` for `crawler/sites.toml`, `docs/crawl-targets.md` and any
   other config or doc change. **Do not commit.** Put the patch in the archive.
3. Write `SHA256SUMS` (one line per archive file: `sha256sum *.tar.zst crawl-report-v1.md
   crawl-config-v1.patch > SHA256SUMS`), then upload everything to Google Drive (section 6):
   `rclone copy <archive dir> gdrive:crawl-v1-<date> --progress`. Then list the remote folder and
   confirm every file and its size arrived. Never through GitHub.
4. Back on the PC (planner's job, not the cloud session's): unpack into `data/raw/`, review and
   commit the patch through the normal step loop, then process → chunk → embed → load locally and
   measure storage against `docs/coverage-scope.md` section 5.

## 6. Google Drive setup (the developer does this BEFORE starting the session)

Why `drive.file`: with that scope rclone can only see and change files **it created**. The token
cannot read the rest of the Drive. Do everything below on the PC.

1. **Check Drive space.** A free account has 15 GB shared with Gmail and Photos; the compressed
   crawl is expected to be several GB. Free space first if needed.
2. **Install rclone on the PC** (from rclone.org, or `winget install Rclone.Rclone`).
3. **Create the remote:** `rclone config` → `n` (new remote) → name `gdrive` → storage `drive` →
   leave client_id/secret blank → **scope: `drive.file`** → root folder ID blank → no advanced
   config → **auto config: yes** (a browser opens; sign in with the Google account to use) → no
   shared drive → confirm.
4. **Get the values the cloud session needs:** run `rclone config show gdrive`. It prints a
   `token = {...}` line. **This token is a secret:** never paste it into a file in the repo, a
   commit, an issue, or chat with anyone.
5. **In the Claude Code web environment settings** (not in the repo), add these environment
   variables. rclone reads them as the `gdrive` remote, so no config file is needed:
   - `RCLONE_CONFIG_GDRIVE_TYPE` = `drive`
   - `RCLONE_CONFIG_GDRIVE_SCOPE` = `drive.file`
   - `RCLONE_CONFIG_GDRIVE_TOKEN` = the whole `{...}` token value from step 4
6. **After the crawl is downloaded and verified, revoke the token:** Google Account → Security →
   Third-party access → remove rclone (or `rclone config delete gdrive` on the PC and re-create
   when needed).

**Downloading on the PC** (the planner can do this step):
`rclone copy gdrive:crawl-v1-<date> E:\Projects\Saral\data\incoming\crawl-v1-<date> --progress`, then
verify every file against `SHA256SUMS` (`Get-FileHash -Algorithm SHA256 <file>` in PowerShell)
before unpacking into `data\raw\`. A file that does not match is downloaded again, never used.

---

## Prompt to paste into Claude Code web

```text
You are running a polite, bounded web crawl for the Saral project (a Nepal government-services
information site). Work only in this repository.

1. Read, in order: CLAUDE.md, docs/coverage-scope.md, docs/crawl-brief-v1.md,
   crawler/sites.toml (its header documents every config key), docs/crawl-targets.md,
   scripts/run_crawls.py. docs/crawl-brief-v1.md is your task; follow it exactly.

2. Obey its section 0 hard rules at all times. In particular:
   - official government sources only;
   - respect robots.txt and at least 2 seconds between requests per domain; never lower
     download_delay below 2.0; honour any larger Crawl-delay;
   - never guess a URL: only add seeds you have opened and seen real content on;
   - NEVER git add, commit or push anything, and never put anything under data/ on GitHub in any
     form (no LFS, no release assets, no other repo);
   - do not collect lists of named individuals; for DAO office cards keep office details and the
     chief district officer's title only.

3. Start with section 1 (Step 0 environment checks). Report the result of every check to me
   before crawling. The raw-data archive goes to my Google Drive with rclone, using the
   RCLONE_CONFIG_GDRIVE_* environment variables I have set (section 6): install rclone, run
   `rclone lsd gdrive:` and upload-then-delete a tiny test file. Never print, log or write the
   token anywhere. If outbound access to .gov.np sites fails, or there is not enough disk space,
   or the gdrive remote does not work, STOP and ask me.

4. Then work through section 2 in the order given in section 3 (A -> B -> D -> C -> nepalpassport
   refresh). For every new site or seed, do the recon first and tell me what you found. Add sites
   to crawler/sites.toml with measured values only and comment anything chosen rather than
   measured.

5. Before any long run, tell me the estimated duration and raw size, and wait for my OK.

6. At the end, follow section 4 (write crawl-report-v1.md) and section 5 (archive the new raw
   runs plus crawl-config-v1.patch, write SHA256SUMS, upload to gdrive:crawl-v1-<date>, and
   confirm every file arrived). Do not commit.

If anything is unclear, or a check fails, or a site behaves unexpectedly (blocks us, needs a
browser, needs a login), stop and ask me instead of working around it.
```
