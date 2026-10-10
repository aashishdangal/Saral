# Saral – Progress

Each step links to its learning note. The planner updates this file at the end of every step. Work goes straight onto `main` — no step branches, issues, or PRs (step 001 is the one exception, from before that decision). Steps can be split further when they turn out to be bigger than expected.

## Phase 1 – Federal core (Days 1–18)

### Setup
- [x] 001 Repo structure, venv, requirements, .gitignore, .env.example — [issue #1](https://github.com/aashishdangal/Saral/issues/1) · [PR #2](https://github.com/aashishdangal/Saral/pull/2) · [note](learning/001-project-setup.md)
- [x] 002 Gemini API test request from Nepal (verify key, region, quota) — [note](learning/002-gemini-api-test.md)
- [x] 003 Embedding backend on Windows (CPU baseline; GPU deliberately deferred) — [note](learning/003-embedding-backend.md)
- [ ] 004 Local PostgreSQL + pgvector setup, documents/chunks schema

### Crawling and processing
- [ ] 005 First Scrapy spider for one federal site, raw storage with crawl dates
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

## Decisions
- **No transliterator or translator subsystem** (decided 2026-10-10). Romanized Nepali queries ("passport kasari banaune") are handled with what we already build: `bge-m3` directly if it proves good enough, otherwise a hand-curated alias table for the few hundred service terms, plus optional LLM query normalisation, fused through the RRF machinery from step 015 as extra query variants rather than replacing the query. Rejected because Romanized Nepali has no standard spelling, so rule-based conversion fails on exactly the messy queries that need help, and the existing Python libraries target names/addresses.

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
- **Step 004 blocker:** pgvector is not installed and has no winget package (needs a prebuilt DLL or an MSVC build).
- **Step 004 blocker:** the PostgreSQL superuser password is unresolved; reinstall interactively to set a known one.
- **Step 009 note:** Nepali OCR data lives in `models/tessdata/` (gitignored), so OCR must set `TESSDATA_PREFIX` there and pass `-l nep+eng`.
- ~~`gh` not authenticated / no GitHub remote~~ — resolved 2026-10-10: `gh` is authenticated and `origin` points at the private repo `aashishdangal/Saral`.
