# 006 – Deciding what is worth keeping

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
Every crawled item (151 of them) now gets a verdict: `keep_service`, `keep_context` or `skip`, plus a reason code. The verdicts are written to `data/processed/<domain>/<run>/classification.jsonl`. Nothing is deleted and `data/raw/` is never touched. On run `2026-10-12T032237Z` the result was **112 `keep_service`, 7 `keep_context`, 32 `skip`**. Final state: 233 tests passed, 1 skipped (an opt-in real-model test), `ruff` clean.

## Why we did it
Later steps cost something. Extraction (007), embedding and, above all, the hosted database (500 MB limit) should be spent only on content that helps a citizen get a service. Step 006 produces the work list for those steps: 119 kept items instead of 151.

The decision is stored as **metadata, never as deletion**. This matters more than it sounds. A filter is a guess about value, and guesses get revised. If a rule wrongly skips a fee page and we had deleted it, we would have to re-crawl. Because the verdict is a separate file, fixing a rule means re-running a script.

## New concepts
- **Three classes with reason codes, not a boolean.** `keep_service` answers a citizen's question about getting a service. `keep_context` is department background (who the office is, what it does). `skip` carries a reason such as `empty_shell` or `staff_paperwork`. A bare `False` tells you nothing; a reason you can `grep` tells you which rule to fix when something is wrong.
- **Where content actually lives.** On this site, text is in three places: the visible HTML (the DOM), the **Next.js flight payload** (a block of data the page ships to its own JavaScript, covered in [005b](005b-crawler-discovery.md)), and PDFs on an asset host ([005c](005c-asset-documents.md)). So "is the text short?" is the wrong question. Proof: `/concurrent-locations` has **917 DOM characters**, below the 960-character chrome baseline, yet **66,776 payload characters** holding real office phone numbers. Meanwhile `/pages/district_list` and `/pages/mission_list` have chrome-only payloads and are **measurably empty**: their data is fetched by JavaScript in the browser, which we don't have.
- **Chrome baseline.** "Chrome" means the menu and footer repeated on every page. Here that is about 960 DOM characters and about 24,300 payload characters. "Has content" must therefore mean *more than the chrome*, not "non-empty". Every page is non-empty.
- **Context budget.** `keep_context` is capped at 10% of kept items so background pages cannot crowd out service pages (see below).
- **Precision and recall.** Per class: precision = of the pages we labelled X, how many really are X. Recall = of the pages that really are X, how many we found. Which error is worse here? A wrongly skipped fee page is invisible to us and costly to a citizen, so **recall on service content matters more than precision**.
- **In-sample vs held-out.** Measuring on the data you tuned against is *in-sample*; it shows the rules fit, not that they generalise. See the honesty section.

## How it works
- `processing/filtering.py`: computes signals for each item; `classify()` applies them in a fixed order; the context budget is applied afterwards.
- `processing/site_rules.py` + `processing/site_rules.toml`: per-site config, loaded with stdlib `tomllib` (no new dependency). HTML parsing uses `parsel`, which comes along with Scrapy rather than being pinned directly in our requirements.
- `crawler/discovery.py`: a small refactor exposes `payload_chunks()`, so the spider and the filter share **one** payload decoder. Two decoders would drift apart.
- `processing/classify_run.py`: the CLI. Reads a raw run, writes `classification.jsonl`, and reconciles 151 records against 151 manifest rows with an explicit `raise` rather than an `assert`, because `python -O` strips asserts and reconciliation is a correctness guarantee.
- `processing/measure_filter.py`: scores the output against hand labels.
- `tests/test_filtering.py`: the tests.

### The order of checks is the whole lesson
A page with little text but an embedded document is `keep_service` / `shell_with_document`, and that check runs **before** any text threshold. Seven pages are exactly this shape: both charters and five legal texts. Each is roughly a thousand characters of chrome around an `<iframe>` holding the real PDF. The obvious rule, "too little text, skip", would have deleted every law in the corpus, and nothing would have looked broken. Same data, same thresholds; only the order of the checks decides whether the Act survives.

### A signal that was too broad (caught in review)
`has_embedded_document` first counted *any* `<a href="*.pdf">` anywhere on the page, chrome included. It worked here only because this site's footer happens to have no PDF link. The first site with one would have turned **every empty page** into a keep. It now counts only `<iframe src>`, which is what the legal pages are. A page that merely links to a PDF is still kept, on its own, as `official_document`. General point: a signal that happens to work on your one site is not a working signal.

### Thresholds are hypotheses, so the check must fail loudly
The margins are +200 DOM and +3,000 payload characters over the chrome. The largest *empty* page is +41 DOM / +2,202 payload; the smallest *real* page is +716 DOM. The gap is a few hundred characters wide, calibrated on one site of fifteen. So `classify_run` raises `CalibrationError` and exits with code 1 when:
- the observed minimum deviates from the configured chrome by more than 25%, or
- the share of pages passing the content test is implausible (under 5% or over 95%; skipped below 10 pages).

On the real run: 4.5% DOM deviation, 0.4% payload deviation, 12.0% content share. All pass. It must fail in **both** directions. If the real chrome is larger than configured, every page looks like content. If smaller, nothing does. Either way the filter would be confidently wrong.

### The context budget is an inequality
We want `context ≤ a × (service + context)` with `a = 0.10`. Rearranging: `context × (1 − a) ≤ a × service`, so `context ≤ service × a / (1 − a)`. The cap is `floor(service × a / (1 − a))`. It is *not* 10% of service. If over the cap, items are demoted in a deterministic order: non-documents before documents, then smaller content first, then by URL. A demoted item keeps its `final_url`. Today: 7 of 119 kept items = **5.9%**, so the cap has never actually bitten.

### Per-site rules, and never a silent default
`site_rules.toml` holds rules per site, first match wins, with an `except_title_regex` carve-out. The case it exists for comes from step 005: the tax office (IRD) publishes fee changes as dated notices in its news stream. "Skip news" must mean skip news *as news*, while keeping a notice that defines a fee or a required document. A missing site or key raises `SiteConfigError` naming the site and the key. Inheriting another site's calibration is how a filter goes quietly wrong, so there is no fallback.

## Results
- keep_service: 86 `service_section`, 16 `official_document`, 7 `shell_with_document`, 3 `has_content`.
- keep_context: 7 `department_background`.
- skip: 13 `empty_shell`, 7 `skip_section`, 5 `staff_paperwork`, 2 `homepage_navigation`, 2 `broken_source_link`, 2 `http_error`, 1 `listing_page`.
- 6.3% of the 127 HTML pages embed a document (the 7 legal pages plus the org chart page).
- **Idempotent:** two runs produced byte-identical files (same SHA-256).

## How honest is the measurement?
Ground truth is `eval/filter_labels.jsonl`: 151 hand-authored labels, each with a reason, written by the planner from the developer's criteria of 2026-10-12. Agreement is 151/151, with precision and recall 1.000 on all three classes. **That number is in-sample, not held out.** The labels were authored from this same run, and the config was chosen while the labels were visible. It shows the rules encode the stated criteria; it does **not** show they generalise. The honest test is site two, in step 011.

That caveat is recorded in the docstring of `processing/measure_filter.py` and printed as a `NOTE:` footer by `report()`, so it travels with the output instead of living in a chat log. The lesson: never let a measurement you tuned against your own labels pass for independent validation, and write the caveat where the next reader will see it.

## Two judgment calls the developer made
These are decisions, not facts.
- **Staff paperwork is out.** 5 of the 22 documents are government-employee property declarations; they are treated like CLAUDE.md's "staff transfer notices" and skipped as `staff_paperwork`.
- **Policy pages are context.** ISO 9001:2015 and the privacy policy (गोपनीयता नीति) have real text but describe no service. The classifier called them `keep_service`; the developer ruled `keep_context`. Nothing measurable separates a policy page from a service page. It is a human judgment, encoded as an explicit rule with a comment saying who decided and when.

## Alternatives we didn't choose
- **A boolean keep/skip:** simpler, but loses the reason and has nowhere to put background pages.
- **A single length threshold:** the approach the order-of-checks section shows would delete the laws.
- **Deleting skipped files:** irreversible; see "Why we did it".
- **Default rules for unknown sites:** convenient, and exactly how a filter goes quietly wrong.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m processing.classify_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z
.venv\Scripts\python.exe -m processing.measure_filter data\processed\nepalpassport.gov.np\2026-10-12T032237Z\classification.jsonl
pytest
```
The first command classifies the run. If calibration fails it raises `CalibrationError` and exits 1 (check with `$LASTEXITCODE`). The second prints precision/recall per class and the `NOTE:` footer. Run the first twice and compare `Get-FileHash` of the output file to see idempotence.

## Problems we hit
Review caught the over-broad `has_embedded_document` signal (above). It also asked for the loud calibration check, and for `raise` instead of `assert` in reconciliation.

**The reviewer's teaching point:** filtering is a measured decision about where each page's content actually lives, so "is the text short?" is the wrong question. Any threshold calibrated on one site is a hypothesis about that site's boilerplate and must be paired with a check that fails loudly when a new site breaks it.

## What's next
**Step 007, HTML and PDF text extraction**, with a work list of 119 kept items. It must honour two things. First, content lives in three places, so a DOM-only extractor would silently lose the office contacts on `/concurrent-locations`. Second, the seven legal pages hold no text of their own, so a page's citation URL and its content come from different places. Open TODO: `district_list` and `mission_list` are client-rendered, so finding the data API behind them is still outstanding.

## Check your understanding
1. Why does the `shell_with_document` check run before the text-length threshold?
2. With `a = 0.10` and 90 service items, how many context items are allowed? Why isn't it 9?
3. The measurement says 151/151. Why is that not evidence the filter will work on site two?

<details>
<summary>Answers</summary>

1. Those pages have almost no text of their own; the content is the embedded PDF. A length rule first would skip every law and both charters.
2. `floor(90 × 0.1 / 0.9) = 10`. The cap is 10% of service + context (10 of 100), not 10% of service (which would be 9).
3. The labels were written from the same run and the config was chosen while seeing them, so it is in-sample. It shows the rules encode our criteria, not that they generalise; site two (step 011) is the real test.
</details>
