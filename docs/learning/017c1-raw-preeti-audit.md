# 017c-1 – The raw-Preeti audit: why gibberish got past the detector

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Diagnosis only, committed straight to `main`

> **Scope, up front:** this step changed **no code**. `git status` is clean. It produced a measurement and a diagnosis. The job of this note is to explain what was learned, not what was built.

## What we did
We audited the current index (31,307 kept chunks out of 49,392, across 8,502 documents) for text that is still **raw Preeti**, meaning Latin-looking gibberish like `cfjZos ;dGjo ug]{,` where the reader should see आवश्यक समन्वय गर्ने. We found out how many documents are affected, why the project's existing detector missed them, and why simply "running the converter" is not a safe fix. Scratch scripts did the work; the findings are below.

## Why we did it
CLAUDE.md says: "Never send unconverted Preeti text to embeddings." Step 016a-2 will start feeding retrieved chunks to Gemini. A gibberish chunk in the index would then be quoted to a citizen, with a citation and a crawl date, which makes it look trustworthy. So these chunks had to be understood before 016a-2. Pipeline position: crawl -> process -> **what reaches the index** -> embed -> retrieve -> answer.

## New concepts
- **Preeti is a font encoding, not a character encoding.** A normal character encoding (Unicode) says "this number means the letter आ". Preeti is a *font*: the file stores plain Latin bytes such as `cfjZos`, and the font's glyph table draws them as आवश्यक on screen. Copy the text out of the PDF and you get the Latin letters, because the Devanagari only ever existed in the font's shapes. This is why conversion is *legitimate and deterministic*: it is a lookup table, a mapping, not a repair. Compare [017a](017a-corpus-cleanup.md) and [017a-2](017a2-damage-verdicts.md): `processing/unicode_damage.py` refuses to guess at matra loss, because there the information is truly gone. In Preeti, nothing is lost; it is only encoded differently.
- **Why a detector needs gates.** If the detector wrongly decides real Devanagari is Preeti and converts it, it *destroys* good text. So `detect_preeti` in `processing/legacy_text.py` must **fail safe**: it only says "yes" when several independent tests agree. Each test is a *gate*. The two that matter here:
  - `_MIN_LATIN_SHARE = 0.9`: at least 90% of letters must be Latin (real Preeti text has almost no Devanagari).
  - `_MAX_STOPWORD_SHARE = 0.10`: at most 10% of words may be common English words (`the`, `of`, `to`), because genuine English also looks Latin and must not be "converted".
- **Tier.** Our word for a category of finding. One total number would have hidden that the 336 hits are really three different things.
- **False positive / blind spot.** The detector says yes when it should say no (false positive), or says no when it should say yes (blind spot).

## What we found
Source: `data/processed/*/*/chunks/chunks.jsonl`, loaded with `rag.embed_run.load_chunks`, filtered with `rag.selection.select()` / `kept_chunks()`. The local Postgres database was cross-checked read-only and matches exactly.

Running `detect_preeti` at its default gate **per chunk** flags **336 chunks in 25 documents**. They split three ways, and the split is the main lesson:

| Tier | Docs | Chunks | What it actually is |
|---|---|---|---|
| A. Genuine raw Preeti, not OCR | 7 | 272 | The real problem |
| B. Non-OCR Latin junk, not Preeti | 3 | 4 | Devanagari scans whose PDF text layer holds garbage like `qrqqffi f` |
| C. OCR-layer false positives (`is_ocr=True`) | 15 | 60 | Tesseract noise and English passport/name tables; the detector fires on `; [ ] \|` |

A **tier D** is invisible to the per-chunk detector: 4 more documents (mofa Standing-List x2, opmcm `Report_hprat6w`, ssf quarterly 2077, about 25 chunks) hold real Preeti *lines* inside chunks that fail the chunk-level gate. Overall genuine footprint: **about 11 documents / 313 chunks**.

### Why each one escaped: two causes, not one
The hypothesis in `docs/PROGRESS.md` was that the gates work on the whole document, so a Preeti *run* inside a mostly-Unicode document never gets converted. That was **half right**.

- **Cause 1: mixed-script document (8 of the 11).** The Unicode share drags the Latin share under 0.9. The extreme cases are the mofa Standing-Lists at Latin share **0.019**: 98% Unicode, with 22 Preeti lines hidden among about 1,000. The worst single case is mowcsc **`ऐन र नियमावली`** (acts and regulations), 134 of 149 chunks at Latin share 0.816; every gate except Latin share passes.
- **Cause 2: the English/stopword veto (3 of the 11).** Two of these have Latin share **1.000** and **0.9991**, so the mixed-script story cannot apply. The biodiversity policy (opmcm `11`) fails by only **0.0014**. Its text is pure Preeti, so the "English stopwords" are accidents: the tokeniser (`[a-z]+`) slices Preeti gibberish into fragments like `to`, `in`, `of`. `detect_preeti`'s own docstring already admits this blind spot.
- **The per-line path never ran.** `_SHARE_PER_LINE = 0.01` is a gentler test applied line by line, which would have caught these. But it only runs after the whole document is already confirmed as Preeti, so for all 11 it was never reached.
- **Nothing downstream caught it.** All 11 were routed `usable` by step 008c with reason `no_evidence_of_a_problem`, so the raw text layer went straight to the chunker.

### Why conversion is not the quick fix
Measured, not assumed. Step 008d already produced **244 Preeti sidecars** (converted copies). Only **4 are `safe_to_chunk`**; 238 carry misplaced-matra words and all 244 carry illegal signs. That is exactly why the audit never found *those* in the index: the project already quarantines them. Two conversion trials on the 11 documents both left visible damage (mowcsc: 62 damaged words and 203 illegal signs), giving readable-but-wrong Devanagari such as `उBम` for उद्यम, `एेन` for ऐन, `व्यिQफमा`. Causes: unmapped special keys (`B Ë Q ¶ ª`) and damage from the order the PDF extractor emitted characters.

**The repo can already convert Preeti. What it cannot do is convert it well enough to pass its own quarantine bar.**

## Two PROGRESS claims that did not survive
1. **"17 documents / 306 chunks"** (also "16 / 354" and "855 kept chunks") **could not be reproduced.** We tried eight `min_share` values and four chunk universes; the closest was 17 docs / 305 chunks under one non-default setting, which is not trustworthy as the original method. The one part that reproduced was `ऐन र नियमावली` at 134 of 149. **Lesson: an audit figure recorded without its method is not a measurement, it is a memory.**
2. **"7 have OCR chunks beside the broken record" is false.** No genuine Preeti document has an OCR sidecar for its own body hash, and no document mixes OCR and non-OCR chunks (`is_ocr` is uniform per document). The real duplicate problem is different: the nepalpolice `jawan-final-2079-11-18.pdf` is published at **four URLs** (two OCR copies, one clean text copy, one raw-Preeti copy), all indexed. That "10" appeared in both framings is coincidence, not the same documents.

## Alternatives we didn't choose
- **Fix the detector first, in this step.** Rejected: we did not yet understand the failure, and a fix before diagnosis would have chased a figure that turned out to be unreproducible.
- **Convert everything and re-embed.** Rejected by the numbers above: the output is readable but wrong, and wrong Devanagari quoted as law is worse than a missing chunk.
- **Trust the recorded figure.** Rejected: we re-measured.

## Try it yourself
The scratch scripts live **outside the repo** in `E:\Projects\_scratch_017c\` (`scan.py`, `diagnose.py`, `convert_trial.py`, `lines.py`), deliberately not in `scripts/`, because they are one-off audit code. `scan.py` is the working version of the count. The same idea in a few lines, run from the repo root with the venv active (this version is checked, and reproduces the numbers above exactly):

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python E:\Projects\_scratch_017c\scan.py
```

```python
from collections import defaultdict
from pathlib import Path
from rag.embed_run import load_chunks
from rag.selection import select, kept_chunks
from processing.legacy_text import detect_preeti

# select() with no verdicts argument already reads rag/damaged_reviewed.toml,
# which is why this is 31,307 and not 017a's 31,397.
kept = kept_chunks(select(load_chunks(Path("data/processed"))))
print(len(kept), "kept chunks")

ocr, non_ocr = defaultdict(int), defaultdict(int)
for c in kept:
    # detect_preeti returns a DICT. A dict is always truthy, so read the flag,
    # or you will count every chunk in the corpus instead of 336.
    if detect_preeti(c["text"])["is_preeti"]:
        (ocr if c["is_ocr"] else non_ocr)[c["source_url"]] += 1

for label, d in (("is_ocr=True ", ocr), ("is_ocr=False", non_ocr)):
    print(f"{label}: {len(d)} documents / {sum(d.values())} chunks")
```
Expected, and what it prints:

```
31307 kept chunks
is_ocr=True : 15 documents / 60 chunks
is_ocr=False: 10 documents / 276 chunks
```

That is 336 chunks over 25 documents in total. The `is_ocr` split is the point: the 15 OCR documents are tier C false positives, and the 10 non-OCR ones are tier A's 7 genuine Preeti documents plus tier B's 3 of Latin junk.

## Problems we hit
- The recorded 17/306 figure would not reproduce (above).
- The twin-URL search used decoded filename stems and is noisy; only the `jawan-final` result is trusted.

## What's next
**017c-2** will most likely ship a **safety floor**: a document-level rule in `rag/selection.py` that refuses to embed detector-confirmed raw Preeti, restricted to `is_ocr=False` so the 15 tier-C false positives (English passport tables, OCR noise) are not dropped. Real recovery is left to 017d's re-OCR pass (see [017a-2](017a2-damage-verdicts.md) for `reocr`). **Cost, stated honestly:** this removes content rather than fixing it, and `ऐन र नियमावली` is real law a citizen might need. This is a recommendation; the developer has not yet confirmed it.

## What is NOT established
- The original 17/306 and 16/354 methods remain unknown.
- Tier D (4 documents, about 25 chunks) rests on 4 sample lines each plus line counts, not a full read.
- "Readable but flawed" for converted text comes from skimming samples.
- The twin-URL search is noisy; only `jawan-final` is trusted.

## Check your understanding
1. Why is converting Preeti legitimate when repairing matra loss (017a) is not?
2. `ऐन र नियमावली` is almost entirely Preeti, yet was not detected. Which gate failed, and why does a document-level gate hide a Preeti run in a mixed document?
3. Why is "17 documents / 306 chunks" not a usable fact?

<details>
<summary>Answers</summary>

1. Preeti is a font encoding: the information is all there and a lookup table recovers it deterministically. Matra loss destroys information, so any repair would be a guess.
2. Latin share (0.816, under the 0.9 gate). The Unicode part of the document dilutes the Latin share, and the gentler per-line test only runs after the document is already confirmed as Preeti.
3. It was recorded without the method that produced it, and eight settings and four chunk universes could not reproduce it. Without the method it cannot be checked or repeated.
</details>
