# 005b – Discovery: finding what link-following cannot see, and recording what each page means

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We taught the `passports` spider two new tricks. First, it now reads the site's menu out of data embedded in the page (the **Next.js flight payload**), which reaches pages that no `<a href>` points to. Second, it records, for every page, the human name the site gave it (`title_hint`), where the link was found (`discovered_via`) and which language menu it came from (`discovered_language`). Final state: 159 tests passed, 1 skipped (an opt-in real-model test), `ruff` clean.

## Why we did it
[Step 005](005-first-spider.md) gave us a polite, verified crawler. Its first full crawl of nepalpassport.gov.np (2026-10-10) revealed two problems that would have quietly ruined later steps.

1. **15 high-value pages were unreachable.** The menu entries for नागरिक बडापत्र (citizen charter) and ऐन र नियमहरू (acts and rules) are Radix dropdown triggers and a bare `<div role="button">`. None has an `href`, and our spider only looked at `a::attr(href)`. The missing pages were the Passport Act, Regulations, Procedure and Directives, and the citizen charter: exactly the documents that state fees and required documents.
2. **No page said what it was.** Every page has the identical `<title>` "Department of Passports". There are no `<h1>` to `<h6>` tags at all (the site is built from Tailwind `div`s), and 45 of 86 `/process/` slugs are bare numbers like `-44`. Step 006 has to decide "service info or news?" for each page. With no name, it would be guessing.

One data source fixed both, which is why this is one step and not two.

## New concepts
- **Link-following (and its blind spot):** a crawler fetches a page, collects the `href` of every `<a>`, and fetches those. It can only follow links that exist in the HTML it received. A menu item that is a `<div>` with a JavaScript click handler is invisible to it.
- **Next.js flight payload:** Next.js is a React framework that renders pages on the server. To let the browser "wake the page up" afterwards, it also embeds the page's data inside the HTML, in script chunks that look like `self.__next_f.push([1,"..."])`. The site's whole menu lives in there as JSON, for example `{"id":23,"name":"डिजिटल नागरिक बडापत्र","link":"/pages/Digital-Citizen-Charter"}`. So the URL and its name sit in the HTML we already download. "This page needs JavaScript to show its menu" is **not** the same as "we need a browser": the data is there, only the clickable part is JavaScript. We used no browser.
- **Decoding a JavaScript string literal with `json.loads`:** each chunk is a JS string containing JSON, so it is encoded twice. The inner quotes arrive as `\"` and an `&` arrives as `&`. `json.loads('"..."')` already knows these rules, so we decode the outer literal once, find the menu objects, then decode each value once more. The alternative, a chain of `.replace('\\"', '"').replace('\\u0026', '&')`, breaks the first time the site uses an escape we did not think of (a Devanagari character written as `न`, say).
- **`Request.meta`:** a dictionary that travels with a Scrapy request and comes back attached to its response. It is how we say "this URL was found in the menu, under the name X" at the moment of finding, and read it later in `parse()`, where the response arrives.
- **Dupefilter and "first discovery wins":** Scrapy remembers every URL it has requested and silently drops repeats (3723 duplicates were filtered in this run). So whichever source finds a URL first decides its hint. We yield payload links before anchor links, so the curated menu name beats anchor text like "यहाँ क्लिक गर्नुहोस" ("click here").
- **NFC normalization:** Unicode lets one Devanagari word be written as different sequences of code points that look identical. NFC picks one canonical form, so two titles that look the same also compare equal as strings. CLAUDE.md requires it for all Nepali text. `normalize_title()` also collapses whitespace and caps the title at 300 characters.
- **`discovered_language` is not a body-language claim.** It records which menu the link came from (the `/ne` or the `/en` one). Concrete case: the `/downloads` row says `discovered_language: en` because the English menu reached it first, yet the page itself serves Nepali. Judging the real language of a body is `processing/`'s job, and it is hard because pages mix scripts: the nav chrome and the content can be in different languages.
- **gzip and `Content-Encoding`:** servers compress responses to save bandwidth and say so in the `Content-Encoding: gzip` header. Scrapy decompresses before we see the body, and we store the decompressed bytes (see 005).

## How it works
- `crawler/discovery.py` (pure functions, no network, easy to test):
  - `payload_links()` finds every `self.__next_f.push` chunk with a regex, decodes it with `json.loads`, then pulls out `"name":...,"link":...` pairs. Repeated URLs keep the first title.
  - `anchor_links()` collects `href` plus the visible text of each `<a>`. It uses XPath `string(.)`, which joins the text of all nested elements, so `<a><span>Name</span></a>` works. An icon-only first occurrence is replaced if a later one has text.
  - `normalize_title()` as above; `DiscoveredLink` is a `NamedTuple` of `url`, `title`, `source`.
  - Links like `#`, `mailto:`, `tel:` and `javascript:` are skipped.
- `crawler/items.py` → `RawResponse` gains `title_hint`, `discovered_via` (`seed`, `payload` or `anchor`) and `discovered_language`.
- `crawler/pipelines.py` writes the three fields into the sidecar and into every `manifest.jsonl` line.
- `crawler/spiders/passports.py` follows `[*payload_links, *anchor_links]` in that order, passes the hints in `Request.meta`, and `DEPTH_LIMIT` went from 3 to 5 because the newly found pages sit deeper.

## Results (run `2026-10-12T030451Z`; previous run in brackets)
- 129 items [97]; 143 requests; 128 responses of 200 (one is robots.txt); 12 redirects (307); 2 x 404; one 502 that the retry policy recovered. It finished naturally in 292 s [197 s], max depth 5, 3723 duplicate URLs filtered [743], 0 duplicate bodies, 40.7 MB stored [38.7 MB].
- Discovery source: payload 36, anchor 91, seed 2. Language hint: ne 103, en 24, none 2.
- **32 newly reached URLs.** English pages went from 1 to 25.
- `/process/` pages carrying a title: **86 of 86**. Across all 200s, 125 of 127 have one; the two exceptions are `/` and `/en`, the seeds, which nothing links to.
- The pages for the key documents are now fetched: citizen charter, Passport Act 2076, Regulations 2077, Procedure 2078, Regulations 2081, Directives 2071. **Fetched is not the same as held.** Read the next section before treating this line as good news.
- Both 404s are the government site's own broken links: an `href` with a stray Devanagari virama, and `info@nepalpassport.gov.np` written as a relative link instead of `mailto:`. Recording them as 404 in the manifest is correct.

## Two findings only running it could reveal
1. **Five of the twelve redirects left no trace.** `/ne/<path>` redirects (307) to `/<path>`. Seven produced manifest rows. Five landed on a URL we had already fetched, so Scrapy's dupefilter dropped the redirected request. Result: `/ne/downloads` appears nowhere in the manifest although we hold its content under `/downloads`. For step 016 (citations) this means a URL a citizen typed can be absent from our records while the page is in the corpus. We will need a lookup that tolerates this.
2. **Wire bytes vs stored bytes: 7.3 MB vs 40.8 MB, a factor of 5.6.** This resolves an apparent contradiction in `docs/PROGRESS.md`, which recorded the earlier run as "6.9 MB" while its files on disk measured 38.7 MB. Both were true: 6.9 MB was what crossed the network (gzip-compressed), 38.7 MB is the decompressed bodies we keep. HTML and JSON text compress very well, which is why the ratio is so large. Plan disk space from the stored figure.

## A finding after the step: we fetched the pages, not the documents
Once the step was finished, the planner opened the newly fetched pages and looked at what was *inside* them. The results above are still correct, but what they mean changed.

- **The Nepali document pages are shells around a PDF.** These seven pages: राहदानी ऐन, २०७६ (`/pages/PassportAct2076`), राहदानी नियमावली, २०७७ (`/pages/PassportRegulations20771`), राहदानी कार्यविधि, २०७८ (`/pages/PassportProcedure2078`), राहदानी नियमावली, २०८१ (`/pages/passport-regulations-2081`), राहदानी निर्देशिका (पहिलो संशोधन), २०७१ (`/pages/passport-directives-2071-ne`), नागरिक बडापत्र (`/pages/CitizenCharter`) and डिजिटल नागरिक बडापत्र. Each has only about 1,000 characters of visible text, and all of it is menu and footer boilerplate. The real document sits in an `<iframe>` (a box that shows another web address inside the page) pointing at `verification1.nepalpassport.gov.np/uploads/...pdf`. That makes **seven PDFs**. Before this step we knew of one (the citizen charter).
- **The English `-en` pages are empty shells.** There is no PDF reference in the HTML *or* in the decoded flight payload, and their page metadata still says "Department of Passports" rather than the Act's name. So "English pages 1 -> 25" counts pages, not content. On this site the authoritative text of the passport law exists only in Nepali, and only as PDFs.

**The lesson.**
1. "We fetched the page" and "we have the document" are different claims, and only looking inside tells you which one you have. A report of 129 pages, all status 200, looked like success. The text of the law was in none of them.
2. Measure content, not just status codes and counts. A cheap proxy is the ratio of visible text to page size. About 1,000 characters of boilerplate on a 53 KB page means the real content is somewhere else. A check like this belongs in the crawl report, next to the status counts.
3. The step still paid for itself. Those seven PDF URLs were unknown and unreachable before it, and they now sit in our stored HTML. Fetching them is a small, defined job instead of a hunt. Discovery made the gap visible and measurable, which is the point of doing the cheap step first.

## Alternatives we didn't choose
- **A headless browser (Playwright/Selenium):** unnecessary, since the URLs and names are already in the HTML we download. A browser adds a heavy dependency, slows every crawl, and makes politeness harder to reason about (one page load can trigger many requests).
- **Constructing `/en/<path>` URLs from Nepali paths:** this was the original plan and it is wrong. English pages have their own slugs: `/pages/PassportAct2076-en`, `/pages/en-passport-regulations-2081`, and `/pages/page-5` for "Download". Construction would have produced 404s. English is *discovered* from the `/en` seed's own payload.
- **Guessing a page's language from its body:** pages mix scripts, so this would be unreliable inside a crawler. It belongs in `processing/`.
- **Regex-and-`.replace()` unescaping:** see the `json.loads` point above.

## Try it yourself
`CRAWLER_CONTACT=<your contact address>` must be in `.env`, or the crawler refuses to start (deliberate, see 005).

```powershell
.venv\Scripts\Activate.ps1
pytest tests\test_crawler_discovery.py tests\test_crawler_storage.py
.venv\Scripts\python -m scrapy crawl passports
$run = Get-ChildItem data\raw\nepalpassport.gov.np | Sort-Object Name | Select-Object -Last 1
Get-Content "$($run.FullName)\manifest.jsonl" -Encoding utf8 | Select-String 'payload' | Select-Object -First 3
```
Each matching line should show a `title_hint` (for example a Nepali menu name), plus `discovered_via` and `discovered_language`. The same fields are in each `<hash>.html.json` sidecar. A full crawl took about five minutes here, so be patient and do not shorten the delay.

## Problems we hit
The two findings above. Neither was a crash: the run looked healthy, and only comparing manifest rows with redirect counts and byte totals exposed them.

## What's next
**Step 005c, fetching the asset-subdomain PDFs.** On 2026-10-12 the developer decided to do this *before* step 006 (page filtering). Without those documents the corpus holds no legal text, and steps 007 (PDF extraction) and 008 (Preeti/legacy fonts) would have nothing real to work on. Step 006 follows after that. Deliberately left for later:
- The citizen charter PDF is still our Preeti test case: it has 84 `/Font` references against only 4 `/ToUnicode` maps (the tables that tell a reader which Unicode character each glyph is). So it is born-digital, not scanned, but likely to extract as gibberish.
- Anchor-derived titles can be noisy. `/blogs/PrivacyPolicy` picked up "Privacy PolicySun Apr 20 2025 | Depa..." from concatenated card text. Treat `title_hint` as a hint, as its name says.

**Teaching point (from review):** a crawler can only follow links that exist in the HTML it receives, and modern sites hide their real menu inside JavaScript data, which here also held the only readable name of each page. So we record where a link came from and what it was called at crawl time, kept separate from any claim about the page itself. The crawler's job is to remember what it saw; interpreting it belongs to `processing/`.

## Check your understanding
1. Why did `a::attr(href)` miss the citizen charter and the Passport Act, and why did we not need a browser to find them?
2. A URL appears in both the menu payload and as a "click here" link. Which name is stored, and which mechanism decides that?
3. Why is `discovered_language: en` on a page that is actually in Nepali not a bug?
4. The crawl reported 129 pages, all 200. Why is that not proof that the Passport Act is in our corpus, and what cheap measurement would have warned us?

<details>
<summary>Answers</summary>

1. Their menu items are dropdown triggers and a `<div role="button">` with no `href`. But the menu data, with URL and name, is embedded in the HTML as the Next.js flight payload, so parsing what we already download was enough.
2. The payload name. Payload links are yielded first, and Scrapy's dupefilter drops the later request for the same URL, so the first discovery's hint wins.
3. The field records which language menu the link was found in, not the language of the body. The English menu reached `/downloads` first. Body language is judged later, in `processing/`.
4. A 200 only says the server answered. The Act's page is a shell with about 1,000 characters of boilerplate and an `<iframe>` pointing at a PDF we have not fetched. The ratio of visible text to page size (about 1,000 characters on 53 KB) shows that the content is elsewhere.
</details>
