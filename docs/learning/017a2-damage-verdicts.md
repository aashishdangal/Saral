# 017a-2 – Giving the human verdict a home, and a metric that moved by noise

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Committed straight to `main` (no issue, no PR)

> **Scope, up front:** this step records 13 human decisions in a validated data file and wires them into `rag/selection.py`. It did **not** improve retrieval. The more important result is a finding about the eval itself: it cannot resolve a one-question change (see "The finding that matters more").

## What we did
[017a](017a-corpus-cleanup.md) added a damage rule: a document whose text is badly damaged by legacy-font (Preeti) conversion is dropped from the index. If its title or slug names service content (a form, a fee schedule), it is instead *held back for a human*, because silently deleting it could cost a citizen a wasted trip. This step gives that human decision somewhere to live: `rag/damaged_reviewed.toml`, read by `rag/selection.py`. The 13 held documents (90 chunks) were reviewed and the index went from 31,397 to **31,307** chunks. The held-for-review list is now empty.

## Why we did it
A "held" list that nobody can clear is a to-do list that grows forever. A decision also has to be *data*, with a date and a reason, not something somebody remembers making. Pipeline position: crawl -> process -> **select what to embed** -> embed -> retrieve -> answer -> website.

## New concepts
- **Verdict.** A human's ruling on one document. Three exist:
  - `drop`: not worth repairing; never embed.
  - `reocr`: real service content, too damaged to trust. Dropped from the index **and** put on a re-OCR worklist.
  - `keep`: readable enough as it stands; index it.
- **Re-OCR.** OCR (reading text from an image of a page, see [009](009-ocr.md)) applied again to a document whose built-in text layer is bad. `processing/unicode_damage.py` only *measures* damage and never repairs text. Step 009 repairs a text layer by rendering the PDF to an image and OCR'ing that. So "dropped from the index" and "lost forever" are different things, and `reocr` is how the project keeps them apart.
- **Exact key set.** Validating by listing precisely which keys are allowed (and required), instead of a deny-list of known-bad keys. A deny-list lets any new typo through; an exact set rejects everything unexpected.
- **Injectable dependency.** A function parameter that lets a test hand in fake data instead of the real file. Here: `select(chunks, *, verdicts=None)`.
- **HNSW.** The approximate nearest-neighbour index pgvector uses. "Approximate" means it can return a slightly different top list each time it is built (explained below).

## How it works
- `rag/damaged_reviewed.toml`: one `[[document]]` entry per reviewed document. Required keys: `url`, `verdict`, `reviewed`, `reason`. Extra documentation keys (`title`, `chunks`, `damage_share`) are allowed on purpose; the rule re-measures every run.
- `rag/selection.py` -> `_parse_damage_verdicts()`: validates with exact key sets and raises on: unexpected top-level keys, missing required keys, unknown keys, an unknown verdict, an empty reason, a duplicate URL.
- `load_damage_verdicts()`: reads the file, `lru_cache`d (read once per process). A **missing file is an empty mapping**, not an error, so a fresh checkout with no reviews can still select.
- `select()`: the damage rule consults the mapping. A verdict applies to **any** document the rule would drop, not only held ones, so `keep` is also how a document the rule gets *wrong* is rescued.
- **A verdict never resurrects a chunk the class rule dropped.** The damage rule runs last, so a tender stays a tender even if someone writes `keep` for it.
- `reocr_queue()` returns the worklist, and `python -m rag.embed_run --dry-run` prints it (now: 6 documents / 45 chunks), so the "to repair" pile stays visible.

### Why the validation is so strict
The precedent is [015c-1](015c1-alias-table.md): it shipped a test that passed on a typo'd TOML section because it only checked that loading did not raise. Here a silently ignored entry means a document nobody realises is still unreviewed. A check that cannot fail is not a check.

### The file was generated, not typed
The URLs are percent-encoded Devanagari, up to 200 characters. Hand-copying 13 of them risks one typo that silently un-reviews a document. So a script produced the file from the measured data. It also refused to run when one title matched no rule: the data had `ऐप` (U+0910) where the rule expected `एप` (U+090F). The script stopped instead of guessing a label. Small lesson: a generator should fail loudly on input it does not recognise, because a wrong label looks exactly like a right one.

### The verdicts
Developer, 2026-10-21, on the planner's recommendation after reading each document's worst chunk: **7 drop (45 chunks), 6 reocr (45 chunks)**.
- `NDRRMA_कार्यविधि`: drop. Systematically destroyed, and an internal committee procedure rather than a citizen service.
- `सापटी माग फारम`: reocr. A required-documents list that has lost characters outright (`व्यि�` carries a replacement character).
- `अवकाश भुक्तानी फारम`: reocr. Its text contains raw unconverted Preeti (`Gff]6M lgj[Qe/0f of]hgfdf`), which CLAUDE.md forbids embedding at all.
- Five SSF vacancy syllabi: drop. They matched the service signal only because सेवा there means "service group", not "service".

## The finding that matters more than the step
Re-scoring after the 90-chunk drop gave hit@5 (is a relevant chunk in the top 5?) of **8/20**, down from 9/20. q07 ("passport kasari banaune") lost its only relevant hit. The tempting conclusion is "the cleanup broke something". Two checks first:

1. `rag/selection.py` at commit `1e8ada0` (before 017a) and now keep **identical chunk sets** for both documents involved. Neither rule touched either one.
2. Reloading the **identical** data again (same corpus, same code, same cached query vectors, only a fresh HNSW index build) put hit@5 back to **9/20** and MRR back to 0.327.

So the eval carries at least **+/-1 question of noise from HNSW graph construction alone**. q07's relevant chunk fell from rank 5 to 6, displaced by a chunk scoring 0.5358 against 0.5338, a cosine gap of 0.0020. Ties that close are decided by how the graph happened to be built.

**The general rule:** when a metric moves after your change, the first question is whether the metric can resolve a move that size. Answer it by re-running the *unchanged* configuration. If that alone moves the number, your change did not.

This does not rescue 017a. "No measured gain" still stands, now for a stronger reason: the measurement cannot see a one-question difference in either direction.

## Alternatives we didn't choose
- **Hand-edit the TOML:** the typo risk above.
- **A deny-list of bad keys:** passes any typo you did not predict.
- **Treat `reocr` as plain `drop`:** loses the distinction between "not worth it" and "worth repairing, not yet repaired".
- **Hard error on a missing file:** would break a fresh checkout for no benefit.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -m pytest -q tests/test_selection.py
python -m rag.embed_run --dry-run
```
Expected: 65 tests pass; the dry run ends with the re-OCR worklist (6 documents / 45 chunks) and no held-for-review list. To see the validation work, copy the TOML to a temp file, delete a `reason` line, and call `load_damage_verdicts(path)` on it: it raises instead of loading. (Call `load_damage_verdicts.cache_clear()` between attempts, since results are cached.)

Checks recorded: full suite **1664 passed, 1 skipped**; `ruff` clean. Five mutations, each fails a test: treating `keep` as a drop, never queueing `reocr`, ignoring the verdict mapping, removing the duplicate-URL check, removing the empty-reason check. Database 366.6 MB.

## Problems we hit
- **The hit@5 drop (8/20)**, above: noise, not damage.
- **A flaky safety check, recorded honestly.** `db/load_chunks.py` checks that "the nearest neighbour of chunk id N is itself". It runs an *approximate* HNSW search with no `hnsw.ef_search` setting (how widely the graph is searched) and probes a different chunk each run, so it asserts an approximate result as an exact fact. It failed once this step and passed on every rerun. The data was never in question: round trip 1.000000, no NULL embeddings. The check should be made exact or tolerant; that is not fixed here.
- **An open question for 017:** 014b recorded q07's top-5 *without* that 0.5358 chunk, although it scores above three of the five, and 014b's own approximate-vs-exact recall check reported 100% anyway. Either that check is too weak or something else differed. Unresolved.
- The `ऐप`/`एप` mismatch that the generator refused.

## What's next
**017c**, the raw-Preeti audit. `processing/legacy_text.detect_preeti` confirms 16 documents / 354 kept chunks that are still raw Preeti, including a 135-chunk `ऐन र नियमावली` and a 40-chunk labour-registration procedure. CLAUDE.md forbids embedding unconverted Preeti at all, so this comes before anything else. Then 016a-2 resumes.

## Check your understanding
1. Why does `reocr` exist as a separate verdict from `drop`?
2. Why does the loader check exact key sets instead of rejecting a list of known-bad keys?
3. hit@5 fell from 9/20 to 8/20 after the cleanup. What did we do before blaming the cleanup, and what did it show?

<details>
<summary>Answers</summary>

1. The damage tool never repairs text; step 009 repairs by re-running OCR on a rendered image. `reocr` documents are real service content that can come back once repaired, so they are queued, not forgotten. `drop` means nobody will ever repair it.
2. A deny-list only catches typos someone predicted. An exact set rejects every unexpected key, so a misspelt field cannot be silently ignored and leave a document unreviewed.
3. We confirmed the selection code kept identical chunk sets for the two documents involved, then reloaded the identical data. hit@5 returned to 9/20, so the eval has at least one question of HNSW build noise and cannot resolve a one-question change.
</details>
