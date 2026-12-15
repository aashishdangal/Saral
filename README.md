# Saral (सरल)

> ### 🚧 Work in progress — not deployed, not finished
> This is an active build, not a shipped product. The pipeline runs end to end locally and the
> numbers below are real and measured, but **there is no public instance yet**, the question-
> answering API is not deployed, and 1 of 18 service pages is written. Read it as an engineering
> log of a hard problem, not as a service you can use.

**Saral means "simple" in Nepali.** It is being built as one place where a citizen can find out how
to get a Nepal government service — passport, citizenship, national ID, driving licence, PAN — and
ask a question in Nepali, English, or Romanized Nepali ("passport kasari banaune"). Answers are
generated only from content crawled from official government websites, **every answer cites its
source and the date that source was crawled, and the system refuses to answer rather than guess.**

> ### ⚠️ Saral is NOT an official government website
> Information may be incomplete or out of date. Always confirm fees, documents, and procedures with
> the official source or the relevant office before you travel or pay.

---

## The site so far

The frontend is built and runs; these are real screenshots of it, not mockups. Nepali is the default
language, English is second, and both themes are fully designed rather than inverted.

![Home page, Nepali, dark theme](docs/screenshots/home-ne-dark.jpg)

*Home — Nepali, dark theme. The disclaimer sits above everything, before the product name.*

![Home page, English, light theme](docs/screenshots/home-en-light.jpg)

*The same page in English and light theme — a separate palette and logo mark, not a filter.*

![The grounding promise and how Saral works](docs/screenshots/grounding-en-light.jpg)

*The abstention rule is the headline on the home page, not a footnote in the docs.*

![Passport service page showing the draft banner](docs/screenshots/service-passport-ne-dark.jpg)

*A service page. Content is **still a scaffold** — the `TODO_VERIFY` placeholders are deliberate, and
the page refuses to present itself as verified until a human fills them in.*

**What is not in these pictures:** `/ask` returns "Couldn't connect", because the API and the
query-embedding service are not deployed. That is the honest current state, not a screenshot I
chose to leave out.

---

## Why this is harder than a normal RAG project

Nepal government web content breaks most of the assumptions an off-the-shelf RAG stack makes. These
are the problems that shaped the architecture, each one measured rather than assumed:

**1. The text is in fonts that predate Unicode.** Much official Nepali is typed in *Preeti*, a legacy
8-bit font where Devanagari is encoded as mapped ASCII. Extract it naively and you get `g]kfn` instead
of `नेपाल` — valid-looking text that is silently wrong. `processing/` detects this (ि/े ratio, known
bad forms, NUL characters where the PDF font has no glyph mapping), converts it glyph by glyph, and
**quarantines anything it cannot prove is legal Devanagari rather than indexing a guess.**

**2. Romanized Nepali barely discriminates between services.** Measured on `bge-m3`: "passport kasari
banaune" scored 0.506 against passport text and 0.501 against citizenship text — a **1.0% margin.**
It separates on-topic from off-topic comfortably (38%) but cannot reliably tell two government
services apart. This single measurement is why hybrid search and a curated alias table are in the
design and not optional. The result: Romanized retrieval went from **3/16 to 9/16 hit@5.**

**3. Pages do not say what they are.** On the passport site, 45 of 86 `/process/` slugs are bare
numbers (`-6`, `-44`), every page carries the identical `<title>`, and there are **no `<h1>`–`<h6>`
tags at all** — the meaning exists only in the referring page's anchor text. So chunking cannot split
on headings and citations cannot use page titles.

**4. Scrapy does not verify TLS certificates by default.** Proved by fetching a live `.gov.np` host
with HTTP 200 that `openssl` rejects. We store what we fetch and later cite it as official, so this
was the project's worst failure mode. Verification is now on, with a pinned `certifi` bundle —
because turning it on broke *every* site, including the valid ones, since Twisted verifies through
OpenSSL whose Windows trust paths do not exist.

**5. Government PDFs contain other people's personal data.** Candidate lists, sanctions lists, staff
transfer lists. **50+ such documents were removed from the index** — they are public on the source
site, but making them semantically searchable is a different act.

---

## Architecture

```
crawler/      Scrapy: polite crawling of 17 .gov.np sites, byte-exact raw storage
processing/   extraction → legacy-font detection & repair → OCR → dedup → chunking → tagging
rag/          embeddings, hybrid retrieval, alias expansion, grounded answer generation
api/          FastAPI (JSON only)
db/           PostgreSQL 17 + pgvector schema, checksum-locked forward-only migrations
frontend/     Next.js 16 / React 19 / Tailwind v4 — Nepali first, English second
eval/         labelled question sets and scoring scripts
content/      hand-curated, human-verified service pages
docs/         PROGRESS.md and 50+ engineering notes, one per step
```

### The pipeline

| Stage | What it does | Key decision |
|---|---|---|
| **Crawl** | Scrapy, 17 federal sites, 36 GB across 136,493 files | robots.txt honoured, 1 request / 2 s per domain, contact address in the User-Agent, **fails closed** when robots.txt is unreachable |
| **Extract** | `pypdfium2` + `lxml`; original URL preserved across redirects | Raw data is **append-only** and never modified |
| **Repair** | Preeti → Unicode, damage detection, Tesseract OCR (`nep+eng`) | Repairs are **decided and reviewed separately from being applied**; unsafe conversions are quarantined, not indexed |
| **Dedup** | Exact by body hash; near-duplicates reported, never merged | Differently-dated charters must not collapse into one |
| **Embed** | `bge-m3`, 1024-dim, CPU, incremental by content hash | Batch and single embedding verified identical (cosine 1.000000) |
| **Retrieve** | pgvector `halfvec` HNSW + `pg_trgm` keyword, fused with RRF, alias expansion for Romanized queries | Tuned on one split, **confirmed on a held-out split** |
| **Answer** | Gemini Flash, temperature 0, span-validated claims, one validator-guided repair retry | A claim that is not a verbatim span of a cited chunk is **rejected, not served** |

### API

| Endpoint | Purpose |
|---|---|
| `GET /health` | Readiness + index counts |
| `GET /search?q=&k=&mode=` | Retrieval only, no model call (`mode=alias` default) |
| `POST /ask` | Grounded answer with sources, or an honest abstention |
| `POST /report` | Citizen reports a wrong answer |

`api/models.py` and the frontend's TypeScript types are generated from one schema and must change in
the same commit. **The API runs locally only** — see [Where it stands](#where-it-stands).

---

## Measured results

Nothing below is an estimate. Every figure comes from a committed report in `eval/reports/`.

**Retrieval** — 66 questions, 47 with approved URL labels, split into tune and holdout:

| Mode | hit@5 | p@1 | MRR@5 | Romanized hit@5 |
|---|---|---|---|---|
| Vector only | 24/47 (0.511) | 0.277 | 0.377 | **3/16 (0.188)** |
| **+ alias expansion** | **31/47 (0.660)** | **0.383** | **0.509** | **9/16 (0.562)** |

Nepali-script questions already read 12/15 (0.800). The gain is almost entirely in Romanized and
English queries, exactly where the embedding measurement predicted the weakness would be.

**Answer quality** — 21-question smoke set, every served claim judged by hand against its full cited
chunk:

| Prompt | Answered | Grounded | Partly right | Off-target | Ungrounded |
|---|---|---|---|---|---|
| `answer_v1` + retry | 3 / 21 | 8 | 3 | 3 | **0** |
| `answer_v2` + retry | 5 / 21 | 16 | 6 | 3 | **0** |

**Zero ungrounded and zero wrongly-paired claims** across every arm — the validator holds. The low
answered rate is the honest cost of that: the bottleneck is corpus coverage, not generation, and the
system abstains instead of filling the gap.

**Tests:** 2,263 Python tests passing; frontend tested with Vitest + Testing Library.

### Things that were measured and then *not* shipped

This is deliberate and recorded, because a project that only reports its wins is not reporting:

- **Two corpus cleanups (017a, 017c) bought no measured retrieval gain.** They stayed for safety and
  privacy reasons, not performance ones, and the notes say so.
- **`answer_v3` was built, measured, and not promoted** (017p).
- **An "ordinary passport" alias variant was tried and reverted** (017q).
- **An HNSW index rebuild alone moves this eval by ±1–2 questions.** That noise floor was established
  *before* any tuning claim, so no single-point improvement in this repo is presented as real.

---

## Where it stands

**Phase 1: 32 of 37 steps.** What works today, and what does not:

| | Component | State |
|---|---|---|
| ✅ | Crawler | 17 federal sites, 36 GB / 136,493 files, robots-respecting |
| ✅ | Processing | Extraction, Preeti conversion, OCR, dedup, chunking, tagging — all 17 sites end to end |
| ✅ | Index | 8,374 documents / 29,785 chunks, locally |
| ✅ | Retrieval | Measured on a labelled, split eval set |
| ✅ | Answer generation | Span-validated, abstains, 0 ungrounded claims |
| ✅ | API | Four endpoints, 2,263 tests passing — **runs locally only** |
| ✅ | Frontend | Built, both languages, both themes — **runs locally only** |
| 🚧 | Hosted index | Reloaded 2026-10-29, but **four corpus fixes behind** local (017h, 017i, 017m2, 017d-2) |
| ❌ | Query-embedding service | **Not built.** `EMBEDDING_SERVICE_URL` is specified; no implementation exists |
| ❌ | Deployment | Step 023. Nothing is public |
| 🚧 | Service content | 1 of 18 written (`passport.json`, still `TODO_VERIFY`) |

### What has to happen before it can be deployed

1. **Reload the hosted index.** It predates the superseded-fee-table drops and the legacy-font
   repair, so a live `/ask` today would cite a stale passport fee — the exact failure this project
   exists to prevent.
2. **Build the query-embedding service.** `rag/search.py` serves query vectors from a local SQLite
   cache and raises on a miss unless given a backend; the only backend is CPU torch + bge-m3. On a
   host with no cache, every real question fails. The contract is already pinned by 017b-5: batch
   of up to 3 texts in one request, vectors returned in input order.
3. **Split `requirements.txt`** so the API host does not install torch, pillow and pypdfium2.
4. **Cheapen `/health`** — two `COUNT` queries would wake a scale-to-zero database on every ping.
5. **Run uvicorn with `--proxy-headers`**, or the rate limiter keys every visitor on the proxy's IP.
6. **Fix two flaky tests** before they can wave a real failure through.
7. **Write the remaining 17 service pages.**

Target stack for 023: Vercel (frontend), Render (API), Neon (database), plus the separate
embedding service.

---

## Running it

Requires **Python 3.12**, PostgreSQL 17 with **pgvector**, Node 24, and Tesseract 5 with Nepali
traineddata. Developed on Windows; paths in the notes are PowerShell.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # fill in your own values; .env is gitignored
python -m db.migrate
pytest
ruff check .
```

If `Activate.ps1` fails with "running scripts is disabled on this system", run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

```powershell
# Ask a question from the command line
python -m rag.ask "राहदानीको लागि के के चाहिन्छ?"

# Retrieval only
python -m rag.search "passport kasari banaune" --k 5

# Score retrieval against the labelled set
python -m eval.score_urls --mode alias --k 5
```

```powershell
cd frontend
npm install
npm run dev        # http://localhost:3000
npm run build      # verified passing
```

The Home and service pages are static and work on their own. `/ask` and `/report` call
`NEXT_PUBLIC_API_URL` (default `http://localhost:8000`) at runtime, so without the API running they
show their "couldn't connect" state — which is what the screenshot above records.

`data/` is gitignored and not distributed: the crawled corpus is 36 GB, and republishing government
content wholesale is not ours to do. Everything needed to rebuild it is in `crawler/` and
`docs/crawl-targets.md`.

### Configuration

All secrets and paths come from `.env` — see `.env.example`. The crawler **refuses to start** without
`CRAWLER_CONTACT`, on purpose: a crawler that cannot be contacted should not be running.

---

## Rules this project holds itself to

1. Answers come **only** from official government sources.
2. Every answer cites its source **and the date that source was crawled**.
3. **"I'm not sure" beats a guess.** An abstention is a correct answer when the corpus does not cover
   the question.
4. **Raw crawled data is never modified.** Repairs are new records; `data/raw/` is append-only.
5. Crawling respects robots.txt, 1 request per 2 seconds per domain, and a contactable User-Agent.
6. **No fee or procedure is published from a table a human has not checked.** Table cells are read
   twice and every digit disagreement is flagged; the code never picks a winner.
7. Third-party personal data is removed from the index, even when it is public at the source.

---

## License

Code is [MIT](LICENSE).

The **content** is a different matter and is not covered by that licence. Text, PDFs and figures
crawled from `*.gov.np` belong to the Government of Nepal and are reproduced here only as citations
with their source URL and crawl date. The photographs on the home page are credited on the page
itself. Nothing in this repository should be treated as an authoritative statement of a government
fee, document requirement or procedure — see the disclaimer at the top.

---

## Documentation

- [`docs/PROGRESS.md`](docs/PROGRESS.md) — step-by-step status, every finding dated and measured
- [`docs/learning/`](docs/learning/) — one note per step: what we did, why, what broke, what it cost
- [`docs/coverage-scope.md`](docs/coverage-scope.md) — what V1 must answer, and what is deliberately out
- [`docs/crawl-coverage.md`](docs/crawl-coverage.md) — what was actually fetched, generated from disk

Each learning note records the negative results too. That is the point of them.
