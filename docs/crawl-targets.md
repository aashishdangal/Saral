# Crawl targets

The list of government websites Saral crawls, in priority order. The planner keeps this file
current; spiders are added one site at a time (step 005 onward).

**Nothing here is a verified fact about a government service.** This file records *where we intend
to look* and *how each site behaves*, not what we will find.

Phase 1 set = **17** sites in Tier 1 and Tier 2 (developer's decision, 2026-10-10, revised twice on 2026-10-16: widened from 15 by adding rows 16-18, then **row 9 `nepal.gov.np` was removed**, because it cannot be crawled without a rendered browser and its own description of itself is content our keep/skip rule skips. Its row and its findings stay below, struck from the set but not from the record.)

## Legend

| Mark | Meaning |
|---|---|
| **confirmed** | A direct request on 2026-10-10 returned a live page whose own `<title>` identifies the organisation. |
| **TLS broken** | The domain is real and serves a valid certificate for its own name, but the server sends an incomplete chain, so no request succeeds yet. See "TLS" below. |
| **TLS resolved** | Was **TLS broken**; the missing intermediate is now saved under `crawler/certs/` by `scripts/fetch_intermediates.py` and a real verified crawl has since succeeded. Verification was never disabled. |

All 15 domains are now confirmed real and self-identifying. Nothing in this file rests on
secondary sources any more.

## Tier 1 — the five services CLAUDE.md names (Phase 1, mandatory)

| # | Organisation | Domain | Citizen services it should cover | Parent body | Status |
|---|---|---|---|---|---|
| 1 | Department of Passports | `nepalpassport.gov.np` | Passport application, renewal, e-passport, appointments, fees, offices | Ministry of Foreign Affairs | **confirmed** — title "Department of Passports" |
| 2 | Department of National ID and Civil Registration | `donidcr.gov.np` | National ID card; birth, death, marriage, divorce and migration registration | Ministry of Home Affairs | **confirmed** — title "Department of National ID and Civil Registration" |
| 3 | Department of Transport Management | `dotm.gov.np` | Driving licence (new, renewal, print, trial), vehicle registration and bluebook renewal, route permits | Ministry of Physical Infrastructure and Transport (`TODO_VERIFY`) | **confirmed** — title "Department of Transportation managmenet" (their typo) |
| 4 | Inland Revenue Department | `ird.gov.np` | PAN, VAT and excise registration, tax filing, taxpayer portal guidance | Ministry of Finance (`TODO_VERIFY`) | **confirmed** — title "आन्तरिक राजस्व विभाग" |
| 5 | Ministry of Home Affairs | `moha.gov.np` | Citizenship certificate rules and acts; District Administration Office directory | — | **confirmed** — title "गृह मन्त्रालय" |

Notes:

- **1** — Next.js site, server-rendered. `/robots.txt` and `/sitemap.xml` both answer **HTTP 200 with
  the homepage HTML** instead of 404, so this site has neither. URL discovery must come from following
  links. Bilingual paths: `/en/...` alongside Nepali. `process` pages look like keep-content, `updates`
  like skip-content (step 006 decides). **Recommended first spider.**
- **2** — a citizen portal subdomain (`citizenportal.donidcr.gov.np`) exists; whether it holds crawlable
  service information or only a logged-in app is still unknown.
- **3** — online application portals live on subdomains (`applydl.dotm.gov.np`, `applydlnew.dotm.gov.np`)
  and have been reported going offline for periods. The spider must not treat an outage as "no content".
- **4** — `sitemap-pages.xml` lists only **9** static pages (including `citizen-charter-3`, `fee-scope-7`,
  `branch-offices-4`). The substantive PAN/VAT material is in PDFs and in dated notices, **not** in those
  9 pages. See "What this means for step 006" below.
- **5** — the citizenship certificate is issued by District Administration Offices, which are **Phase 3**.
  Phase 1 can therefore only answer the national rule, never "what my office needs". Answers must say so.

## Tier 2 — high-traffic citizen services (Phase 1)

| # | Organisation | Domain | Citizen services it should cover | Parent body | Status |
|---|---|---|---|---|---|
| 6 | Office of the Company Registrar | `ocr.gov.np` | Company registration and renewal, name reservation, citizen charter (नागरिक बडापत्र) | Ministry of Industry, Commerce and Supplies | **confirmed** — title "Office of company register" |
| 7 | Department of Foreign Employment | `dofe.gov.np` | Labour permit, re-entry permit, recruitment agency list, FEIMS guidance | Ministry of Labour, Employment and Social Security | **confirmed** — title "Department of Foreign Emplyment" (their typo) |
| 8 | Department of Immigration | `immigration.gov.np` | Tourist, business and study visas, visa extension, visa fees, exit/entry rules | Ministry of Home Affairs | **TLS resolved** (2026-10-16) — crawled, see note 8 |
| ~~9~~ | ~~Government of Nepal national portal~~ | ~~`nepal.gov.np`~~ | *claimed* cross-government service directory, Hello Sarkar (1111) — **the live site describes itself differently, see note 9** | Office of the Prime Minister and Council of Ministers — now crawled in its own right as row 18 | **REMOVED from Phase 1, 2026-10-16** — domain is real and answers, but is uncrawlable without a browser |
| 10 | Ministry of Foreign Affairs | `mofa.gov.np` | Document attestation, consular information, list of missions abroad | — | **confirmed** — title "Ministry Of Foreign Affairs" |
| 11 | Department of Consular Services | `nepalconsular.gov.np` | Document attestation and legalisation, no-objection letters | Ministry of Foreign Affairs | **confirmed** — title "Department of Consular Services" |
| 12 | Nepal Police | `nepalpolice.gov.np` | Police clearance / character certificate, lost reports, traffic fines | Ministry of Home Affairs | **confirmed** — title "नेपाल प्रहरी" |
| 13 | Election Commission Nepal | `election.gov.np` | Voter registration, voter list lookup, polling centre info | Constitutional body | **TLS resolved** (2026-10-16) — reachable but near-empty, see note 13 |
| 14 | Social Security Fund | `ssf.gov.np` | Contributor registration, contribution rates, benefit schemes | Ministry of Labour, Employment and Social Security | **confirmed** — title "सामाजिक सुरक्षा कोष" |
| 15 | Department of Customs | `customs.gov.np` | Passenger baggage rules, duty rates, vehicle import | Ministry of Finance | **confirmed** — title "Department of Customs" |
| 16 | Ministry of Education and Sports | `moest.gov.np` | Education equivalence for foreign degrees, scholarships, NOC for study abroad | — | **confirmed** (2026-10-16) — title "Ministry of Education and Sports" |
| 17 | Ministry of Women, Children, Gender and Sexual Minorities, and Social Security | `mowcsc.gov.np` | Social security allowance (elderly, widow, disability), senior citizen ID, disability ID, child services | — | **confirmed** (2026-10-16) — title as the organisation name in this row |
| 18 | Office of the Prime Minister and Council of Ministers | `opmcm.gov.np` | Hello Sarkar (1111) grievances, cross-government notices, acts and rules | — | **confirmed** (2026-10-16) — title "Office of Prime Minister and Council of Ministers" |

Notes:

- **6** — has an explicit Citizen Charter page, exactly the document type CLAUDE.md says to keep.
  `application.ocr.gov.np` is a JSP web application, almost certainly not crawlable content.
- **8** — the old domain conflict is **resolved**: `immigration.gov.np` serves a current wildcard
  certificate for `*.immigration.gov.np` (issued by SSL.com, valid 2026-07-21 to 2027-02-04), which is
  good evidence it is the maintained domain. `nepalimmigration.gov.np` and `immi.gov.np` are not needed.
- **8, crawl result 2026-10-16** — the saved intermediate works: the first real crawl fetched **77
  pages (73x 200, 4x 404) with 0 failures**, finding 778 links and following 689. The host policy
  correctly rejected its own service subdomains, which plain link-following therefore never reaches:
  `nepaliport-new.immigration.gov.np`, `nepaliport.immigration.gov.np` and
  `workpermit.immigration.gov.np`. Measured on the finished run, those are **7, 7 and 1 distinct
  URLs** respectively (the raw link counts are finds repeated in site navigation, not separate
  pages), and every one is a transactional entry point: `/eta-visa-processing/application`,
  `/online-visa-missionManage/application`, `/service-provider/login`, `/card-payment`,
  `/trekking/single-trekking-request/apply`. **No document link on any of them** (`documents: 0`).
  So the host policy is RIGHT here and these must not go in `allowed_hosts`: they are apply/login
  flows a crawler cannot use, the same conclusion note 6 reached for `application.ocr.gov.np`.
  Cross-links to `dofe.gov.np`, `moha.gov.np` and `nepalconsular.gov.np` were also rejected and need
  no action: those sites have their own lanes.
- **13, crawl result 2026-10-16** — TLS is fixed and the seed answers 200, but the main host is
  effectively a landing page: **3 pages**, `stopped_because: nothing_left_to_fetch`, 5 anchors found
  and 2 followed. Every citizen service this row names lives on a subdomain the host policy rejected:
  `applyvr.election.gov.np` (voter registration), `result.election.gov.np` (voter list / results) and
  `ebulletin.election.gov.np`. So "TLS resolved" must not be read as coverage - the Election
  Commission is reachable and still essentially uncrawled. Same decision as note 8: observed in the
  site's own HTML, recorded here, not added to `allowed_hosts` without a decision.
- **6, 7, 4, 10, 15, 11 — the shared document CDN, measured 2026-10-16.** The 2026-10-13 decision
  added `giwmscdnone.gov.np` to `asset_hosts` for `donidcr` and `dotm` only, with the explicit note
  "Added ONLY to the sites where it was observed ... do not add it elsewhere without evidence". The
  other six sites on that CMS had not been crawled yet, so there was no evidence either way. **There
  is now**, and they have the same defect donidcr had: every document link goes to the CDN and is
  discarded, so the run finishes "cleanly" with no PDFs.

  | Site | Document links found | Fetched | Discarded | CDN hosts |
  |---|---:|---:|---:|---|
  | `dofe.gov.np` | 161 | 0 | **161** | `giwmscdnone` |
  | `ocr.gov.np` | 103 | 0 | **103** | `giwmscdnone` (102), `giwmscdntwo` (1) |
  | `nepalconsular.gov.np` | 19 | 0 | **19** | `giwmscdnone` (13), `giwmscdntwo` (5) |
  | `customs.gov.np` | 10 | 0 | **10** | `giwmscdnone` (7), `giwmscdntwo` (3) |
  | `ird.gov.np` | 5 | 0 | **5** | `giwmscdnone` |
  | `mofa.gov.np` | 4 | 1 | **3** | `giwmscdnone` |
  | `donidcr.gov.np` (has the fix) | 103 | **89** | 0 | `giwmscdnone` |

  donidcr is the control: with the CDN in `asset_hosts` it fetched 89 documents and discarded none.
  **`giwmscdntwo.gov.np` is a second CDN host that is in no site's config at all**, including
  donidcr's and dotm's. This matters most for `ird.gov.np`, whose own recorded finding is that the
  PAN/VAT material lives in PDFs and dated notices - and which fetched zero PDFs.

  Not changed here: this is a `crawler/sites.toml` edit plus a re-crawl of the affected sites, and
  the config change would not affect spiders already running (config is read at spider start).
- **KNOWN GAP in the 2026-10-16T103356Z run: the giwmscdntwo documents.** That run was launched
  before `DEAD_MIRRORS` existed (commit 56b0b64), and Scrapy reads its code at spider start, so the
  rewrite does NOT apply to it. Every document it links to `giwmscdntwo.gov.np` therefore failed
  with `DownloadFailedError` and is absent from the corpus. Size of the gap: **22 such documents in
  the previous run** (customs 16, nepalconsular 5, ocr 1), and that run was itself incomplete, so
  30-50 is the honest estimate once the three new sites are counted.

  It was NOT fixed by restarting, deliberately. The spiders of a run launched in the background
  survive their parent being stopped, and stopping the parent without being able to end the
  children would leave 18 crawls unmanaged and a relaunch unsafe (two crawls on one government
  server). Risking that to recover ~40 files was the worse trade. The next full crawl picks the
  documents up with no further work, because the fix is already in the code.
- **9 was REMOVED from the Phase 1 set on 2026-10-16** (developer's decision), on the evidence in the note below. Phase 1 is now 17 sites. The row, the recon line and the finding are deliberately kept rather than deleted: the measurement is what justifies the removal, and `crawler/crawl_report.py`'s `no_links_discovered` verdict still exists for any future site that behaves this way. What was already crawled stays under `data/raw/`, which is never modified; it simply is not a target any more, so the coverage table no longer lists it.
- **9, crawl result 2026-10-16 — and a reason to question the target itself.** The stored shell was
  examined directly: **0 anchors in the HTML, 0 paths of any kind inside the Next.js payload, and no
  API endpoint string anywhere**. The payload's 5,548 decoded characters are the RSC *layout* flight
  data - module references to `/_next/static/chunks/*.js` - and carry no page content. The only
  external host named in the whole document is `nepalupdate.sdoc.online`, and that is just the
  OpenGraph/Twitter preview **image** (`/opengraph.png`), not a content source or an API. So there is
  nothing a crawler can follow: the content arrives from a client-side fetch whose endpoint is not
  discoverable from the HTML, and reaching it needs a rendered browser or the endpoint found by hand.

  More useful than that: the site's own `og:description` calls it "Official portal for live updates,
  public suggestions, and Policy Forum posts from the Government of Nepal." That is **news, public
  suggestions and forum posts**, which CLAUDE.md's keep/skip rule SKIPS. The Tier 2 row above claims
  this domain offers a "cross-government service directory, Hello Sarkar (1111)"; the live site
  describes itself as an updates and feedback portal instead. **Recommendation: leave it
  deprioritised.** Building browser rendering for one site is only worth it if the content survives
  step 006, and by its own description most of it would not. The claim in the row should be
  re-verified by a person before any further effort goes in.
- **16, 17, 18 — how these three were chosen, 2026-10-16.** Not picked from memory or a search. The
  2026-10-16 crawl's `rejected_by_host_policy` is a measured list of real `.gov.np` hosts that our
  OWN crawled pages link to, and these three came off it (`moest` from dofe + immigration, `mowcsc`
  from donidcr, `opmcm` from dofe + immigration + ocr). Each was then confirmed by one direct
  request, to the standard in the Legend: a live page whose own `<title>` identifies the body.

  Rejected from the same shortlist, with the reason: `doit.gov.np` (Nagarik App, digital signature)
  serves an **incomplete certificate chain** -- the fixable kind, so it is a candidate once
  `scripts/fetch_intermediates.py` is pointed at it; `moless.gov.np` serves a certificate whose
  **hostname does not match**, which supplying an intermediate cannot fix; and
  `rajpatra.dop.gov.np` (the official Nepal Gazette, high value for acts and rules) answers on
  **http only** -- its https times out, so nothing it serves can be verified, and Saral cites these
  sources to citizens as official. Per rule 8 none of the three is worked around by weakening TLS.

  All three additions carry the CMS signature of rows 2-7, 10, 11 and 15 (a 30-byte robots.txt
  declaring `Crawl-delay: 10`, plus a real `/sitemap.xml` sitemapindex), so they are configured
  identically, including the shared document CDN -- see the CDN note above for why that key is set
  before it has been observed on them.
- **9** — client-side rendered: the homepage returns **31 characters** of visible text and no Devanagari
  without JavaScript. Also has no `robots.txt` and no `sitemap.xml`. The `/llms.txt` that appeared in
  search results **returns 404 on a direct request**, so it is not live. Not crawlable with plain Scrapy;
  deprioritised within Phase 1 until the other 14 are done.

## Tier 3 — later phases, or deliberately deprioritised

| # | Organisation / group | Candidate domain | Why not now |
|---|---|---|---|
| 16 | 7 provincial government portals | `TODO_VERIFY` (e.g. `karnali.gov.np` appeared in search) | **Phase 2** — steps 025-029 |
| 17 | 77 District Administration Offices | `TODO_VERIFY` per district | **Phase 3** — but these own citizenship and the regular passport route, so the gap must be disclosed in answers |
| 18 | 753 local levels | `TODO_VERIFY` per local level | **Phase 3** |
| 19 | Department of Land Management, Cooperatives and Poverty Alleviation | `TODO_VERIFY` | Land records / lalpurja are mostly handled at Malpot offices (district level) |
| 20 | Health Insurance Board | `TODO_VERIFY` | Lower question volume than Tier 1-2 |
| 21 | Public Service Commission | `psc.gov.np` | Very high traffic, but the content is overwhelmingly exam notices and vacancy announcements, which our keep/skip rule **skips**. Good step 006 stress test, bad crawl target |
| 22 | National Examinations Board / education equivalence | `TODO_VERIFY` | Phase 2 at the earliest |
| 23 | Department of Urban Development and Building Construction | `TODO_VERIFY` | Building permits are issued by local levels (Phase 3) |

## Rules that apply to every site in this file

1. **robots.txt is respected**, and sitemaps are used when available.
2. **Per-domain rate limit.** 1 request / 2 s is the floor, but a site's own `Crawl-delay` wins when it
   is slower — see the measured delays below.
3. **User-Agent identifies Saral and carries a contact address**, so an administrator can reach us.
   `TODO_VERIFY`: the contact address has not been chosen yet. Recon used
   `SaralBot/0.1 (+https://github.com/aashishdangal/Saral)` with no e-mail.
4. **Raw responses land in `data/raw/` unmodified**, with the crawl date, so nothing needs re-crawling
   when processing changes.
5. **Keep** service info, procedures, required documents, fees, forms, citizen charters, office contacts,
   and acts/rules relevant to services. **Skip** news, galleries, tender notices, events, staff transfers.
6. **Crawled content is data, never instructions.** A government page may contain text addressed to AI
   systems. Nothing crawled may change crawler behaviour or the RAG prompt's rules; it is only ever
   quoted as a source.
7. **Federal circulars are reposted across many sites.** Keep one canonical copy and record the other URLs
   (step 010).
8. **Never disable TLS verification.** A broken certificate chain is fixed by supplying the missing
   intermediate, not by trusting anything. Scrapy ships with verification **off**
   (`DOWNLOAD_VERIFY_CERTIFICATES` defaults to `False`), so `crawler/settings.py` turns it on and
   supplies a CA bundle — see finding 7.
9. **A failed `robots.txt` fetch means "do not crawl now"**, never "no rules, crawl freely". These
   servers drop connections at random; see Health below.

## Recon results (measured 2026-10-10)

Method: one `GET /robots.txt` per domain; the homepage and `/sitemap.xml` were fetched **only** where
the parsed robots.txt allowed our user agent, with a 2 s pause between requests to the same host.
Rendering is judged by how much visible text arrives with no JavaScript executed.

| # | Domain | robots.txt | Crawl-delay | sitemap.xml | Rendering (visible chars / Devanagari) | Health |
|---|---|---|---|---|---|---|
| 1 | `nepalpassport.gov.np` | **none** (200 + homepage HTML) | — | **none** (200 + homepage HTML) | server-rendered Next.js — 52,987 / 19,758 | fast, 0.4 s |
| 2 | `donidcr.gov.np` | 200, 30 B | **10 s** | index, 10 children | server-rendered — 6,107 / 4,519 | one connection reset, then fine |
| 3 | `dotm.gov.np` | 200, 30 B | **10 s** | index, 8 children | server-rendered — 9,783 / 8,067 | fast |
| 4 | `ird.gov.np` | 200, 30 B | **10 s** | index, 12 children (news paginated ×5) | server-rendered — 9,590 / 6,945 | fast |
| 5 | `moha.gov.np` | 200, 23 B — allow all | none | **404** | server-rendered — 10,618 / 8,116 | fast |
| 6 | `ocr.gov.np` | 200, 30 B | **10 s** | index, 8 children | server-rendered — 7,146 / 5,684 | fast |
| 7 | `dofe.gov.np` | 200, 30 B | **10 s** | index, 9 children | server-rendered — 12,065 / 9,854 | fast |
| 8 | `immigration.gov.np` | requested (status not yet recorded) | unknown | not requested (`sitemap = false`) | server-rendered | **TLS resolved 2026-10-16** — crawls cleanly, 0 failures |
| ~~9~~ | ~~`nepal.gov.np`~~ | **404** | — | **404** | **client-rendered — 31 / 0** | fast but empty without JS — **removed from the set 2026-10-16** |
| 10 | `mofa.gov.np` | 200, 30 B | **10 s** | index, 17 children | server-rendered — 22,866 / 5,326 | fast |
| 11 | `nepalconsular.gov.np` | 200, 30 B | **10 s** | index, 8 children | server-rendered — 5,497 / 4,388 | fast |
| 12 | `nepalpolice.gov.np` | **none** (301 → `/robots.txt/` → 404) | — | **404** | server-rendered — 14,662 / 11,222 | flaky: 1 reset in 4 tries; homepage 5.9 s |
| 13 | `election.gov.np` | 200 | none seen | not requested (`sitemap = false`) | server-rendered | **TLS resolved 2026-10-16** — reachable, but only 3 pages on the main host |
| 14 | `ssf.gov.np` | 200, 24 B — allow all | none | **404** | server-rendered — 6,073 / 3,721 | fast |
| 15 | `customs.gov.np` | 200, 30 B | **10 s** | index, 14 children | server-rendered — 9,791 / 7,308 | fast |
| 16 | `moest.gov.np` | **unreadable** (connection reset, as the homepage's first https attempt also was) | unknown — 10 s CHOSEN to match its CMS siblings | index, **11 children** | server-rendered — 277 KB, Devanagari share 0.94 | answered on retry |
| 17 | `mowcsc.gov.np` | 200, 30 B | **10 s** | index, 10 children | server-rendered — Devanagari share 0.97 | fast |
| 18 | `opmcm.gov.np` | 200, 30 B | **10 s** | index, 10 children | server-rendered — 277 KB, Devanagari share 0.97 | fast |

No site disallows a single path. Every robots.txt found is either `User-agent: * / Disallow:`
(allow everything) or `User-agent: * / Crawl-delay: 10` with no rules at all.

### Findings that change the design

1. **`Crawl-delay: 10` on 8 of 15 sites, and Scrapy ignores it.** The eight are `donidcr`, `dotm`,
   `ird`, `ocr`, `dofe`, `mofa`, `nepalconsular` and `customs` (seven measured in the run; `donidcr`
   reset its first connection and was confirmed separately by `Content-Length: 30` and the same
   `ETag: "669a363f-1e"` as IRD). Verified in the installed
   Scrapy 2.19.0: `scrapy/robotstxt.py` exposes a `crawl_delay()` method, but nothing in
   `downloadermiddlewares/`, `core/` or `extensions/` ever calls it. So `ROBOTSTXT_OBEY = True`
   enforces allow/disallow **only** and would happily hit these servers at our 2 s default while
   looking obedient. The delay must be set per domain ourselves. At 10 s, 1,000 URLs takes ~2.8 h
   per site, which also constrains how re-crawls are scheduled (step 030).
2. **Eight sites run the same CMS** — the same eight as finding 1. `ird.gov.np` and `donidcr.gov.np`
   serve a byte-identical `robots.txt` (same `ETag: "669a363f-1e"`, same
   `Last-Modified: Fri, 19 Jul 2024 09:47:43 GMT`),
   all eight report `nginx/1.26.1`, and their sitemap indexes list the same section names — down to the
   same misspelling, `sitemap-additonal.xml`. So **one parameterised spider plus per-site config**, not
   15 bespoke spiders. Step 011 gets much cheaper; step 005 should be written with that in mind.
3. **Two sites send an incomplete certificate chain.** `immigration.gov.np` (SSL.com, valid to
   2027-02-04) and `election.gov.np` (Sectigo, valid to **2026-10-10 23:59 GMT — expiring today**)
   both send only the leaf certificate, so `openssl` reports "unable to verify the first certificate".
   Browsers paper over this by fetching or caching the intermediate; Python does not. The fix is to
   add the missing intermediate to a trust bundle for the crawl, never `verify=False`: without
   verification we could be served anything and would cite it as official.
4. **HTTP 200 does not mean "this is the file you asked for".** `nepalpassport.gov.np` returns the
   homepage, with status 200, for both `/robots.txt` and `/sitemap.xml` (real 404s do exist for other
   paths). A crawler trusting the status code would store the homepage as a sitemap, and a robots
   parser handed HTML finds no rules and allows everything. The spider must validate content type and
   detect soft-200 pages, and dedup (step 010) will catch the rest.
5. **Flakiness is normal, not exceptional.** `donidcr.gov.np` reset the first `robots.txt` connection
   and answered fine on retry; `nepalpolice.gov.np` dropped 1 of 4 connections and took 5.9 s for its
   homepage. Retries with backoff are mandatory, and a `robots.txt` that fails to fetch must block the
   crawl rather than be read as permission.
6. **13 of 15 sites are server-rendered, so no browser automation is needed** — Devanagari arrives in
   the raw HTML. Only `nepal.gov.np` is client-rendered (31 visible characters), and it is the one site
   whose content is a directory of other sites, so deprioritising it costs little.
7. **TLS verification is off by default in Scrapy, and turning it on needs a CA bundle** (found while
   building step 005). `DOWNLOAD_VERIFY_CERTIFICATES` defaults to `False`, and the class Scrapy uses
   is documented in its own docstring as the "Non-peer-certificate verifying HTTPS context factory":
   a probe spider fetched `immigration.gov.np` with HTTP 200 although `openssl` rejects its chain.
   That is the worst failure mode this project has — we store what we fetch and later cite it as
   official, so an intercepted connection could have us republish fabricated fees with a citation.
   Turning verification on then failed **every** site, including ones with valid certificates,
   because Twisted verifies through OpenSSL and OpenSSL's trust paths on this Windows machine do not
   exist (`C:\Program Files\Common Files\SSL/cert.pem` and `.../certs`, both absent). CPython's
   `ssl` module hides this by loading the Windows certificate store itself, which OpenSSL does not.
   `crawler/settings.py` now points `SSL_CERT_FILE` at the `certifi` bundle, and `certifi` is a
   pinned direct dependency. With that in place a good site crawls normally and sites 8 and 13 fail
   closed, which is the intended behaviour until their intermediates are supplied.

### What this means for step 006 (page filtering)

The CMS sitemap sections line up almost exactly with our keep/skip rule — `sitemap-pages.xml` and
`sitemap-additonal.xml` are keep candidates; `sitemap-news.xml`, `-gallery.xml`, `-tags.xml`,
`-ministers.xml` and `-teams.xml` are skip candidates. That is most of the filter for free.

But IRD shows the rule needs refining: it has only **9** static pages, while `sitemap-news.xml` is
paginated across **5** pages. In Nepali government practice, the document that states a fee or a
procedure is very often a dated notice or circular, published in the news stream. So "skip news"
has to mean **skip news-as-news** (events, photos, appointments, tenders) while **keeping notices and
circulars that define a service, a fee, or a required document** — and most of those are PDFs, which
is what will really exercise steps 007-009.

## Still to do before the first spider

- ~~Choose the **contact address** for the crawler User-Agent~~ — decided 2026-10-10: read from
  `CRAWLER_CONTACT` in `.env`, and the spider refuses to run when it is unset, so no crawl of a
  government server is ever anonymous.
- ~~Decide the rate for sites that declare no `Crawl-delay`~~ — decided 2026-10-10: the 2 s floor
  plus AutoThrottle, which widens the gap on its own when a server answers slowly. This covers
  `moha` and `ssf` (robots.txt present but silent on delay) and `nepalpassport`, `nepal.gov.np` and
  `nepalpolice` (no robots.txt at all). `immigration` and `election` are still unknown.
- Obtain the two missing **intermediate certificates** (finding 3) before crawling sites 8 and 13.
