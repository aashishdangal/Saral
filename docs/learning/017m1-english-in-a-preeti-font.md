# 017m-1 – English typed in a Preeti font (a read-only audit)

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We built a detector for a rare kind of damage and measured it, without changing anything in the index. Some pages had ENGLISH words typed while a Preeti font was active; later the text was converted to Unicode, so the Latin keystrokes turned into Devanagari. Examples: "एभचकयलब" is "Personal", "द्यगकष्लभकक" is "Business", "धधध।ष्चम।नयख।लउ" is "www.ird.gov.np", "एचष्लत इगत" is "Print Out", "एब्ल्" is "PAN". The audit found 17 certain cases, 16 of them on one page. Suite: 2126 passed, 3 skipped (plus a known flaky test that passes alone). Review: APPROVE.

## Why we did it
In [017k-2](017k2-promoting-answer-v2.md) a citizen-facing answer contained the garbled word "इग्नट" (it should be "Print Out"). It came from IRD FAQ chunk 246. Before fixing, we needed to know how big the problem is. This is not the raw-Preeti problem from [017c-1](017c1-raw-preeti-audit.md) (that text is still ASCII like `gfd`, caught by its rule 4). Here the text is already valid-looking Devanagari, and it slips past rule 3 because the documents are large and mostly clean. For how the Preeti table works, see [008a](008a-preeti-conversion.md).

## New concepts
- **Inverse mapping:** run a conversion backwards. Preeti maps keystrokes to Devanagari glyphs, so we map glyphs back to keystrokes and hope to see English.
- **Ambiguous (lossy) inverse:** several keys draw the same glyph, so one Devanagari token has many possible originals. We cannot just look it up. We ENUMERATE every parse (bounded: at most 64 partial parses per position, 256 final, sorted before truncation so two runs give the same result).
- **Vocabulary as the filter:** a parse is kept only if it is a real English word. We build the vocabulary from the corpus's own Latin-script text. Without filters, junk becomes "vocabulary": raw-Preeti junk like `gfd` (which means नाम) got in, and flagged chunks jumped to 8,623. So we added frequency, document-spread, vowel and length filters.
- **Precision vs recall:** precision = of the chunks we flag, how many are truly damaged. Recall = of all damaged chunks, how many we flag. For a rare defect, a loose detector drowns the few true hits in false ones.
- **Why an audit stays read-only:** until precision is proven, a detector must not edit text. A wrong "repair" would silently rewrite correct Nepali.

## How it works
- `processing/legacy_english.py`: inverts 008a's table, enumerates parses of a token, keeps those found in the vocabulary (or a domain like www.ird.gov.np). It also handles extras seen in chunk 246: ष्->i, द्य->B, a stray Latin `m` passing through, and a drifted ि.
- `scripts/legacy_english_audit.py`: runs over the 29,786 KEPT chunks (the same selection the index uses) and writes only to a scratch folder.
- `tests/test_legacy_english.py`: 9 offline tests: the chunk-246 fragments, Nepali words that must NOT flag, a round trip through the real converter, and one pinned collision (बचत -> "art").

## Results
| Minimum word length | Chunks flagged | Hand check |
|---|---|---|
| 3 | ~2,544 | 40 sampled: ~1 true, 39 false (~2.5% precision) |
| 5 | 17 | all 17 true damage |

Short Nepali words land on corpus junk by chance: बचत -> art, तलब -> tna, गलत -> unt, बिल -> lan. At length 5 the hits are real: 16 on `ird.gov.np/faq/` and 1 on mofa ("Schengen"), with words like personal, business, permanent, account, submission, portal, print, reactivate.

Recall at length 5 is only about half on the IRD FAQ page: a separate check found the 3-letter junk "एब्ल्" (PAN) in 31 of that page's 272 kept chunks, which length 5 cannot see. So the damage is real, small, and concentrated on one page. Retrieval reaches it in eval/smoke through chunk 246 (q06, the source of "इग्नट") and chunk 209 (q52).

## Alternatives we didn't choose
The fix is the next step (017m-2). Options put to the developer, decision pending:
- **A (planner's recommendation):** a reviewed table of exact junk tokens -> English, applied in processing; raw data untouched; changed chunks re-embedded.
- **B:** drop damaged chunks. Loses real PAN procedure content.
- **C:** automatic repair using the detector. Unsafe, since at length 3 it would rewrite correct Nepali.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_legacy_english.py
```
Expect 9 passed.

## Problems we hit
The first vocabulary was too trusting: raw-Preeti junk counted as words, giving 8,623 flagged chunks. A vowel filter fixed that. The reviewer's teaching point: inverting a lossy mapping gives a set of possible originals; the vocabulary is the real filter, so its strictness decides precision. Measure before trusting a flag.

## What's next
017m-2: apply the chosen fix, re-embed changed chunks, and re-check q06. Fixing this is still a gate before deploy 023.

## Check your understanding
1. Why can't we invert the Preeti table with a simple lookup?
2. Going from min length 3 to 5 cut flags from ~2,544 to 17. What did we gain and what did we lose?
3. Why does the audit write nothing to the index?

<details>
<summary>Answers</summary>

1. Several keys draw the same glyph, so one Devanagari token has many possible English originals; we must enumerate them and filter.
2. Gained precision (17 of 17 true vs ~2.5%); lost recall (about half of the IRD FAQ damage, such as 3-letter "PAN" junk, is missed).
3. Precision was not proven at short lengths; an automatic edit could corrupt correct Nepali words like बचत.
</details>
