# 017c-2 – The raw-Preeti safety floor: decide on lines, remove by density

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Committed straight to `main`

> **Scope, up front:** this is a **safety floor, not a repair.** It stops unconverted Preeti reaching the index. It recovers nothing. A dropped document is not a fixed document; recovery is step 017d.

## What we did
We added a fourth selection rule to `rag/selection.py`, `document_raw_preeti` (rule name `RULE_RAW_PREETI = "raw_preeti"`). It finds documents whose text layer is unconverted Preeti and removes them from what gets embedded. Nothing was written to any database, and there was **no reload, no re-embed and no eval run**. The live index still holds the old selection until the developer chooses to reload, because a reload moves the eval baseline.

## Why we did it
CLAUDE.md: "Never send unconverted Preeti text to embeddings." [017c-1](017c1-raw-preeti-audit.md) showed the rule was being broken: about 11 documents and 313 chunks of gibberish like `cfjZos ;dGjo ug]{,` were indexed, because `processing/legacy_text.py` judges the **whole document** and a Unicode-heavy document dilutes the score. Read that note for the diagnosis; it is not repeated here. With 016a-2 about to quote chunks to citizens, the gibberish had to go first. Pipeline position: crawl -> process -> **what reaches the index** -> embed.

## New concepts
- **Truthiness.** In Python, an empty list, `0`, `None` and `{}` count as false in an `if`; almost everything else counts as true. `detect_preeti(text)` returns a **dict** like `{"is_preeti": False, ...}`. A non-empty dict is always true, so `if detect_preeti(line):` is true for **every** line in the corpus. The rule would look like it works at any threshold. You must read `detect_preeti(line)["is_preeti"]`. This exact mistake appeared in the example code of the 017c-1 note.
- **Decision level vs removal level.** The level where evidence is reliable and the level where the damage lives are different things. This is the lesson of the step (below).
- **Dense vs sparse.** The *share* of a document's judged lines that are Preeti. High share (dense): the document *is* Preeti. Low share (sparse): a Preeti run sits inside otherwise good text, such as a title page.

## How it works
All in `rag/selection.py`:
- `_preeti_lines(text)`: for one chunk, splits into lines, skips any line with fewer than `MIN_LINE_CHARS = 20` non-space characters (too short to judge), and counts lines where `detect_preeti(line)["is_preeti"]` is true. Returns `(hits, judged)`.
- `document_raw_preeti(chunks)`: adds those counts per `source_url`, **skipping `is_ocr` chunks**, and keeps only documents with at least `MIN_PREETI_LINES = 10` hits and a hit share of at least `MIN_PREETI_LINE_SHARE = 0.002`. It deliberately does **not** reuse the whole-document gate, because that is the gate that failed.
- `is_dense_preeti(hits, lines)`: share >= `RAW_PREETI_DENSE_SHARE = 0.20`.
- `select()`: a final pass over what rules 1-3 kept. Dense document: every chunk goes. Sparse document: only chunks that themselves contain a Preeti line go. It overrides a `keep` verdict and a hold-for-review, unlike [017a's damage rule](017a-corpus-cleanup.md): those are rulings about *damage*, and a confirmed raw-Preeti document is unusable as it stands.

### The central lesson: decide at one level, remove at another
The **trigger** is document-level, counting lines, because one line is weak evidence and a whole document's worth of lines is strong. But the **removal** should happen where the damage is.

**The first version was wrong.** It dropped every triggered document whole, as the plan said. That removed 826 chunks, of which **499 contained no Preeti at all**. One was an OPMCM progress report (`Report_hprat6w.pdf`) whose only defect was a Preeti title page (it should read प्रधानमन्त्री तथा मन्त्रिपरिषद्को कार्यालय / प्रगति प्रतिवेदन); **181 clean chunks** went with it, plus the clean halves of two mofa Standing Lists. "Don't leave a Preeti run's clean-looking neighbours behind" is true for a dense document and was over-applied to sparse ones. After the density split: **413 chunks dropped, only 75 of them clean, all from genuinely dense documents.** "Drop the document" and "drop the bad chunks" is a real design choice with a measurable cost.

### How the threshold was chosen
Sorted Preeti-line shares of the triggered documents:

```
.004 .014 .015 .046 .058 .096 .145 .146 .149 .156   |   .244 .261 .322 .408 .447 .520 .805
```

There is an empty gap between 0.156 and 0.244, so any cut inside it gives the same answer today. **The gap, not the value, is the evidence.** A round number like 0.20 would be a guess; a cut sitting in a stretch with no documents shows the data separates into two groups. But it is evidence about *today's* corpus only, and the constants say "fitted to one snapshot" in the code. A future crawl could land a document at 0.18.

Two more points that apply beyond this step:
- **Changing the cost of being wrong changes what threshold you can afford.** The first attempt used a 12-line minimum. Once sparse documents lose only a few chunks, a false positive is cheap, so the minimum could drop to 10, which caught the `ssf second-quaterly-report-2077` document the earlier version missed.
- **A threshold is not independent of its neighbours.** The gap that holds at 12 lines is not the gap that holds at 10. Re-check one when you change the other.

### Constraints, each from a measurement
- **Non-OCR only.** 15 OCR documents / 60 chunks are `detect_preeti` false positives (English passport and name tables, Tesseract noise firing on `; [ ] |`). An unrestricted rule would destroy real content. Verified: 0 `is_ocr=True` chunks are dropped.
- **A minimum line count**, because lone false-positive lines exist: an unrendered `{{ member.name }}` template, a price table, a docx quotation.
- **No review escape hatch**, as above.

## Results
Kept chunks 31,307 -> **30,894** (-413); kept documents 8,502 -> 8,495; 17 documents affected. All 7 genuine tier-A documents are dropped whole, including `ऐन र नियमावली` (mowcsc, share 0.805, 149 chunks of acts and regulations). The planner independently checked **0 residual Preeti chunks inside any triggered document**. Suite: 1679 passed, 1 skipped, 0 failed; `ruff check` clean; review APPROVED with no must-fix items.

## Costs and limits (not softened)
- **This removes content; it does not fix it.** `ऐन र नियमावली` is real law a citizen might need, and it is now quarantined, not repaired. 017d owns recovery.
- **The floor is not a guarantee.** 19 Preeti-flagged chunks across 14 documents remain in the kept set, below the 10-line trigger (`Service price rate new.pdf` 5, `Security_Council_Committee.pdf` 2, three sealed-quotation `.docx` files). 017c-1 named most as per-line false positives, which is why the minimum exists, but they are unverified. CLAUDE.md's rule is enforced **approximately, not absolutely**.
- **The rule's name over-claims for four dropped documents.** `Sanction_List(2).pdf`, `Sanction_List760506`, `school-notice-2080-10-03` and `1712154002_82.PDF` are not Preeti. The first is an English UN sanctions list whose columns interleaved during extraction, so the detector fired on Latin plus dense punctuation (`L P i R st o e J d E C on T : A 26 .k`). The text is unusable either way, so dropping is harmless and the code documents it rather than special-casing. "Unusable" rests on a few sample lines per document.
- **A judgement call the developer can overrule:** one chunk from each of the two moha `/directory` pages was dropped after being read in full (template debris, a designation list, the site footer). The other 13 chunks of each page stay.
- A Preeti line under 20 non-space characters is never judged, so it can sit inside a kept chunk of a sparse triggered document. That is the designed trade-off of `MIN_LINE_CHARS`.

## Alternatives we didn't choose
- **Drop every triggered document whole** (the first version): 499 innocent chunks lost.
- **Reuse the whole-document `detect_preeti` gate:** it is the thing that failed.
- **Convert instead of drop:** 017c-1 measured that conversion leaves visible damage; that is 017d.
- **Apply to OCR chunks too:** destroys real English tables.

## Try it yourself
From the repo root (the `select(chunks)` call with no `verdicts` argument already reads `rag/damaged_reviewed.toml`):

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -c "from pathlib import Path; from rag.embed_run import load_chunks; from rag.selection import select, kept_chunks, RULE_RAW_PREETI; dec = select(load_chunks(Path('data/processed'))); print(len(kept_chunks(dec)), 'kept'); print(sum(1 for d in dec if not d.kept and d.rule == RULE_RAW_PREETI), 'raw_preeti drops')"
python -m pytest tests/test_selection.py -q
```

Expect `30894 kept` and `413 raw_preeti drops` (this needs the crawled data under `data/processed`; the drive-failure recovery means your local copy may differ until it is re-crawled).

## Problems we hit
The over-reach above: the first version passed its tests and hit its planned count, and was only caught by checking how many dropped chunks actually contained a Preeti line. Counts matching a plan do not prove the rule removes the right things (the same lesson as 017a's long-vowel spelling).

## What's next
**017d** tries real recovery of the quarantined documents (re-OCR). Reloading the index with this selection, and re-running the eval, remain the developer's call.

## Check your understanding
1. Why is `if detect_preeti(line):` a bug, and what should it be?
2. Why does the rule drop a dense document whole but only some chunks of a sparse one?
3. What does the empty gap between 0.156 and 0.244 prove, and what does it not prove?

<details>
<summary>Answers</summary>

1. It returns a dict, and a non-empty dict is always truthy, so every line matches. Read `detect_preeti(line)["is_preeti"]`.
2. In a dense document the whole text layer is Preeti, so clean-looking chunks are not trustworthy. In a sparse one the Preeti is a delimited run (such as a title page) and the other chunks are verifiably clean; dropping them cost 499 good chunks in the first version.
3. It shows the current corpus separates into two groups, so any cut inside it gives the same result today, which is stronger than a round-number guess. It does not show a future document cannot land inside the gap, and it only holds for the 10-line minimum used.

**Reviewer's teaching point:** decide at the level where the evidence is reliable, then remove at the level where the damage actually is. When you tune a threshold on one dataset, record the measurements as well as the number, so a later reader can see what was measured and what was only a guess.
</details>
