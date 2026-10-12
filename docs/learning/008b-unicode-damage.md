# 008b – Detecting Devanagari that is valid but wrong

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We wrote a **detector** for text that extracts from a PDF as real Devanagari characters that are the *wrong* characters. It reports evidence and a severity for each document's text layer, and it deliberately **never repairs** anything. The pure logic is in `processing/unicode_damage.py`, and a CLI in `processing/unicode_damage_run.py` writes one sidecar file per run. 42 tests live in `tests/test_unicode_damage.py`; the full suite is 416 passed, 1 skipped.

## Why we did it
008a fixed text that looked broken (Preeti). 007b showed a worse case: a citizen charter whose text is plausible Nepali with wrong letters, `नागररक` for नागरिक and `नपे ाल` for नेपाल. Every automated check passes on that text, so a RAG system would quote it confidently. Before writing any repair we needed to know how much of the corpus is like this. The answer, below, is bad news for the passport legal corpus.

## New concepts

**Two kinds of corruption, and only one is recoverable.** Measured against words we know are correct:

| Extracted | Should be | Kind | What happened |
|---|---|---|---|
| नपे ाल | नेपाल | ORDERING | same characters, wrong order |
| ननयमावली | नियमावली | SUBSTITUTION | ि → न |
| नागररक | नागरिक | SUBSTITUTION | ि → र |
| पहहलो | पहिलो | SUBSTITUTION | ि → ह |
| अधधकारी | अधिकारी | SUBSTITUTION | ि → ध |
| सेिाहरू | सेवाहरू | SUBSTITUTION | व → ि (the opposite swap) |
| कायवयिधध | कार्यविधि | SUBSTITUTION | र् lost, ि → ध |

- **Reordering** is the right characters in the wrong sequence. The information is still in the text, so in principle it can be put back. Only 1 of these 7 cases is this kind.
- **Substitution** is a wrong character in place of the right one. The information is gone.

The key point: **`ननयमावली` is a perfectly valid Devanagari string.** Nothing in the text tells it apart from a document that genuinely says ननयमावली. Recovering नियमावली would require guessing, and a guess about a passport rule is how a citizen makes a wasted trip to an office. So this step *detects*, and step 009 *repairs* by going back to the source: render the PDF page to an image and OCR it. Contrast 008a, where the damage was visible to a human at a glance. Here it is invisible to every automated check, which makes it more dangerous, not less.

**A ratio as a corruption statistic.** The vowel signs ि (U+093F, short i) and े (U+0947, e) are both common in Nepali, so in healthy text their counts are comparable. The ratio is count(ि) ÷ count(े). If something destroys ि specifically, the ratio collapses. Measured on our corpus, damaged documents sit at 0.08 to 0.42, and the three clean PDFs at 1.0 to 2.28: roughly an order of magnitude apart. A ratio is more robust than a raw count of ि, because it does not depend on how long the document is.

**Three signals of different strength, combined into one verdict.**
- `i_matra` ratio: a bulk statistic. It catches severe damage, and it **provably misses partial damage**. Charter 2083 scores a healthy 1.07 and still reads नागररक 25 times.
- `known_bad_forms`: a lexicon of 8 corruption forms observed in our own corpus. Precise, but it only knows what it has already seen.
- `doubled_consonants_per_1000`: counts a consonant repeated with no halant between (the "नन" in ननयमावली). It measures 12 to 30 in **both** healthy and damaged documents, so it does not separate them. It is reported as evidence and never decides anything. Reporting a measured-and-rejected signal is good practice: the next person can see it was tried and did not help.

**A sidecar file keyed by content hash.** The verdict is written to `data/processed/<domain>/<run>/quality/unicode_damage.json`, with one entry per `body_sha256`, instead of a new field inside 007b's records. Re-running extraction rewrites those records and would silently wipe an added field. The sidecar survives, and it joins on `body_sha256`, the content hash CLAUDE.md already requires on every document and chunk.

**Idempotent writes.** Running the same command twice must produce the same bytes. We get this by sorting keys, using no timestamps, and writing to a temp file then calling `os.replace` (an atomic swap, first met in 007b). Verified: the sidecar's SHA-256 is unchanged across three runs. This is worth the effort, because a pipeline that changes its output on every run makes it impossible to tell whether a real change happened.

## How it works
- `processing/unicode_damage.py` → `detect_unicode_damage(text)`: normalises to NFC, runs the three signals, and returns `{severity, reasons, evidence}`. It never returns text.
- `processing/unicode_damage.py` → `i_matra_evidence()`, `known_bad_forms_found()`, `doubled_consonant_rate()`: one function per signal, so each can be tested alone.
- `processing/unicode_damage.py` → the severity ladder:
  - `severe`: ratio below 0.6 **and** at least 15 े. Needs OCR.
  - `partial`: some evidence, but not enough for `severe`.
  - `insufficient_text`: fewer than 500 Devanagari characters and no lexicon hit.
  - `clean`: no signal fired. This means "no evidence found", not "verified clean".
- `processing/unicode_damage_run.py` → `run()`: reads `text/index_documents.jsonl` (007b's document index, so 007a's HTML records are skipped), runs the detector on each record, and writes the sidecar with `write_index` from `processing/extract_run.py`. `record_text()` joins the PDF pages. It does not scan `tables`, because 007b already put the table cells into the text.
- `processing/unicode_damage_run.py` → `report()`: prints the table and the closing note.

## Alternatives we didn't choose
- **A `{wrong: intended}` dict as the lexicon.** This was the first draft. It is a ready-made repair table: a later step could `str.replace` with it and produce exactly the guessing this step refuses. The intended spellings now live in comments, and the lexicon is a `tuple`. The principle: a structure that cannot be misused beats a convention that says "do not misuse it".
- **Lexicon entries from outside the corpus.** Rejected. Each of the 8 forms was observed in our own crawl and is commented with the document it came from. None is a real Nepali word, and a reviewer checked that none can be produced by a word or line break. This is the same rule as CLAUDE.md: never invent government facts.
- **Writing the verdict into 007b's records.** Rejected for the sidecar reason above.
- **Flagging on the lexicon alone, or on the ratio alone.** Neither is enough. The ratio misses partial damage; the lexicon misses unseen damage. Together they cover more, and a disagreement between them is itself information.

## Try it yourself
`PYTHONUTF8` makes Python print Nepali correctly in PowerShell (see [008a](008a-preeti-conversion.md)).

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python -m pytest tests/test_unicode_damage.py

.venv\Scripts\python -m processing.unicode_damage_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z

$env:PYTHONUTF8 = "1"
.venv\Scripts\python -c "from processing.unicode_damage import detect_unicode_damage as d; print(d('नागररक बडापत्र')['severity']); print(d('नागरिक बडापत्र')['severity'])"
```

Expect the pytest run to pass. The CLI prints one row per document and a summary of `3 clean, 5 insufficient_text, 4 partial, 5 severe`, then the note "no flag means 'no evidence found', NOT 'verified clean'". The one-liner prints `partial` for the damaged phrase and `insufficient_text` for the correct one. Look closely at that last result: the correct spelling is **not** `clean`, because a three-word string is too short for any verdict.

## The corpus result
Of the 17 kept documents: 3 clean, 5 with no text layer at all (`insufficient_text`), 4 `partial`, and 5 `severe`. **9 of the 12 documents with usable text are damaged: 75%.**

The only 3 clean documents are peripheral information sheets: *Important information on ePassports*, *Documents required for Official, service and Diplomatic Passports*, and सङ्गठनात्मक चित्रपट. **Not one Act, Rule, Procedure or citizen charter is clean.** राहदानी ऐन २०७६ is a scan with no text layer. नियमावली २०७७, २०७७-१ and २०८१ are `severe`. Both citizen charters and कार्यविधि २०७८ are `partial`.

What this means: the passport legal corpus cannot be used to answer questions until OCR repairs it. Step 009 is a **blocker**, not a nice-to-have.

## Problems we hit
**Correction 1: the glyph-ordering hypothesis was wrong.** 008a suggested that the wrong-Unicode problem might be mostly *ordering* (pdfplumber emits glyphs in drawing order), so a reorder pass might fix more than a per-font remap. We measured it: ordering explains exactly 1 of the 7 cases. A hypothesis that explains one vivid example is not thereby the general cause. Checking cost one short script.

**Correction 2: the "5 healthy documents" premise was wrong.** The brief for this step assumed 5 healthy documents, judged by the ratio alone. Only 3 are. Two citizen charters (ratio 1.07) and कार्यविधि २०७८ (1.13) look healthy by the ratio and are damaged: नागररक appears 46 times in कार्यविधि. The lexicon caught them, not the ratio. Lesson: when one signal passes and another fails, the failing one is the information.

**A missing-data path that could have been unsafe.** A document with 500+ Devanagari characters and **no** े at all originally fell through to `clean`, because the ratio was undefined. Real Nepali prose does not look like that, so the absence is itself evidence. It now yields `partial` with its own reason, `no_e_matra_to_compare`.

**Honest limits, not polished away:**
- The ratio misses partial damage (charter 2083, above).
- The lexicon only knows the 8 forms it has seen. New documents may be damaged in new ways.
- Thresholds were calibrated on **Nepali only**. Hindi, Maithili and Bhojpuri have a different ि/े balance, and Phase 2 brings Madhesh province. This is unmeasured.
- A long list of proper nouns might score under 0.6 while being perfectly fine. We have not tested that shape.
- A reviewer ran the detector over about 120 healthy HTML records as an independent check: 0 lexicon hits, 0 ratio fires, ratios 1.35 to 2.4. That is reassuring, but it is not proof.
- `severe` means "needs OCR verification", not "discard". A false positive costs one OCR pass. A false negative costs a citizen a wrong answer, so the thresholds lean towards flagging.

## What's next
**008c**: route the no-text-layer scans to OCR. **009**: OCR, which the corpus result above now argues should move ahead of 010 (dedup) and 011 (more spiders).

**The consumer contract the next steps must honour.** The verdict describes the *text layer* of a `body_sha256`, not the document. Today both `severe` and `partial` mean "do not chunk this text layer". Once 009 produces OCR text for the same hash, the chunker must prefer the repaired record. Otherwise a fixed document stays quarantined forever.

## Check your understanding
1. Why can't a repair step fix `ननयमावली` by looking at the text alone?
2. Why does a correct three-word string return `insufficient_text` instead of `clean`, and why does that matter?
3. Why is `KNOWN_BAD_FORMS` a tuple, not a dict, when the dict would look more useful?

<details>
<summary>Answers</summary>

1. `ननयमावली` is valid Devanagari, and the information that would tell नियमावली apart is not in the text. Any repair would be a guess, and a guess about a legal rule can send a citizen to the wrong office.
2. The detector has no basis for a verdict on so little text, so it refuses to claim `clean`. Treating "too short to judge" as "clean" would be the unsafe default.
3. A dict of `{wrong: intended}` is a ready-made repair table. A later step could `str.replace` with it and produce guessed text. A tuple of wrong forms can detect but cannot repair.
</details>
