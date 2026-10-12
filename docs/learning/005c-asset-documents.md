# 005c – Fetching the documents, not just the pages

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We opened one extra host, `verification1.nepalpassport.gov.np`, to the `passports` spider, for **documents only**. The spider now finds PDFs (and Word/Excel files) inside `<iframe>` boxes and ordinary links, requests them, and stores their exact bytes like any other page. The run fetched 22 documents we had never held. Along the way, running it exposed a defect: 6 of the 22 were saved with the wrong file extension (`.bin`). That is fixed too. Final state: 173 tests passed, 1 skipped (an opt-in real-model test), `ruff` clean.

## Why we did it
[Step 005b](005b-crawler-discovery.md) ended with an uncomfortable finding: the Act, Regulations, Procedure, Directives and citizen charter pages were fetched, but each is a **shell around a PDF**. About 1,000 characters of menu and footer, then an `<iframe>` pointing at a file on a different host. Our spider's exact-host rule skipped that host, so the corpus held **no legal text at all**. Steps 007 (extraction) and 008 (Preeti fonts) need real documents to work on, so this comes before step 006.

## New concepts
- **An iframe as a document container:** an `<iframe src="...">` is a box that shows another web address inside the page. The page you download is only the frame; the content is a separate file, often on a separate host. Example: the page `/pages/PassportAct2076` contains `<iframe src="https://verification1.nepalpassport.gov.np/uploads/....pdf">`. Fetch the page and you get a frame; fetch the `src` and you get the Act.
- **Host allow-listing as a politeness contract:** a crawler that follows links onto a new host is now talking to a different server, with its own robots.txt, capacity and owner. This is where crawlers start misbehaving, so we opened the new host as narrowly as possible. One subtlety: Scrapy's built-in offsite middleware matches subdomains, so `allowed_domains = ["nepalpassport.gov.np"]` *already* admitted `verification1...`. That setting is not the real gate. The spider's own check is: `_ASSET_HOSTS` in `crawler/spiders/passports.py`. A URL on an asset host is requested **only if its path looks like a document**, decided from the URL before any request goes out.
- **robots.txt first, then plan:** we checked the new host's `robots.txt` before writing code, because what it says decides whether the plan is allowed at all. Result: HTTP 200, 124 bytes, a Strapi default (Strapi is the CMS the site runs on) in which **every rule is commented out**. Nothing is disallowed and there is no `Crawl-delay`. Note that "a robots.txt with no active rules" is not the same as "no robots.txt". Our `FailedRobotsBlocker` (from step 005) treats a *failed* fetch as "block the host", not as "no rules", because silence from a failing server proves nothing. We also sent HEAD requests (ask for headers only, no body) to the seven known documents: all 200, `application/pdf`, 2.71 MB in total. So we knew the cost before we spent it.
- **Judge a link by the final URL you got back, not the one you asked for:** this is the reviewer's teaching point, and the spider answers it with *two separate* checks rather than one. Before a request goes out, the gate decides from the **candidate link URL** — joined against the page and stripped of its fragment — whether that URL is a document on an allow-listed host (`looks_like_document(url)`). That cannot know what will come back: a request for `something.pdf` may redirect, or be answered with an HTML page. So *after* the response arrives, `parse()` checks the **response's own host** (`urlparse(response.url).hostname`) and returns immediately if it is an asset host, extracting no links from it whatever its body contains. The first check is about politeness (never ask that host for HTML); the second is defence in depth (never walk that host even if it hands us a page). Neither one looks at the content type — flagging a mismatch between the URL and the content type is a different job, done once in the pipeline by `is_soft_200()`.
- **Soft-200:** a server answers a URL that doesn't exist with status 200 and an HTML page, instead of a 404. This site already does it for `robots.txt` and `sitemap.xml`. `is_soft_200()` in `crawler/pipelines.py` catches it by comparing the URL's suffix with the response's content type: a path ending in `.pdf` that comes back as `text/html` is not a PDF, so it must not be stored as one.
- **Content-type to extension mapping:** `_EXTENSIONS` in the pipeline maps a MIME type (`application/pdf`) to a file extension (`.pdf`). For an unknown type, `extension_for()` returns `.bin` on purpose. Guessing (say, `.html`) would hide the fact that we don't recognise the file; `.bin` is honest.
- **Metadata inheritance:** a PDF tells us nothing about where it came from, and an iframe has no label of its own. So a document inherits `title_hint` and `discovered_language` from the **page that pointed at it**, and records `discovered_via` as `"iframe"` or `"document"`.

## How it works
- `crawler/discovery.py` → `document_links()` returns every `<iframe src>` plus every `<a href>` whose URL **path** (not query string) ends in `.pdf`, `.doc`, `.docx`, `.xls` or `.xlsx`. `looks_like_document(url)` and the `DOCUMENT_EXTENSIONS` tuple are the shared definition of "document".
- `crawler/spiders/passports.py` → `parse()` applies three rules:
  1. A URL on an asset host is requested only if `looks_like_document()` is true. HTML on that host is never fetched.
  2. A response that came *from* an asset host yields **no outgoing requests at all**, even if its body is full of links. The new host is a dead end by design.
  3. Documents carry the referring page's `title_hint` and `discovered_language`.
- `crawler/pipelines.py` → four Office content types added to `_EXTENSIONS`, and `.doc/.docx/.xls/.xlsx` added to `_NON_HTML_SUFFIXES` (see the defect below).
- **Tests for both halves of the gate** (`tests/test_crawler_discovery.py`): a document URL on a *non-allowed* host must be refused, and an *allowed* host with a *non-document* path must be refused. A gate with two conditions can break in two ways; testing only the happy path would leave one half unguarded.

## Results (run `2026-10-12T032237Z`)
- Finished naturally in **297 s**: 151 items, 167 requests, 151 x 200, 12 x 307, 2 x 404, two 502s recovered by the retry policy, max depth 5, 3745 duplicate URLs filtered.
- **129 HTML pages plus 22 documents** on the asset host: 16 PDFs, 4 `.doc`, 2 `.docx`; 11.6 MB of PDFs.
- **`robotstxt/request_count: 2`, both 200.** That is proof the new host's robots.txt was fetched and obeyed, not assumed.
- All seven embedded documents are byte-identical to their recon `Content-Length`: 688,766 (नागरिक बडापत्र), 387,216 (राहदानी ऐन, २०७६), 585,626 (राहदानी नियमावली, २०७७), 168,345 (राहदानी कार्यविधि, २०७८), 629,046 (राहदानी नियमावली, २०८१), 56,195 (राहदानी निर्देशिका (पहिलो संशोधन), २०७१), 198,903 (डिजिटल नागरिक बडापत्र).
- **It found documents nobody knew were there:** 15 more beyond the seven. They include an MRP offline application form (2.83 MB), a second Regulations file titled राहदानी नियमावली, २०७७-१ (1.92 MB), a sample application for enlistment, a passport brochure, a proactive-disclosure document, a district verification sample, information on the online form, the ISO 3166 country-code list, and a `.docx` titled "Documents required for Official, service and Diplomatic Passport". Application forms and required-document lists are exactly what Phase 1 needs.

## The defect that only running it revealed
**6 of the 22 documents were stored as `.bin`.** `_EXTENSIONS` had no entry for `application/msword` or the Office XML types, so `extension_for()` fell through to its deliberate `.bin` fallback. That included the high-value `.docx` of required documents for official and diplomatic passports.

Nothing was lost: the bytes are intact and the true content type is in the manifest. But a `.bin` file misleads every later step that selects documents by extension; step 007 would have silently skipped them. The fix adds the four Office types to `_EXTENSIONS`, and the four suffixes to `_NON_HTML_SUFFIXES`, because a `.doc` URL answered with an HTML error page is the same soft-200 case as a `.pdf`.

**We deliberately did not rename the already-stored `.bin` files.** Raw data is never modified (CLAUDE.md); the next crawl stores them correctly.

**The lesson:** a fallback that never raises is a fallback that hides things. The crawl reported success, every status was 200, and the problem was visible only by looking at what actually landed on disk. Check the output, not just the report.

Two smaller observations:
- Most documents carry `discovered_language: en` because they were found through the English downloads listing, while the documents themselves are in Nepali. Same as in 005b: the field records which menu advertised a link, not what language the file is in.
- Two different PDFs ended up labelled नागरिक बडापत्र, because a listing page's anchor text reused the label. A `title_hint` is a human label, not an identifier. Identify documents by content hash.

## Alternatives we didn't choose
- **Allow the whole asset host:** simpler, but then the spider would fetch HTML there and follow whatever it finds, on a server we know little about. Documents-only keeps the footprint tiny and predictable.
- **Download PDFs by hand and drop them in `data/raw/`:** fast once, but not repeatable, no manifest, no crawl date, no hash. Citations need provenance.
- **Guess the stored extension from the URL instead of the content type:** the URL can lie (soft-200, redirects), so the file we write is named from the response's `Content-Type` via `_EXTENSIONS`, and `is_soft_200()` records when the two disagree. The URL path decides only whether to *request* something; the content type decides what it is once we have it.

## Try it yourself
`CRAWLER_CONTACT=<your contact address>` must be in `.env`, or the crawler refuses to start (deliberate, see 005).

```powershell
.venv\Scripts\Activate.ps1
pytest tests\test_crawler_discovery.py tests\test_crawler_storage.py
.venv\Scripts\python -m scrapy crawl passports
$run = Get-ChildItem data\raw\nepalpassport.gov.np | Sort-Object Name | Select-Object -Last 1
Get-Content "$($run.FullName)\manifest.jsonl" -Encoding utf8 | Select-String 'verification1' | Select-Object -First 3
Get-ChildItem $run.FullName -Filter *.pdf | Select-Object Name, Length
```
Files are named by the SHA-256 hash of their bytes (`<hash>.pdf`). The human index is `manifest.jsonl` plus a `<hash>.<ext>.json` sidecar beside each file, showing `title_hint`, `discovered_via` and the source URL. For manual browsing we also generated readable-named copies into `data/preview/` (gitignored, copies only; the originals stay untouched). A full crawl takes about five minutes; do not shorten the delay.

## Problems we hit
The `.bin` defect above. Not a crash, and invisible in the crawl summary.

## What's next
**Step 006, page filtering:** deciding which of the 129 pages are service information and which are news or boilerplate. After it:
- **Step 007 (extraction)** now has 22 real documents to work on.
- **Step 008 (Preeti)** has its test case: the charter PDF has 84 `/Font` references against only 4 `/ToUnicode` maps. It is born-digital, so the fix is legacy-font conversion rather than OCR.
- **Step 009 (OCR)** may turn out to be unnecessary for *this* site. But only the charter's internals were measured, so the other 21 documents still need checking before anyone concludes that.

## Check your understanding
1. `allowed_domains` already admitted the asset host. So what actually stops the spider from crawling all of it?
2. The spider decides "is this a document?" from the link URL *before* requesting it, yet also refuses to extract links from any response that came from the asset host. Why are both checks needed, and which one protects against a `.pdf` URL that answers with HTML?
3. Why was `.bin` the right fallback, and why was it still a problem here?

<details>
<summary>Answers</summary>

1. The spider's own check: a URL on an `_ASSET_HOSTS` host is requested only if its path looks like a document, and a response from that host yields no further requests.
2. The first check runs before any request exists, so the URL is all it has; its job is politeness — never ask the asset host for HTML in the first place. It cannot know what will come back, because a redirect or a soft-200 can turn a `.pdf` request into an HTML page. The second check is what covers that: `parse()` looks at the *response's* host and returns at once for an asset host, so such a page's links are never followed. The pipeline separately records the mismatch via `is_soft_200()`, so it shows up in the manifest instead of being silently stored as a document.
3. It is honest about an unrecognised type instead of guessing. But it never raises, so the missing Office types went unnoticed until we looked at the files on disk; step 007 would have skipped those files.
</details>
