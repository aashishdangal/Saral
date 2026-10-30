# 017m-2 – A reviewed repair table for English typed in a Preeti font

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We fixed the damage found in [017m-1](017m1-english-in-a-preeti-font.md) with a small, human-reviewed table of exact junk tokens and their English originals (`processing/legacy_english_reviewed.toml`). A new module, `processing/legacy_english_repair.py`, applies it during chunking. On the IRD page, 231 replacements and 13 brackets were made; on the mofa page, 3. Local DB: 29,786 -> 29,785 chunks (the FAQ page re-chunked 272 -> 271). Review: APPROVE. 31 new tests.

## Why we did it
The 017m-1 audit showed citizens could be served garbled text such as "इग्नट" (should be "Print Out"). The developer chose option A of three: a reviewed table (B drop the chunks, C automatic repair were rejected, see below).

## New concepts
- **Repairing derived data, never raw:** `data/raw/` is untouched. The repair runs in `processing/`, so we can always reprocess from the original.
- **Scoped, reviewed substitution vs global find-and-replace:** a global rule "replace every `बचत` with `art`" would wreck real Nepali (बचत means savings). Ours only touches known-damaged pages, and only entries a human approved.
- **Evidence levels:** each table entry records how we know the answer. *Decoded* means the inverse table produced it (Application, On, online, Unique). *Inferred from context* means the table lacked the keys, so we read the SAME page's clean English (chunk 94 has the instructions in readable English): Click, Enable, e-PAN, System. Inferred is weaker, and the file says so.
- **Content-addressed cache:** the vector cache is keyed by the hash of the chunk text. So only changed chunks were re-embedded; the rest were cache hits.
- **Idempotent:** running the repair twice gives the same result as once.

## How it works
- Planner ran the detector at min length 3 on just the two damaged pages: 46 candidates. Each was read in context: 36 real damage, 10 ordinary Nepali excluded (बिल, तलब, गलत, बचत, बीच, भएन, कक्ष, बीउ, दिइ, लगत). One was left unrepaired for lack of evidence.
- Judgement calls, recorded in the table's notes: a typo "Personnel" restored as "Personal"; a stray "लयल" before a real "non-Schengen" deleted. Two later approved additions: the spelling variant यलष्लिभ -> online, and the bracket rule.
- **Bracket rule:** Preeti "(" and ")" render as ९ and ०, so "(PAN)" arrived as "९एब्ल् ०". ९/० become brackets only around repaired spans, or when a ९ before a repaired token is closed by a real ")" later in the same sentence. Never next to a digit: "नं ९५९ एब्ल् ०" stays a number (the reviewer's guard).
- `processing/legacy_english_repair.py`: exact whole tokens only; a URL allow-list; undoes short-i drift only where an entry matches; longest match first; a bounded loop (`MAX_PASSES`) that fails loudly if it never settles, and which also makes the result idempotent.
- `processing/chunk_run.py`: applies the repair after `authoritative_texts`, and writes provenance (the table's sha256 and per-entry counts) into `chunks/index.json`.
- `tests/test_legacy_english_repair.py`: 31 offline tests.

## Results
The repaired chunk now reads: "Permanent Account Number र छोटकरीमा PAN भनिन्छ । Personal तथा Business PAN प्राप्त गर्न … www.ird.gov.np … Print Out वा Submission Number लिएर …".

- All 29,513 kept chunks outside the two URLs: byte-identical before and after.
- Detector at length 5: 17 flagged -> 0.
- URL eval: hit@5 31/47 unchanged; MRR 0.509 -> 0.507.

**A real trade-off:** q06 (स्थायी लेखा नम्बर कसरी लिने?) under answer_v2 now ABSTAINS instead of serving "इग्नट". The repaired procedure chunk fell from rank 4 to rank 10. Junk Devanagari had looked "Nepali" to the embedding model, and the repaired passage is half English. This is recorded as a retrieval finding, not tuned here (the reviewer said not to bend the repair to win the rank back). Honest "I'm not sure" beats a garbled answer, even when a score drops.

## Alternatives we didn't choose
- **B, drop the chunks:** loses real PAN procedure content.
- **C, automatic repair from the detector:** unsafe, short Nepali words like बचत decode to "art" and would be corrupted.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_legacy_english_repair.py
```
Expect 31 passed. Then open `processing/legacy_english_reviewed.toml` and read an entry's evidence and notes.

## Problems we hit
- Unrepaired, the validator read ९ as the number 9, hence the bracket rule and its digit guard.
- Carried over: one leftover "९एभचकयलबरि Business०" = "(Personal/ Business)" (Preeti "/" renders as र). One occurrence, outside the table. Language tags were computed before the repair; not material for these pages. The hosted DB still needs the reload.

Reviewer's teaching point: a text repair is safe only when it is scoped, exact and idempotent.

## What's next
Reload the hosted DB with the repaired chunks (before deploy 023), and treat the q06 rank drop as a retrieval-tuning topic for a later step.

## Check your understanding
1. Why is a global find-and-replace of junk tokens unsafe here?
2. Why did re-embedding touch only a few chunks?
3. The repair made q06 abstain. Is that a regression?

<details>
<summary>Answers</summary>

1. Some junk tokens are also real Nepali words (बचत = savings, but also decodes to "art"); only a reviewed, page-scoped table avoids corrupting them.
2. The vector cache is content-addressed: unchanged text has the same hash, so its vector is reused.
3. Not really. The score fell, but the answer is more honest: it no longer shows garbled text. The cause (half-English chunk ranking lower) is logged as a retrieval finding.
</details>
