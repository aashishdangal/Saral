# Saral – Progress

Each step links to its learning note. The planner updates this file at the end of every step. Work goes straight onto `main` — no step branches, issues, or PRs (step 001 is the one exception, from before that decision). Steps can be split further when they turn out to be bigger than expected.

## Phase 1 – Federal core (Days 1–18)

### Setup
- [x] 001 Repo structure, venv, requirements, .gitignore, .env.example — [issue #1](https://github.com/aashishdangal/Saral/issues/1) · [PR #2](https://github.com/aashishdangal/Saral/pull/2) · [note](learning/001-project-setup.md)
- [x] 002 Gemini API test request from Nepal (verify key, region, quota) — [note](learning/002-gemini-api-test.md)
- [x] 003 Embedding backend on Windows (CPU baseline; GPU deliberately deferred) — [note](learning/003-embedding-backend.md)
- [x] 004 Local PostgreSQL + pgvector setup, documents/chunks schema — [note](learning/004-db-schema.md)

### Crawling and processing
- [x] 005 First Scrapy spider for one federal site, raw storage with crawl dates — [note](learning/005-first-spider.md) · [targets](crawl-targets.md)
- [ ] 006 Page filtering (keep service info, skip news/galleries/tenders)
- [ ] 007 HTML and PDF text extraction
- [ ] 008 Preeti detection and Unicode conversion
- [ ] 009 OCR for scanned high-value PDFs
- [ ] 010 Dedup (hash + near-duplicate) and metadata tagging
- [ ] 011 Spiders for remaining federal sites

### RAG
- [ ] 012 Chunking
- [ ] 013 Document embeddings (local) + upload to DB
- [ ] 014 Vector search
- [ ] 015 Keyword search + hybrid with RRF
- [ ] 016 Answer generation with Gemini, citations, "I don't know"
- [ ] 017 Eval set (50 questions) + eval script

### Website
- [ ] 018 FastAPI endpoints (search, ask, services)
- [ ] 019 Next.js setup, layout, Nepali/English toggle
- [ ] 020 Service page template + first curated services
- [ ] 021 Ask box UI with sources and loading states
- [ ] 022 Disclaimer, report-wrong-info button
- [ ] 023 Deploy (Vercel, Render, Supabase, embedding service)
- [ ] 024 First real users + feedback fixes

## Phase 2 – Provincial + remaining federal (Days 19–30)
- [ ] 025 Spiders for 7 provincial governments
- [ ] 026 Spiders for remaining federal ministries/departments
- [ ] 027 Province metadata + location picker
- [ ] 028 Province-filtered retrieval + eval questions per province
- [ ] 029 Auto-generated provincial office pages
- [ ] 030 Scheduled re-crawls + change detection
- [ ] 031 Answer caching + usage logging
- [ ] 032 DB size monitoring + fixes from user feedback

## Learning notes index
<!-- learning-writer adds a line per note: - [001 – Title](learning/001-....md) -->
- [001 – Project setup](learning/001-project-setup.md)
- [002 – Gemini API test from Nepal](learning/002-gemini-api-test.md)
- [003 – Embedding backend (CPU baseline)](learning/003-embedding-backend.md)
- [004 – Database schema with pgvector](learning/004-db-schema.md)
- [005 – First spider: polite, verified raw storage](learning/005-first-spider.md)

## Decisions
- **No transliterator or translator subsystem** (decided 2026-10-10). Romanized Nepali queries ("passport kasari banaune") are handled with what we already build: `bge-m3` directly if it proves good enough, otherwise a hand-curated alias table for the few hundred service terms, plus optional LLM query normalisation, fused through the RRF machinery from step 015 as extra query variants rather than replacing the query. Rejected because Romanized Nepali has no standard spelling, so rule-based conversion fails on exactly the messy queries that need help, and the existing Python libraries target names/addresses.

## Next task when work resumes (queued 2026-10-10)
**Step 005 follow-up, before step 006.** The full crawl below proved the corpus is missing its
authoritative documents, and a keep/skip filter written against it would be tuned to the wrong data.
Four changes, all in `crawler/`:
1. **Discover URLs from the embedded Next.js flight payload**, not only from `<a href>`. This is what
   reaches the citizen charter and the Acts. No browser needed.
2. **Capture the referring page's anchor text as a title hint** on each item. It is the only place the
   meaning of a Nepali page exists.
3. **Fetch linked files from the asset subdomain** (`verification1.nepalpassport.gov.np`), which the
   exact-host rule currently skips, or at least record them as discovered-not-fetched.
4. **Construct `/en/<path>` URLs deliberately**, since English is unreachable by link-following.
Then step 006 (page filtering), whose rules must be anchor/content-based for Nepali, not slug-based.

## Findings from the first full crawl (nepalpassport.gov.np, 2026-10-10)
Ran uncapped (`-s DEPTH_LIMIT=0`) and **finished naturally in 197 s**: 97 pages, 6.9 MB, 95x200,
2x404, max depth 5, 743 duplicate URLs filtered, 0 duplicates stored, 0 soft-200s, 0 errors.
Sections: `/process` 88, `/pages` 3, homepage 2, then `/gallery`, `/suggestion-form`,
`/online-payment`, `/concurrent-locations` (1 each). All `text/html` - not one PDF.
**"0 errors" hid five real problems:**
- **15 high-value pages were never fetched.** The nav items for नागरिक बडापत्र (citizen charter),
  ऐन र नियमहरू (acts and rules) and हाम्रो बारे are Radix dropdown triggers and a bare
  `<div role="button">` with **no `href`**, so link-following cannot see them. Their URLs **are** in the
  embedded Next.js flight payload: `/pages/CitizenCharter`, `/pages/PassportAct2076`,
  `/pages/PassportRegulations20771`, `/pages/PassportProcedure2078`, `/pages/passport-regulations-2081`,
  `/pages/passport-directives-2071-ne`, `/pages/np-public-holidays-2082` and others. Two verified by
  hand: HTTP 200, ~54 KB. **A browser is not needed** - only a second extraction source.
- **The citizen charter's content is not on its page.** It is a 7-page PDF in an `<iframe>`, served from
  a third subdomain, `verification1.nepalpassport.gov.np`, which the exact-host rule skips. Structure
  measured: `%PDF-1.5`, 688,766 bytes, producer "Microsoft Word 2013", so born-digital - **no OCR
  needed**. But **84 `/Font` references against only 4 `/ToUnicode` maps**, the classic signature of
  fonts that extract as gibberish. **This document is the test case for step 008 (Preeti/legacy fonts).**
- **Nothing on a page states what the page is.** 45 of 86 `/process/` slugs are bare numbers (`-6`,
  `-44`); every page carries the identical `<title>` "Department of Passports"; there are **no `<h1>`-`<h6>`
  tags at all** (Tailwind `div`s). The meaning exists only in the **referring page's anchor text** -
  e.g. `/process/-41` is "राहदानीका लागि लाग्ने दस्तुर" (passport fees). Consequences: step 006 cannot
  filter Nepali pages by URL, step 012 cannot chunk on headings, and step 016 would otherwise cite 86
  different pages all titled "Department of Passports".
- **English is unreachable by link-following.** The `/en` page's own internal links are all bare paths,
  which now correctly serve Nepali, so the crawl came out 96 `ne` / 1 `en`. English needs deliberately
  constructed `/en/<path>` URLs. This and the cookie bug are the same root cause: the site holds the
  language in a cookie, not in the URL.
- **Two genuine 404s are broken links on the government site**: an `href` containing a stray Devanagari
  virama, and `info@nepalpassport.gov.np` written as a relative link instead of `mailto:`.
- **Independent check on the target list:** the passport homepage links straight to `mofa`, `moha`,
  `nepalconsular`, `immigration`, `dofe` and `donidcr` - 6 of our 15 Phase 1 sites.

## Findings from step 005 (crawler, measured 2026-10-10)
Full site list, per-domain recon and shared rules live in [crawl-targets.md](crawl-targets.md).
The Phase 1 set is the **15 sites** in its Tier 1 and Tier 2 (developer's decision, 2026-10-10).
- **The first spider works end to end.** A capped run of `nepalpassport.gov.np` with TLS verification on:
  10 responses of status 200, 7 redirects, 9 items, 9 html files, 9 sidecars, one manifest line each,
  no leftover `.part` files, zero errors. 127 tests pass (38 in `tests/test_crawler_storage.py`).
- **Five real defects, none visible to the unit tests - every one came from running it:**
  1. **Scrapy ignores robots.txt `Crawl-delay`**, which 8 of the 15 sites declare as 10 s. Fixed with a
     per-domain `CRAWL_DELAYS` map; `ROBOTSTXT_OBEY` enforces Allow/Disallow only.
  2. **`DOWNLOAD_DELAY_JITTER` defaults to 0.5**, randomising every delay by +/-50%, so our 2 s floor
     could become 1 s. Set to 0. (`RANDOMIZE_DOWNLOAD_DELAY` is deprecated in 2.19 - do not use it.)
  3. **The original URL was lost on every redirect.** 14 of 34 responses were 307s, yet all 18 stored
     rows had `url == final_url`, because after a redirect `response.request` *is* the redirected
     request. Now read from `response.meta["redirect_urls"][0]`: 7 of 9 rows in the latest run carry a
     different original URL. **Citations in step 016 depend on this.**
  4. **Scrapy does not verify TLS certificates** (`DOWNLOAD_VERIFY_CERTIFICATES` defaults to `False`).
     Proved by fetching `immigration.gov.np` with HTTP 200 although `openssl` rejects its chain. We
     store what we fetch and later cite it as official, so this is the project's worst failure mode.
  5. **Turning verification on broke every site**, including ones with valid certificates: Twisted
     verifies through OpenSSL, whose Windows trust paths do not exist. `SSL_CERT_FILE` now points at
     the `certifi` bundle, and **`certifi` is a pinned direct dependency**. Two libraries on one
     machine can disagree about whether a site is trustworthy.
- **We fail closed on robots.txt.** Scrapy treats a *failed* robots.txt download as "no rules" and
  proceeds (`_robots_error` sets the parser to `None`). `crawler/middlewares.py` blocks the host
  instead. Verified live on `immigration.gov.np`: robots fetch failed 4 times, host blocked,
  `IgnoreRequest`, `parse()` never ran.
- **"Byte-for-byte" means the decoded body.** `HttpCompressionMiddleware` decompresses before we see it
  and then deletes the `Content-Encoding` header, which is why a first attempt recorded `null` on all 19
  rows while every response had been gzipped. A middleware at order 595 captures it first.
- **`allowed_domains` matches subdomains**, so the spider wandered into `online.` and `emrtds.`
  `nepalpassport.gov.np` - separate applications with their own robots.txt. Now the exact host only.
- **Deferred deliberately:** crawl status in the DB -> step 011 (`manifest.jsonl` is the record until
  then); the two missing intermediate certificates for `immigration.gov.np` and `election.gov.np`;
  `nepal.gov.np` needs a browser (31 characters of visible text without JavaScript).
- **Reshapes step 006:** IRD's `sitemap-pages.xml` lists only **9** static pages while its
  `sitemap-news.xml` is paginated across **5**. The document that states a fee or procedure is usually
  a dated notice or circular in the news stream, often a PDF. So "skip news" must mean skip
  news-as-news while keeping notices that define a service, a fee or a required document.
- **Outstanding:** `.env` needs `CRAWLER_CONTACT=<address>` (the crawler refuses to start without it,
  on purpose) and `.env.example` needs `CRAWLER_CONTACT=`, `SARAL_RAW_DIR=` and `HF_HOME=`.

## Findings from step 004 (database, measured 2026-10-10)
- PostgreSQL 17.11 + **pgvector 0.8.6** working locally. `halfvec(1024)`, the `<=>`/`<#>` operators and an **HNSW index on `halfvec_cosine_ops`** all verified by round trip, not just by version string.
- **`to_tsvector('simple', ...)` tokenizes Nepali correctly** - measured: `'नागरिकता':3 'नेपाल':1 'सरकारको':2 'सेवा':4`, combining marks intact. CLAUDE.md's `simple`-config assumption is now evidence, not hope.
- **Applied migrations are immutable**: `db/migrate.py` stores a SHA-256 per file (CRLF-normalized) and refuses to run if an applied one changed, so local / fresh-clone / hosted databases cannot silently diverge. Verified by tampering with the file.
- **`check_db` reports per-index sizes** and WARNs at 400 MB (exit 0) / FAILs at 500 MB (exit 1). The 400 MB budget is for the hosted chunks-only DB; the local one holds full documents and may legitimately exceed it.
- **Deferred deliberately, do not forget:**
  - **Trigram index on `chunks.text` -> step 015 (hybrid search).** Estimated 50-100 MB+ on 20-30k Nepali chunks against a 500 MB cap, and nothing queries it yet. The `pg_trgm` extension is installed; only the index is deferred. The exact `CREATE INDEX` statement is in a comment in `001_initial_schema.sql`.
  - **`hnsw.iterative_scan` -> step 014 (retrieval).** pgvector applies `WHERE` filters *after* the HNSW index scan, so a province-filtered search can return fewer than K rows.
  - **Canonical province list -> step 010 (tagging).** Today only "a provincial document must have a province" is enforced; "Bagmati" vs "Bagmati Province" would silently break location filtering.
  - **Step 013 must drop the HNSW index, bulk load, then recreate it.** Building it during inserts is slower and yields a worse graph, and `migrate` will not recreate a dropped index.
- **Consistency rule the denormalization implies:** any change to a document's metadata requires rewriting its chunks - above all `crawl_date`, or chunks will cite a stale date to users.

## Findings from step 003 (embeddings, measured 2026-10-10)
- `bge-m3` on CPU works: 1024-dim, L2-normalized, deterministic, and **batch-vs-single embedding is identical** (cosine 1.000000), so documents can be embedded in batches and queries one at a time safely.
- **Cross-lingual is strong.** Nepali vs its English translation beats unrelated text by 48-76% of the related score. An English question can retrieve Nepali documents with no translation step.
- **Romanized Nepali barely discriminates between services.** "passport kasari banaune" scored 0.506 against passport text and 0.501 against citizenship text - a **1.0% margin**. It beats off-topic text comfortably (38% margin) but cannot reliably tell two government services apart. Consequences: hybrid search (step 015) is **not optional**, a curated alias table for Romanized service names is **likely needed**, and Romanized queries that could match two services **must** be in the eval set (step 017).
- **Throughput (CPU, varies with contention):** ~2.5 chunks/sec at 317 tokens, ~1.2/sec at 542 tokens. So 20k chunks ~2-5 h, 50k ~6-12 h, 200k ~22-46 h. Peak memory ~2 GB. Model load 11-76 s depending on OS file cache.
- **GPU deliberately not attempted.** CPU is sufficient for Phase 1-2 scale on a local, offline, once-per-crawl batch job. Revisit before Phase 3 (200k+ chunks). The backend interface makes the swap one class plus one registry entry.
- **The real cost is re-embedding, not embedding.** Changing chunking re-embeds everything at hours a time, and steps 012-013 will iterate. Build **incremental embedding keyed by content hash** in step 013 - worth far more than a GPU.
- **Outstanding:** `.env.example` still needs an `HF_HOME=` line (the permission system blocked the subagent from editing it).

## Findings from step 002 (LLM, measured 2026-10-10)
- Gemini free tier **is** reachable from Nepal: no region block, no quota error. `gemini-flash-latest` resolves.
- Nepali generation quality is good; Devanagari survives the API and the Windows console.
- **Latency:** ~3-4 s warm. First call on a cold network path cost 72-79 s for a one-token reply, so the cost is connection setup (DNS/TLS), not generation. Step 021 needs a real progress state in the ask box, and step 023 must expect this to stack on top of free-hosting cold starts.
- Free-tier rate limits were **not** measured - roughly a dozen requests hit no limit. Do not assume specific RPM/RPD figures.
- A newly created API key can return 401 for a minute or two before it activates.

## Environment notes (dev machine, set up 2026-10-10)
Installed: Python 3.12.10, Git 2.55.0, gh 2.102.0, Node 24.20.0, Tesseract 5.4.0, PostgreSQL 17.
Outstanding, carried into later steps:
- ~~Step 004 blocker: pgvector not installed~~ — resolved 2026-10-10: pgvector 0.8.6 installed from a third-party Windows build; hashes and provenance in `db/README.md`.
- ~~Step 004 blocker: PostgreSQL superuser password unresolved~~ — resolved 2026-10-10; `DATABASE_URL` is set in `.env`.
- **Step 009 note:** Nepali OCR data lives in `models/tessdata/` (gitignored), so OCR must set `TESSDATA_PREFIX` there and pass `-l nep+eng`.
- ~~`gh` not authenticated / no GitHub remote~~ — resolved 2026-10-10: `gh` is authenticated and `origin` points at the private repo `aashishdangal/Saral`.
