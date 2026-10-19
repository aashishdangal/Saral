# 011g — Triage before OCR: deciding what is *not* worth reading

## What was done

The pipeline was made to run on all 17 Phase 1 sites instead of only `nepalpassport.gov.np`,
and then — the part this note is really about — **36,965 pages of scanned PDFs were measured and
24,985 of them were deliberately dropped** before OCR ever touched them.

Three separate pieces of work:

1. **Per-site extraction config was measured, not copied** (`scripts/measure_chrome.py`,
   `scripts/propose_site_rules.py`).
2. **Four "this code has only ever seen one site" bugs were fixed** so one bad input stops being
   able to cost a whole site.
3. **Document triage**: the OCR queue was bucketed by what the documents actually *are*, and the
   classes that are not citizen service content were skipped.

## Why

### The number that forced the question

Nine of the seventeen sites had reached the routing step, and their OCR queue measured 4,490
pages. At the then-assumed 3 s/page that was under four hours, so the plan was simply to run it.

That estimate was wrong twice over, and both errors are worth keeping:

- **The rate was wrong.** Measured from completed output files rather than assumed: **5.5 s/page**,
  not 3. Always derive a rate from work that has actually finished.
- **The sample was biased.** Those nine sites were the nine that finished *first* — which is to
  say, the small ones. When the remaining eight were measured the queue was 36,965 pages, eight
  times larger. A sample drawn by "whatever completed already" is a sample sorted by size.

Together: **not 4 hours but 56 hours of serial OCR**, with `nepalpolice.gov.np` alone an
18-hour single-threaded job.

### Why more cores was the wrong answer

The obvious reaction is parallelism — 16 cores, so shard the big sites and get it down to 3.5
hours. That would have worked, and it would have been a mistake, because it answers the question
"how fast can we read these?" when the real question is "**should we read these at all?**"

So the queue was bucketed by what the documents are:

| pages | docs | what they are |
|---:|---:|---|
| 8,666 | 11 | customs tariff — **eleven separate yearly editions** |
| 6,240 | 485 | staff transfers, postings, promotions |
| 3,087 | 35 | journals, publications, periodic plans |
| 2,223 | 26 | annual / progress / audit reports |
| 2,014 | 83 | **acts, rules, regulations** |
| 1,716 | 146 | exam results, vacancies |
| 1,309 | 456 | tenders, bid invitations, notices |
| 59 | 17 | **forms, fees, citizen charters** |

CLAUDE.md's skip list already named most of this — "news, photo galleries, tender notices, event
announcements, **staff transfer notices**". The pipeline was about to spend two days of CPU
reading documents the project's own rules say to throw away. And the cost is not just time: every
transfer notice and trade statistic that lands in the corpus is something retrieval can surface
*instead of* a service answer. **OCR'ing them would have been worse than slow — it would have
made the product less accurate.**

### The tariff: why "keep the newest only" is a correctness decision

Eleven editions of the customs tariff, 8,666 pages, 28% of the whole queue. These are real fee
data, which CLAUDE.md explicitly keeps — so the naive reading is "keep them all".

But only one edition is in force. Six superseded tariff books sitting in the corpus next to the
current one is a retrieval trap: a question about customs duty could come back with a 2077 rate
presented as today's. CLAUDE.md is unambiguous that this is a bug, not a limitation — "a
confident guess is a bug", and "a wrong answer costs a real person time and money". So the
current edition (२०८३।०८४, 683 pages) is kept and the other ten, 7,983 pages, are skipped.

**Keeping less data made the answers more trustworthy.** That is not a trade-off against quality;
it *is* quality.

## Key concepts

### A document with no title still has to be classified

405 documents (5,942 pages) had no usable title. Their titles were literally `5`, `2`, `9`,
`pdf 1.pdf`, `प्रतिवेदन`. Guessing either way was unacceptable: OCR them all and we spend nine
hours on probable junk; skip them all and we may silently lose a citizen charter whose title tag
was broken.

So they were **sampled**: the first page of each of a spread of them was OCR'd — first page only,
because the goal was to identify the *kind* of document, not read it. That cost a few minutes and
settled the question. They were drug-control journals, `EMPOWERMENT (A journal of MoWCSC)`,
national trafficking reports, `Police Mirror`, expenditure statements, bid invitations, and new
year greeting messages — the same classes already being skipped.

The lesson is not "sample your data", which everyone already agrees with. It is that **a few
minutes of looking replaced a nine-hour bet**, and that the cheap look was available the whole
time.

### Word boundaries do not survive filenames

While bucketing, `\bjournal\b` failed to match `A_Journal_of_Drug_Control_final_for_web.pdf`.

`\b` is a boundary between a word character and a non-word character, and **`_` is a word
character**. So `journal_of` has no boundary after `journal`, and the pattern does not match.
Filenames are full of underscores, which is exactly where this bites.

The fix used throughout the rules is an explicit separator class instead:

```
(?:^|[^a-z])(?:journals?|publications?|bulletins?)(?:[^a-z]|$)
```

With `re.IGNORECASE`, `[^a-z]` does not match uppercase letters either, so this stays
case-insensitive without `[^a-zA-Z]`.

### Scope a rule change to what you intend to change

The skip rules had to apply to **documents only**. The HTML page set of these sites is what the
measured extraction calibration was derived from — `expected_chrome_blocks`,
`expected_shared_chars` and friends. Changing which *pages* are kept would silently invalidate
every one of those numbers and the guards built on them would start failing for reasons that look
nothing like the cause.

So every rule requires `.pdf` in the path:

```toml
[[sites."customs.gov.np".rules]]
label = "skip"
reason = "skip_section"
path_regex = '(?i)\.pdf'
title_regex = 'दरबन्दी'
```

`processing.filtering._rule_matches` ANDs the regexes it is given, so `path_regex` +
`title_regex` means "a PDF **and** a title matching this".

And then this was **verified rather than assumed**: classification was re-run into a scratch
directory and diffed against the live output.

```
total items: old 2109, new 2109
decisions changed: 71  (documents 71, NON-pdf 0)
document transitions: Counter({'keep_service->skip': 71})
```

Zero HTML decisions changed. *Then* the old output was moved aside and the site re-run.

### Keep rules must come first

`processing.filtering.classify` takes the **first** matching rule. The notice rule skips anything
titled `सूचना`, and a fee is routinely published as `शुल्क सम्बन्धी सूचना` — a fee notice. If the
skip rule ran first, that fee would be lost.

So keep rules for acts, charters, forms and fees are written ahead of the skip rules, and the
current tariff is written ahead of the rule that drops the superseded editions.

Worth knowing: a rule is an **override**, not the only path to being kept. A document matching no
rule still reaches the content measurement and is kept if it has content. So leaving a token out
of a keep rule is safe; the danger is only ever a skip rule that is too broad.

### A file the source itself serves broken

`opmcm.gov.np` (1,252 pages) stopped dead on one PDF. `pdfminer` raised `PSEOF('Unexpected EOF')`.

The file was 56,631 bytes with a valid `%PDF-1.3` header and no xref table — truncated
mid-stream. The useful question is *whose* truncation, because the answers differ completely: if
our crawl cut it short we must re-fetch, and if the server serves it that way there is nothing to
fetch. One `HEAD` request settled it:

```
HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Length: 56631
```

Byte-for-byte what we stored. The government CDN serves a broken file, and no amount of
re-crawling changes that.

So the failure is now **recorded instead of fatal** — but with a guard, because the thing that
must not become quiet is a *broken reader*:

```python
failed = [d for d in unextractable if d["reason"] == "extraction_failed"]
readable = len(records) + len(failed)
if len(failed) >= MIN_FAILED_TO_JUDGE and len(failed) > MAX_FAILED_SHARE * readable:
    raise ExtractionError(...)
```

One corrupt file is a fact about that file. One in ten is a missing dependency, and **a site that
silently extracted nothing looks exactly like a site that has nothing to extract**. That is the
failure mode worth paying a threshold to keep loud.

## Alternatives rejected

- **Shard OCR across all 16 cores and read everything** (~3.5 h). Rejected: it answers the speed
  question and ignores the corpus-quality one. Sharding is still available if the *kept* queue
  ever justifies it.
- **Skip the untitled 405 outright** (saves ~9 h). Rejected: risks silently losing real service
  content, and sampling cost minutes.
- **Keep all eleven tariff editions.** Rejected: a superseded rate retrieved as current is the
  exact failure CLAUDE.md calls a bug.
- **Skip the tariff entirely.** Rejected: the current edition is probably the single most
  consequential fee document in the corpus.
- **A hash-based skip list for the untitled residue.** Rejected: new config surface keyed to
  content hashes, which nobody can read or review, to save about two hours of spare-core OCR.
- **Raise the OCR request rate / lower DPI.** Not considered seriously: 300 DPI is what the
  Devanagari accuracy spike validated, and guessing at it would trade accuracy for time.

## How to verify

Dry-run the rules against the OCR queue without writing anything:

```powershell
# What each rule would keep, skip, or leave to the content measurement.
.venv\Scripts\python.exe -m processing.classify_run data\raw\customs.gov.np\<run>
```

Confirm the current tariff survives and the superseded editions do not:

```powershell
.venv\Scripts\python.exe -c @'
import json, pathlib
p = pathlib.Path(r"data\processed\customs.gov.np\<run>\classification.jsonl")
for line in p.read_text(encoding="utf-8").splitlines():
    r = json.loads(line)
    if "दरबन्दी" in r["url"] or "Tariff" in r["url"]:
        print(r["label"], r["url"][:100])
'@
```

Confirm a broken PDF is recorded rather than fatal:

```powershell
.venv\Scripts\python.exe -m pytest tests\test_doc_extraction.py -q
```

The gap is always written, empty included, so "no unreadable documents" and "nobody looked" are
different states on disk:

```powershell
Get-Content data\processed\opmcm.gov.np\<run>\text\unextractable.json
```

## What comes next

- **Step 012, chunking.** This was the step waiting on all of the above: the corpus had to be
  ready before it could be split.
- **The `TODO_VERIFY` office names** on 11 sites, and the fee tables, which are all
  `verified: false`. No fee is publishable until a human checks it against the source PDF.
- **The depth limit** still cuts 3,526 URLs (`mofa` 1,840, `customs` 599, `dofe` 533). Deferred
  by decision, not resolved.
- **`mowcsc`'s untitled documents were skipped** after this note was first written (developer's
  decision, 2026-10-19). They were 2,401 of its 2,708 OCR pages and the critical path for the
  whole corpus. Listing all 182 of them first was what made this safe, and it changed the fix:
  the CMS puts a menu label where the title belongs, so real service content arrives titled
  `डाउनलोड`, `सामान्य अभिलेख` or just `3`. A blanket "no title, no OCR" rule would have dropped
  thirty कार्यविधि, निर्देशिका, नीति and महासन्धि documents -- exactly the acts and rules CLAUDE.md
  keeps. So the keep rules were extended to match the **filename** as well as the title, placed
  at the front of the rule list where nothing can outrank them, and only then were numeric-titled
  PDFs skipped. 1,615 pages of residue remain across the four sites and are a known quality item
  for chunking rather than a settled question.
