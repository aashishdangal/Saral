# 017a – Corpus cleanup: removing what cannot answer, and finding no measured gain

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Committed straight to `main` (no issue, no PR)

## What we did
We removed material from the search index that cannot answer a citizen's question, using two rules, both in `rag/selection.py`. (That file only *decides* what gets embedded and uploaded. It deletes nothing from your crawled data.)

1. **A wider `annual_report` skip pattern.** The old pattern leaked 1,935 chunks, 5.3% of the index.
2. **A new document-level "Preeti damage" rule**, built on a new function `mark_initial_counts()` in `processing/unicode_damage.py`.

The index went from 36,644 to 31,397 chunks (-14.3%), and the database from 423.8 to 368.2 MB, across 8,515 documents.

**The honest headline: retrieval did not measurably improve.** hit@5 is 9/20, precision@1 is 5/20, MRR 0.327, identical to before. Like [015b-3](015b3-measuring-fusion.md), this is a step that worked and a hypothesis that did not pay off on the numbers we have.

## Why we did it
[014b](014b-retrieval-baseline.md) predicted "cleaning the corpus may buy more than any ranking change in 015". [015b-3](015b3-measuring-fusion.md) then showed the index violated the project's own skip rules (annual reports, Preeti-damaged text). Pipeline position: crawl -> process -> **embed (what we choose to embed)** -> retrieve -> answer -> website.

The motive that survives the "no gain" result is safety. CLAUDE.md says a wrong answer costs a real person time and money. A garbled fee table, with its digits scrambled, is not a low-scoring result; it is a confident wrong answer built on number soup. Note the limit of what we achieved, though: 90 chunks of damaged service documents are still indexed on purpose, awaiting a human verdict, so this step reduced that risk rather than ending it.

## New concepts
- **Preeti damage.** Many Nepali PDFs store text in a legacy 8-bit font (Preeti). Extract the text naively and you get Latin letters that merely *look* like gibberish (`g]kfn` for `नेपाल`). Sometimes the extraction instead yields real Devanagari code points, but the wrong ones: Preeti bytes read as Unicode. CLAUDE.md's "Nepali text handling" section has the project's rule. Either way the text is meaningless to the embedding model.
- **Combining mark (matra).** In Devanagari, vowel signs like `ि`, `ी`, `ा` are not letters. They attach to the consonant before them (`क` + `ि` = `कि`). **No valid Devanagari word can begin with one**, because there is nothing for it to attach to.
- **Certain vs probable signals.** `unicode_damage.py` already had an i/e ratio check: damaged text tends to over-use certain vowel signs. That is *statistical*; a legitimate word can trip it. A word opening on a matra is *certain*: if you see one, the text is wrong. Certain signals let you set a firm rule rather than a guess.
- **Share vs boolean.** 014b flagged any chunk that *contains at least one* such word and counted 4,426 chunks. But one broken word in 300 (a stray glitch) and one broken word in every five (a corrupted text layer) are not the same object. A boolean erases that. A **share** (bad words divided by Devanagari words) keeps it.
- **Unjudged is not clean.** A document with too few words to measure is left *unjudged*, not scored 0.0. "We did not judge it" and "we judged it clean" are different facts. The same principle ran through 015b-3's coverage section.

## How it works
- `processing/unicode_damage.py` -> `mark_initial_counts(text)`: returns `(Devanagari words, how many open on a mark)`. A "word" is a whitespace-separated token. (Splitting on punctuation would count `(ि...` as a matra-initial word and inflate the count roughly 10%; measured at 6,048 vs 5,509 chunks.)
- `rag/selection.py` -> `document_damage(chunks)`: adds the counts across *all chunks of one document* (keyed by `source_url`) and returns `bad / words`. Documents under `MIN_DAMAGE_WORDS = 50` are left out of the result entirely.
- `DAMAGE_THRESHOLD = 0.10`: at or above this share, the whole document is dropped (rule name `damage`).
- The `annual_report` entry in `SKIP_CLASS_PATTERNS`: now also matches English "progress report" phrasings, `annual[_\-\s]?20\d\d` for filenames, more Nepali phrasings, and `प्रगत[िी]`, which covers both spellings of the vowel (short `ि`, long `ी`).
- `has_service_signal()` + `held_for_review()`: if a damaged document also looks like citizen service content (forms, procedures), it is **held back**, not dropped, and listed for a human to read. That was a developer decision.
- `select()` runs the rules in order and records which rule removed each chunk, so the counts are auditable.

### Why the document, not the chunk
Preeti damage belongs to one PDF's text layer. If page 3 is garbled, pages 4 to 40 of that file almost certainly are too. And our measure only sees word-**initial** corruption, so it **undercounts**: a document measuring 10% is worse than 10%. Its chunks that happen to look clean are therefore not trustworthy either. Judging chunk by chunk would keep the lucky ones.

### Why 50 words and why 10%
One bad word in eight reads as 12.5%, which is noise, so short documents are unjudged (`MIN_DAMAGE_WORDS`). For the cut we measured the distribution of damage share over the kept chunks:

| share | chunks |
|---|---|
| exactly 0 (clean) | 31,496 |
| 0-2% | 764 |
| 2-5% | **412** |
| 5-10% | 1,431 |
| 10-20% | 1,757 |
| 20-40% | 489 |
| above 40% | 52 |

The **trough at 2-5%** is why a cut above it is defensible. A histogram with a dip suggests two populations: light, incidental damage on the left and systematic damage on the right. At 10%: **102 documents / 2,900 chunks dropped**, **13 documents / 90 chunks held for review**.

## The numbers
After the cleanup, on the 20 scored questions: hit@5 **9/20**, precision@1 **5/20**, MRR **0.327**. Recall@5 100% and rank-1 20/20 are unchanged. Single-document questions (those whose top 5 all come from one document) went **2 -> 4, which is worse**.

**8 of the 100 top-5 slots are unjudged**, so these numbers are INCOMPLETE (see 015b-3's coverage section for why that word matters). We left them unjudged deliberately: a cleanup should not also grade itself. And the verdict marks we score against are model-judged, not human-verified.

What do 5,247 removed chunks buy, if hit@5 did not move? Things hit@5 cannot see - but state them narrowly. The 2,900 damaged chunks genuinely cannot be read; the annual-report chunks are low-value rather than provably empty (some carry FAQ appendices, which is exactly how they reached q01's top 5). And the risk of serving garbled text is *reduced, not removed*: 90 chunks across 13 damaged documents are still in the index on purpose, held for review, and some of those are fee and procedure documents. Nothing here measures how often damaged text would have been served as an answer, so that benefit is argued, not demonstrated. The prediction "cleaning may buy more than any ranking change" is **not supported on these 20 questions**. Step 017's 50+ questions will re-measure it.

## Alternatives we didn't choose
- **Chunk-level boolean (014b's flag).** Drops 4,426 chunks, including ones with one stray broken word, and keeps the clean-looking pages of a damaged PDF.
- **Re-converting Preeti to Unicode.** Not rejected forever, but a different, larger step: it would recover content instead of discarding it.
- **Dropping service-looking documents too.** Rejected; we hold them back instead.
- **Title-based skip rules only.** Impossible for a third of the corpus (see below).

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m rag.embed_run --dry-run
.venv\Scripts\python.exe -m pytest tests/test_selection.py -q
```
`--dry-run` embeds and uploads nothing. Expect a per-rule count table (including the `annual_report` class rule and `damage`), the kept total of 31,397 chunks, and the **held-for-review list**: 13 documents / 90 chunks, including an NDRRMA कार्यविधि (21 chunks), customs' निर्देशिका / कार्यविधि (24), a सापटी माग फारम and an अवकाश भुक्तानी फारम. Eight of the 13 are SSF civil-service vacancy syllabi that matched on सेवा meaning "service group", not citizen service. That is acceptable noise on a list a human reads. The test file has 45 tests; the full suite is 1643 passed / 1 skipped and `ruff check` is clean.

## Problems we hit
- **A 560-chunk document escaped the first widening.** It spelled प्रगती with a long `ी`, while every pattern used the short `ि`. Counts matched our prediction, so the rule looked finished. It was found by *reading q01's output*, where this document sat in two of q01's five slots. Lesson: a pattern over Nepali text must allow for spelling variation a human reads straight past, and counts agreeing with a prediction do not prove a rule is complete. Hence `प्रगत[िी]`.
- **34% of the kept index has no title** (12,446 chunks / 5,235 documents), so title-based skip rules are blind to a third of the corpus. URL-path matching is what caught both `Annual_20xx.pdf` files and an 82-chunk डाउनलोड ("download") document.
- **Concentration got worse** (2 -> 4 single-document questions). That makes the per-document cap 014b asked for *more* justified, not less.
- **`--mode hybrid` no longer runs.** The keyword plan guard fails: on the smaller table, the Postgres planner now prefers a sequential scan over the GIN index (7,723 matching rows of 31,397). The index still exists and `db.check_db` passes. Nothing was weakened to make the guard pass; it is recorded and carried forward.

## Verification
Five mutations were applied and each failed a test: threshold 0.10 -> 0.30, 0.10 -> 0.05, disabling the service holdback, removing the year requirement from the annual rule, and removing the `MIN_DAMAGE_WORDS` floor. `db.load_chunks --yes` passed every check and `db.check_db` reports no failures.

## What's next
**016a-2** resumes: the answer prompt, the JSON contract and the grounding validator. Step **017**'s 50+ questions re-measure this cleanup honestly. The **per-document cap** and the **keyword plan guard** go to 017b.

## Check your understanding
1. Why can "a word opens on a combining mark" be treated as certain evidence, when the i/e ratio is only probable?
2. A document measures 10% marked-initial words. Why do we drop the whole document rather than only the damaged chunks, and why does 10% understate the damage?
3. hit@5 did not change after removing 5,247 chunks. Does that mean the cleanup was pointless?

<details>
<summary>Answers</summary>

1. Devanagari grammar: a vowel sign must attach to a consonant, so no valid word starts with one. Any such word means the text layer was decoded wrongly. The i/e ratio is a tendency that legitimate text can also show.
2. Preeti damage belongs to a PDF's whole text layer, so a clean-looking chunk is probably just where the damage did not show. The measure counts only word-initial corruption, so it misses damage elsewhere in words; the true figure is higher.
3. No, but the claim is limited. The prediction that cleanup beats ranking changes is unsupported on 20 questions. The benefits that remain are ones hit@5 cannot show, and they are partial: unreadable chunks are unreachable, and the chance of serving garbled text is lower - though 90 held chunks are still damaged text left in the index deliberately. Concentration also rose, so the per-document cap matters more.
</details>
