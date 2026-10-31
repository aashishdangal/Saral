# Saral V1 coverage scope

Decided by the developer on 2026-10-31. This is what V1 must be able to answer, where each answer
comes from, and what is deliberately left out. It changes the plan in CLAUDE.md in one respect:
**District Administration Offices (DAO) and local-level contacts move into V1** (CLAUDE.md had all
DAO and local-level work in Phase 3, "not this month"). The developer asked for this explicitly.

Rules that do not change: answers come only from official government sources; every answer cites
its source and crawl date; "I'm not sure" beats a guess; raw data is never modified; crawling
respects robots.txt, 1 request per 2 seconds per domain, and the Saral User-Agent.

## 1. Decisions

| # | Decision | Choice |
|---|---|---|
| 1 | Federal services in V1 | **All 18** (table in section 2) |
| 2 | Curated, human-verified service pages | **All 18**, verified by the developer before publishing |
| 3 | District Administration Offices (77) | **Office card + citizen charter** for each |
| 4 | Local levels (753) | **Contacts only** (no service content) |
| 5 | Crawling | Run by the developer in a Claude Code web session (cloud), so this PC need not be on. Processing, OCR and embedding stay local (CLAUDE.md). |

## 2. Federal services (18)

Status is the local index on 2026-10-31. "In index" means the site is crawled, not that answers are good.

| # | Service | Official source | In index | Gap to close |
|---|---|---|---|---|
| 1 | Passport (documents, fees, process) | nepalpassport.gov.np | thin (286 chunks) | e-passport process pages; deeper crawl |
| 2 | Citizenship certificate | moha.gov.np; DAO charters | partial (Rules) | citizen-facing procedure (DAO charters, section 3) |
| 3 | National ID | donidcr.gov.np | yes | appointments, corrections |
| 4 | Birth / death / marriage / migration registration | donidcr.gov.np; local levels | weak | citizen-facing steps |
| 5 | Driving licence (new, renewal, trial) | dotm.gov.np (+ application portals) | very thin (102) | the procedure itself |
| 6 | Vehicle registration / bluebook | dotm.gov.np | very thin | procedure, fees |
| 7 | PAN / VAT | ird.gov.np | yes | — |
| 8 | Company registration | ocr.gov.np | very thin (88) | procedure, fees |
| 9 | Business / industry registration | doind.gov.np `TODO_VERIFY` (domain) | not crawled | whole site |
| 10 | Foreign employment labour permit | dofe.gov.np | yes | processing time |
| 11 | Social Security Fund registration | ssf.gov.np | yes (+ OCR'd procedure) | — |
| 12 | Senior citizen / social security allowance | mofaga.gov.np `TODO_VERIFY` (which pages) | weak | eligibility, process |
| 13 | Land registration (malpot) | dolma.gov.np `TODO_VERIFY` (domain) | not crawled | whole site |
| 14 | Police clearance (character certificate) | nepalpolice.gov.np | yes | confirm the procedure page is in |
| 15 | No-objection letter for study abroad | moest.gov.np | partial | the NOC procedure |
| 16 | Health insurance enrolment | hib.gov.np `TODO_VERIFY` (domain) | not crawled | whole site |
| 17 | Visa / trekking permit | immigration.gov.np | good | — |
| 18 | Consular services abroad | mofa.gov.np, nepalconsular.gov.np | yes | — |

**Curated service pages:** one per service, in `content/`, using the 020 template (what it is,
eligibility, documents, fees, steps, where to apply, processing time, official source link, last
verified date). Drafted from official sources only, every fact cited, anything uncertain marked
`TODO_VERIFY`; published only after the developer verifies it. The ask box links to the page when a
question is about that service, so a citizen gets a verified answer even when the assistant abstains.

## 3. District Administration Offices (77)

Per DAO:
- **Office card:** name, district, province, address, phone, email, website, office hours, and the
  chief district officer's title. Personal details beyond the office title are NOT stored
  (CLAUDE.md privacy rule; 017f/017g lessons).
- **Citizen charter (नागरिक बडापत्र):** the services the DAO provides, required documents, fees,
  time taken. This is where citizenship, passport-recommendation and similar DAO procedures are.

Source: each DAO's official website. The address pattern (e.g. `dao<district>.moha.gov.np`) is
`TODO_VERIFY`: confirm against moha.gov.np's list of DAOs before crawling; never construct 77 URLs
from a guessed pattern. Metadata: `government_level = district`, with `province` and `district`
set (the schema already has these fields). Filtering retrieval by the user's location is NOT
built yet: it is planned as steps 027/028 (location picker, province-filtered retrieval), and the
DAO pages are what will make it useful. Until then a DAO page is retrieved like any other source.

## 4. Local levels (753): contacts only

Per local level: name, type (metropolitan / sub-metropolitan / municipality / rural municipality),
district, province, official website, phone, email. No service content in V1. The assistant answers
local-level questions with the federal rule where one exists and points to the ward/municipality
office.

Source: an official list (MoFAGA's local-level directory `TODO_VERIFY`, or each municipality's
site). Stored as structured office records, not as chunks of crawled prose.

## 5. Storage budget (hosted DB limit 1 GB, alert at 800 MB)

Today the index is ~30,000 chunks and ~350 MB, about 11–12 KB per chunk including its vector and
indexes. Estimates (to be replaced by measurements after the crawl):

| Addition | Est. chunks | Est. size |
|---|---|---|
| DAO cards + charters (77) | ~2,000 | ~25 MB |
| Local-level contacts (753) | ~750 records | ~10 MB |
| New federal sites + deeper crawls (passport, dotm, ocr, mofaga, dolma, doind, hib) | ~10,000 | ~120 MB |
| **Total after V1** | | **~500 MB** |

That leaves headroom under the 800 MB alert. If the measured total approaches it, cut scope
within the additions (fewer DAO notices, not fewer charters), never accuracy.

## 6. Out of V1

- Local-level service content (water taps, ward recommendations, local taxes): contacts only.
- Provincial government content (CLAUDE.md Phase 2): unchanged; not part of this scope document.
- Electricity (NEA, a state enterprise), private services, and any non-government source.

## 7. Next

1. A **crawl brief** for the Claude Code web session: exact sites and seed URLs, depth per site,
   the crawling rules, the DAO/local-level source lists to verify first, and how raw data gets back
   to this PC without git (`data/` is gitignored and must never be pushed).
2. Curated service pages, one at a time, each verified by the developer.
3. Process, embed, load locally; measure storage; then the hosted reload and deploy (023).
