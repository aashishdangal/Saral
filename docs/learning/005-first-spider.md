# 005 – The first spider: polite, verified, byte-exact raw storage

**Phase:** 1 · **Date:** 2026-10-10 · Committed straight to `main` (no issue, no PR)

## What we did
We built a **Scrapy** project with one spider, `passports`, for nepalpassport.gov.np (Department of Passports). It stores every response under `data/raw/<domain>/<UTC timestamp>/`: one file named after the SHA-256 of its bytes, one JSON **sidecar** describing it, and one line per response in `manifest.jsonl`. It does no text extraction, no keep/skip filtering and no database writes. Final state: 127 tests passed, 1 skipped (38 of them in `tests/test_crawler_storage.py`), `ruff` clean.

The step is small in features and large in lessons: we found five real bugs, all of them cases where Scrapy's defaults would have made us a worse citizen of the internet or a less trustworthy source.

## Why we did it
The pipeline is crawl → process → embed → retrieve → answer → website. [Step 004](004-db-schema.md) gave us a database and nothing to put in it. Before any filtering or cleaning, we need an honest, untouched copy of what the government sites said. Because **raw data is immutable** (never edited after it is written), we can fix a bug in `processing/` next month and re-run it over the same files without hitting a government server again.

## New concepts
- **Scrapy:** a Python crawling framework. You write a **spider** (visits pages, decides which links to follow, yields results). Each result is an **item** (a dict-like record; ours is `RawResponse` in `crawler/items.py`). Items flow through **item pipelines** (steps that save or clean them; ours is `RawStorePipeline`). Every request and response also passes through **downloader middlewares** (hooks around the actual network call: robots.txt checks, retries, decompression). Think: spider = what to fetch, middleware = how to fetch it, pipeline = what to do with it.
- **Middleware order:** each middleware has a number in `DOWNLOADER_MIDDLEWARES`. `process_request` runs from low number to high, on the way out to the network. `process_response` and `process_exception` run from high to low, on the way back. Counter-intuitive but logical: the last one to touch the request is the first to see the reply. This is why our `RecordContentEncoding` sits at 595: it must see a response before `HttpCompressionMiddleware` (590) does.
- **robots.txt:** a text file at `https://site/robots.txt` where a site tells crawlers what they may do. It is written for crawlers like us. `Disallow: /admin` and `Allow: /public` are access rules. `Crawl-delay: 10` is a request to wait 10 seconds between requests. They are different things, and (bug 1) Scrapy only enforces the first kind.
- **Content-addressed storage:** name a file after a hash of its contents, e.g. `3f9a...c1.html`. A SHA-256 is a 64-character fingerprint of the bytes. It buys three things: no URL ever touches the filesystem (a strange URL cannot escape the folder or hit Windows' illegal characters); identical bodies collapse into one file; and "file exists" means "same bytes" without any collision argument.
- **Atomic write:** write to `name.part`, then `os.replace` it to `name`. A crash mid-write leaves a stray `.part`, never a half-written file under the final name that a later "does it exist?" check would trust. See `_atomic_write()`.
- **Manifest vs sidecar:** `manifest.jsonl` is JSON Lines: one JSON object per line, append-only, one line per response, including duplicates and redirects. It is the evidence log. A sidecar (`<hash>.html.json`) describes only the *first* URL that produced a body, so later steps wanting every URL must read the manifest.
- **Certificate chain:** an HTTPS site proves its identity with a *leaf* certificate, signed by an *intermediate*, signed by a *root* that your machine already trusts. The server must send the leaf and intermediates. "Unable to verify the first certificate" means the chain stops short of a trusted root, usually because the server forgot its intermediate.

## How it works
- `crawler/spiders/passports.py` → `PassportsSpider.parse()`: yields one `RawResponse` per response, then follows links only if the page was a successful HTML page. It follows the exact host only.
- `crawler/pipelines.py` → `RawStorePipeline._store()`: writes the body (skipped if the hash already exists), then the sidecar, then the manifest line. Sidecar comes before the manifest so a manifest line never points at a missing sidecar. `is_soft_200()` flags servers that answer 200 with the homepage when asked for `/robots.txt`.
- `crawler/middlewares.py` → `FailedRobotsBlocker` and `RecordContentEncoding` (below).
- `crawler/settings.py`: politeness, TLS and the delay table. `build_user_agent()` refuses to start without `CRAWLER_CONTACT`, so the User-Agent always reads `... contact: <address from CRAWLER_CONTACT>`. That refusal is deliberate: no anonymous crawling of government servers.

## The five real bugs (all measured)
1. **Scrapy ignores `Crawl-delay`.** 8 of our 15 Phase 1 sites declare `Crawl-delay: 10`. `scrapy/robotstxt.py` defines a `crawl_delay()` method, but nothing in `downloadermiddlewares/`, `core/` or `extensions/` calls it, so `ROBOTSTXT_OBEY` enforces Allow/Disallow only. Fix: a `CRAWL_DELAYS` map and `delay_for()` in `settings.py`.
2. **Scrapy randomises the delay.** `DOWNLOAD_DELAY_JITTER` defaults to 0.5 (plus or minus 50%), so a 10 s delay was really 5 to 15 s, and our 2 s floor could become 1 s, under the rate CLAUDE.md commits to. Set to 0. (The older `RANDOMIZE_DOWNLOAD_DELAY` is deprecated in Scrapy 2.19.)
3. **The original URL was lost on every redirect.** In the first live run 14 of 34 responses were 307 redirects, yet all 18 stored manifest rows had `url == final_url`: after a redirect, `response.request` *is* the redirected request. Fix: read `response.meta["redirect_urls"][0]`. A later run had 16 of 19 rows with a different original URL, e.g. `https://nepalpassport.gov.np/suggestion-form` → `https://nepalpassport.gov.np/en/suggestion-form`. This matters because step 016 cites sources, and a citation must name the URL the citizen would click.
4. **Scrapy does not verify TLS certificates by default.** `DOWNLOAD_VERIFY_CERTIFICATES` defaults to `False`, and `scrapy/core/downloader/contextfactory.py` calls its class the "Non-peer-certificate verifying HTTPS context factory". Proof: a probe spider fetched immigration.gov.np with HTTP 200 although `openssl` rejects its chain with "unable to verify the first certificate". This is the most serious bug of the step. We store what we fetch and later cite it as official guidance, so a man-in-the-middle, hijacked DNS or captive portal could have us republish fabricated fees, with a citation. Fix: `DOWNLOAD_VERIFY_CERTIFICATES = True`.
5. **Turning verification on broke every site.** A crawl of nepalpassport.gov.np, which has a valid certificate, failed with "certificate verify failed" and 0 items. Twisted (Scrapy's network layer) verifies through OpenSSL, and OpenSSL's default trust paths on this machine do not exist: `openssl_cafile C:\Program Files\Common Files\SSL/cert.pem -> exists: False`, `openssl_capath ...\SSL/certs -> exists: False`. Our recon script never noticed because CPython's `ssl` module loads the Windows certificate store itself, which OpenSSL does not. Fix: `os.environ.setdefault("SSL_CERT_FILE", certifi.where())`, with `certifi` now a pinned direct dependency. The general lesson: two libraries on one machine can disagree about whether a site is trustworthy.

Two smaller ones: 4xx/5xx responses never reached the pipeline because `HttpErrorMiddleware` drops them before the spider (fixed with `HTTPERROR_ALLOW_ALL`, so a 404 shows up in the manifest). And `allowed_domains` matches *subdomains*, so the spider wandered into `online.nepalpassport.gov.np` and `emrtds.nepalpassport.gov.np`, separate applications with their own robots.txt; `parse()` now follows the exact host only.

## Fail closed
Scrapy's `RobotsTxtMiddleware` treats a *failed* robots.txt download as "no rules": in `downloadermiddlewares/robotstxt.py`, `_robots_error` sets the parser to `None` and `process_request_2` returns immediately, letting the request through. We cannot tell "this site has no rules" from "this site is down right now", and guessing in our own favour is not acceptable on someone else's government server. `FailedRobotsBlocker` fails closed. Verified live against immigration.gov.np: 4 `DownloadFailedError` on robots.txt, then "robots.txt fetch failed for immigration.gov.np; blocking this host", then 1 `IgnoreRequest`, and the spider's `parse()` never ran.

## Honesty: what "byte-for-byte" means
It means the **decoded** body. `HttpCompressionMiddleware` decompresses before we see the response (one run: 6,073,872 bytes decoded from the wire) and then *deletes* the `Content-Encoding` header (`del response.headers["Content-Encoding"]`). That is why our first attempt recorded `content_encoding = null` on all 19 rows while every response had in fact been gzipped. `RecordContentEncoding` at order 595 now captures it first; the latest run records `"gzip"`.

## Alternatives we didn't choose
- **Browser automation (Playwright/Selenium):** 13 of 15 Phase 1 sites are server-rendered and Devanagari arrives in the raw HTML, so it is unnecessary weight. Only nepal.gov.np needs it (31 characters of visible text without JavaScript) and it is deprioritised.
- **A bespoke spider per site:** 8 of the 15 run the same CMS (byte-identical robots.txt, same ETag `669a363f-1e`, all nginx/1.26.1, sitemap sections matching down to the same misspelling `sitemap-additonal.xml`). Step 011 should parameterise one spider instead.
- **Writing crawl status to the database now:** deferred to step 011, when there are many sites to report coverage for. `manifest.jsonl` is the record until then.
- **A custom `DOWNLOADER_CLIENTCONTEXTFACTORY` for the CA bundle:** `SSL_CERT_FILE` is three lines and also fixes any other OpenSSL-based library we add later.

## Try it yourself
`CRAWLER_CONTACT=<your contact address>` must be in `.env`, or the crawler refuses to start.

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python -m scrapy crawl passports -s CLOSESPIDER_PAGECOUNT=20
$run = Get-ChildItem data\raw\nepalpassport.gov.np | Sort-Object Name | Select-Object -Last 1
(Get-ChildItem $run.FullName -Filter *.html).Count      # N html files
(Get-ChildItem $run.FullName -Filter *.html.json).Count # same N sidecars
(Get-Content "$($run.FullName)\manifest.jsonl").Count   # one line per response
Get-ChildItem $run.FullName -Filter *.part              # must print nothing
pytest tests\test_crawler_storage.py
```
Look for equal numbers of `.html` files and sidecars, one manifest line per response, and no `.part` files. Lines and files matched exactly in our runs; they diverge only when two URLs return identical bytes, because the second one is recorded in the manifest with `duplicate: true` and no new file. Redirects do not add lines: Scrapy follows them internally, so the spider sees one response per URL it asked for. Our latest verified run: 10 responses of status 200, 7 redirects, 9 items, 9 html files, 9 sidecars, no `.part` files, `content_encoding` `"gzip"`, zero errors. The page count varies between runs.

## Problems we hit
The five bugs above. In each case the symptom looked fine (rows stored, HTTP 200s) and only measuring against the source code or against `openssl` exposed it.

## What's next
Step 006, page filtering. A finding from recon reshapes it: IRD's `sitemap-pages.xml` lists only 9 static pages, while its `sitemap-news.xml` is paginated across 5. In Nepali government practice the document that states a fee or procedure is usually a dated notice or circular in the news stream, often a PDF. So "skip news" must mean skip news-as-news while keeping notices that define a service, a fee or a required document.

## Check your understanding
1. A middleware at order 595 and one at 590 both handle responses. Which sees the response first?
2. Why is the stored file named after the SHA-256 of its bytes instead of after the URL?
3. Why did turning on certificate verification break a site with a valid certificate?

<details>
<summary>Answers</summary>

1. The one at 595: `process_response` runs from high to low numbers. That is why `RecordContentEncoding` can read `Content-Encoding` before `HttpCompressionMiddleware` (590) deletes it.
2. No URL touches the filesystem, identical bodies collapse into one file, and "file exists" means "same bytes".
3. Twisted verifies via OpenSSL, whose default CA paths do not exist on this Windows machine, so it had no trusted roots. CPython's `ssl` reads the Windows store, which is why the recon script worked. We point `SSL_CERT_FILE` at certifi's bundle.
</details>
