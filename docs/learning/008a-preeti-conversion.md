# 008a – Detecting and converting Preeti text

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We wrote a detector and a converter for text in the legacy **Preeti** font, as pure functions: text goes in, a dict comes out. There is no CLI and nothing reads or writes `data/` yet. The mapping table lives in `processing/preeti_map.py` and the logic in `processing/legacy_text.py`. 30 new tests in `tests/test_legacy_text.py`; the full suite is 374 passed, 1 skipped. This is 008a, the "genuine Preeti" third of the plan laid out in [007b](007b-document-extraction.md).

## Why we did it
007b found that the one genuinely-Preeti PDF (the Passport Directives, first amendment, 2071) extracts as `/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!`. A RAG system cannot embed or quote that. We need the real Nepali before chunking and embedding, and CLAUDE.md is explicit: never send unconverted Preeti to embeddings. The harder half of the job was not converting, it was **knowing when not to convert**.

## New concepts

- **Preeti is a font, not an encoding.** The PDF stores ordinary ASCII letters. The font's glyphs happen to be drawn as Devanagari, so the key `g` shows as न. To a computer, `/fxbfgL` *is* the letters `/fxbfgL`; only the font made it look like राहदानी. No Unicode trick can fix this, because nothing is wrong at the Unicode level. All we can do is apply the keyboard mapping ourselves.
- **Visual order vs logical order.** Preeti stores characters in the order they are *drawn*. Unicode stores them in the order they are *pronounced*. Two keys break the order:
  - `l` draws the vowel sign ि **before** its consonant, but Unicode puts ि **after** it.
  - `{` draws a **reph** (र्, the little hook meaning "r" before a consonant) **after** the syllable, but Unicode puts it **before** the consonant cluster.
- **Worked example: `lgb]{lzsf` becomes निर्देशिका.** Map each key: `l`=ि(sign), `g`=न, `b`=द, `]`=े, `{`=reph, `l`=ि(sign), `z`=श, `s`=क, `f`=ा. Now fix the order. The first ि belongs after the consonant that follows it, so `ि न` becomes `नि`. The second ि likewise turns `ि श` into `शि`. The reph came after `दे`, so it moves in front: `दे र्` becomes `र्दे`. Result: नि + र्दे + शिका = निर्देशिका. One word, both rules.
- **Greedy longest-sequence lookup.** Some meanings need several keys. `f]` is the single sign ो, not ा followed by े; `km` is one letter फ, not प followed by m. So at each position we try 3-key sequences, then 2-key, then a single key. Likewise `O{` (ई) must be tried before `{`, or ई would become इ plus a stray reph.
- **Sentinel characters.** If we mapped `l` straight to ि, it would land in the wrong place and we would have lost track of which ि needed moving. So `l` and `{` are first swapped for two **private-use** characters (U+E000 and U+E001, code points Unicode reserves for private purposes and never assigns a meaning). After the whole token is mapped, regexes find each sentinel and reposition it; leftovers are counted, not hidden.
- **NFC normalisation.** The output is passed through `unicodedata.normalize("NFC", ...)` once, the project rule from CLAUDE.md, so the same Nepali word always has the same bytes.

## Ground truth from a different source
The crawled PDF has a `title_hint` scraped from the government site's own page:

- Preeti: `/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!`
- Correct: `राहदानी (पहिलो संशोधन) निर्देशिका, २०७१`

The expected answer came from a *different source* than the code under test. If we had only checked that our output "looks like Nepali", we could never have caught wrong-but-plausible Devanagari. An independent answer key is what made this step verifiable at all, and it is the same idea as the `eval/` set later.

## How it works
- `processing/preeti_map.py`: `CHAR_MAP` (single keys), `SEQUENCE_MAP` (`cf]`, `cf}`, `f]`, `If`=क्ष, `O{`=ई, `km`=फ), and the two sentinels `SHORT_I` and `REPH`. Keys we are not sure about are **deliberately absent** (`1 2 4 Q >` and the backtick).
- `processing/legacy_text.py` → `detect_preeti(text, font_names=None, min_share=...)`: returns `{is_preeti, reasons, signature_share, english_like_share}`. The font name is only a hint; the decision follows the text's shape.
- `processing/legacy_text.py` → `preeti_to_unicode(text, *, font_names=None, assume_preeti=False)`: returns `{text, converted, forced, unmapped, skipped_lines, skipped_tokens, ambiguous_digit_tokens, digit_bearing_tokens}`. The helper `_convert_token` does the lookup and reordering.
- `processing/extract_docs.py` → `strip_subset_prefix(name)`: the old private `_SUBSET_PREFIX_RE` was promoted to a public helper so the new module does not import a private name.

## The story: four review rounds, one defect class
Every round found a smaller instance of the same bug: **invisible wrong Devanagari**, output that looks like Nepali and is wrong, with nothing to flag it.

1. **Round 1, the `km` ligature.** `k` and `m` were mapped separately, giving `दपफा` where the word is दफा. Four real words proved it: `bkmf`→दफा, `pkbkmf`→उपदफा, `kmf/fd`→फाराम, `dflkmssf]`→माफिकको. We also found that `æ` and `Æ` are Preeti's `“` and `”`, because they showed up in the unmapped report. That report was doing its job.
2. **Round 2, the mixed-content hole.** The converter *decided* per document but *converted* per character. English inside a Preeti page was rewritten: `www.dop.gov.np` became `धधध।मयउ।नयख।लउ`, and an email turned to gibberish. Every English letter is in the mapping table, so **none of it appeared in `unmapped`**. Fix: three gates, document then line then token. Emails, `://`, `www.`, domain shapes and digit-heavy tokens are never converted, and the new `skipped_lines` / `skipped_tokens` fields show every declined conversion.
3. **Round 3, the per-line bar measured the wrong thing.** One `|`, `;` or `[` cleared the 1% "signature share" bar, so `Home | About | Contact | Sitemap` became `ज्यफभ ्र ब्दयगत ्र ...`, and `Version 3.0 [draft]` converted with an empty unmapped report. Fix: an English-looking-line veto built on a measured asymmetry. Preeti tokens are poor in the Latin vowels `aeiou` (`gfd` 0.00, `bkmf` 0.00, `lgb]{lzsf` 0.00) because Preeti's own vowel signs are typed as `f l ] '`. English is vowel-rich (`Home` 0.50, `Contact` 0.29). Measuring *both* sides of a discriminator before trusting it is the lesson.
4. **Round 4, a blind spot in the veto.** `str.isalpha()` is False for any token with `-`, `'` or a digit, so hyphen-glued English counted as "not English" and slipped through: `Non-Resident Nepali; Pre-approved Re-issue` converted with an empty report, and `Form-7` is ordinary government English. Fix: split tokens on internal `-` and `'` before the vowel test.

**The planner's own correction.** Widening `ambiguous_digit_tokens` to "any token containing a digit" blew a precise 9-item list up to 72 entries, 63 of them ordinary Preeti words that merely use a digit key (प्रमाणपत्र is typed `k|df0fkq`). A review aid ruined by over-widening is no aid. It was split into a narrow `ambiguous_digit_tokens` (actually checkable: `['5' x8, '/2']`) and a bulk-signal-only `digit_bearing_tokens`.

## Teaching points
- **Mapping every character is not the same as being correct.** Preeti reuses every ASCII key, so "convert only when confident this is Preeti" is a safety guarantee, and it must hold at the *same granularity* as the conversion. Deciding per document while converting per character is what let URLs become Devanagari.
- **`unmapped` can only report keys we chose not to map, never keys we mapped wrongly.** It is a safety net, not a correctness measure.
- **Test a safety gate against what its signal actually measures.** "1% Preeti characters" sounds like "a trace of Preeti", but in English it means "any line with punctuation". Every layer needs *negative* tests from realistic content (nav bars, footers, version strings), not just positive ones.
- **A heuristic needs an explicit model of what it cannot see.** The vowel test only parsed pure-letter tokens, and unparseable ones defaulted to "not English", the unsafe direction. Default the ambiguous case to *suspect*, and keep the blind-spot list next to the threshold (it is in the module docstring).
- **Never guess a mapping.** A visible hole can be found later; invented Devanagari in a quoted law cannot.

## Honest results and limits
On the real 4-page document: 74 lines, 5 skipped (4 bare numerals, probably Word list markers, and 1 genuine short Preeti line); `skipped_tokens` empty; `unmapped` has 7 distinct characters out of 4,505; दफा appears 5 times, फाराम 2, and 8 standalone छ. The busiest line's `english_like_share` is 0.25 against the 0.5 threshold.

Limits, stated plainly:
- The thresholds (0.25 vowel ratio, 0.5 English share, 1% per-line signature, 8-character floor) are tuned on **one** document.
- An English word on an otherwise-Preeti line (`Tel`) is still converted, unflagged.
- Common pure-letter Preeti words (`ljefu`, `ePsf`, `dfly`) can trip the English veto, leaving real Preeti unconverted. That fails safe and shows in `skipped_lines`.
- Genuine Preeti lines under 8 characters are never converted. The bare numerals survive because of that floor, not a deliberate rule, and inconsistently: the same `5` mid-line does become छ. **Flag for 008b.**
- An empty `skipped_lines` does not mean nothing went wrong: a document-level veto signals only through `converted: False`.
- `assume_preeti=True` is **not idempotent** (`-!_` becomes `(१)`, converted again becomes `९१०`). Never apply it to the converter's own output.

## A separate finding: some damage is in the source
While verifying, we found mis-converted words that were not the converter's fault. The stored text contains the token `bx]` (द, ह, े) where the document reads देहाय, and `kbf{` converts correctly alone but appears scrambled mid-page. pdfplumber emits glyphs in **drawing order**, not logical order. This is the same signature as 007b's `नपे ाल`, which suggests the "plausible-but-wrong Unicode" problem is substantially a **glyph-ordering** problem, not only a bad `/ToUnicode` map. It is a lead for 008b.

## Alternatives we didn't choose
- **Map every character, convert the whole document:** simplest, and exactly the bug that turned URLs into Devanagari.
- **Trust the font name:** a font called Preeti can hold real Unicode, and converting that corrupts it. The font only lowers the bar.
- **A dictionary check for English:** better, but needs a word list; deferred. The vowel ratio is a cheap heuristic with documented blind spots.
- **Guess the unconfirmed keys:** rejected on the accuracy rule.

## Try it yourself
`PYTHONUTF8` makes Python print Nepali correctly in PowerShell.

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python -m pytest tests/test_legacy_text.py

$env:PYTHONUTF8 = "1"
.venv\Scripts\python -c "from processing.legacy_text import preeti_to_unicode as p; r = p('/fxbfgL -klxnf] ;+zf]wg_ lgb]{lzsf, @)&!'); print(r['text']); print(r['converted'], r['unmapped'])"
```

Expect `राहदानी (पहिलो संशोधन) निर्देशिका, २०७१`. Then try `p('Home | About | Contact | Sitemap')` and confirm `converted` is `False`, and `p('lgb]{lzsf', assume_preeti=True)['text']` to watch the reordering on one word.

## Problems we hit
The four review rounds above, plus the over-widened digit list. The reviewer's teaching point: a converter that never says "I did not convert this" is more dangerous than one that converts less.

## What's next
**008b**: a per-font remap and the wrong-Unicode repair (`नपे ाल`), now with the glyph-ordering lead and the short-line inconsistency to settle. Then **009**, OCR, which is mandatory because राहदानी ऐन २०७६ is a scan with a junk text layer.

## Check your understanding
1. Why does `lgb]{lzsf` need two different reordering rules to become निर्देशिका?
2. Why did `www.dop.gov.np` become gibberish without appearing in `unmapped`?
3. `unmapped` is empty for a document. Does that prove the conversion is correct?

<details>
<summary>Answers</summary>

1. `l` (ि) is typed before its consonant and must move after it, while `{` (reph) is typed after the syllable and must move before the consonant cluster. Both occur in this one word.
2. Every English letter is a valid Preeti key in the table, so it was "mapped", not "unmapped". The report only lists keys we chose not to map.
3. No. It only shows there are no unmapped keys. Wrongly mapped keys (like the early `k`+`m` split) and English converted as Preeti never appear there.
</details>
