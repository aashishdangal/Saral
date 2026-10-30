# 017j – Numbers written in words: grounding rule 7d

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-30

## What we did
We added a new grounding rule, 7d `number_in_words`, to the answer validator in `rag/answer.py`. It rejects any claim that states a number as a word (for example चौतिस, "thirty-four") unless that same word appears in the claim's source span. We added 7 tests in `tests/test_answer.py`. Full suite: 2084 passed, 3 skipped (plus one known flaky cache test that passes alone). ruff is clean, and the 016c and 017b7 scores are unchanged. Review: APPROVE.

## Why we did it
[017i](017i-last-copy-of-a-stale-table.md) ended with the validator refusing a correct q03 answer because the model wrote page counts in words while the source had digits. Looking closer, the problem runs the other way too. The number rules from [016a-2](016a2-answer-contract.md) are 5 (every number in a claim is in a cited chunk), 7a (the span carries no number the claim doesn't assert), 7b (at most 2 numbers per claim) and 7c (no number repeated). They only parse **digits**. So a claim can state a number in **words** and every rule ignores it.

Here is the blind spot, now a test. The claim "चौतिस पृष्ठको रू. २०,०००" says 34 pages costs Rs 20,000. That is a **wrong** pairing, because the real fee is Rs 12,000. The span "रु. २०,०००/-" is real text, and the only number the rules can see is २०,०००, which is in the chunk. Every old rule passed it. The test asserts that 7d is the only rule that catches it.

## New concepts
- **Validator blind spot:** a rule only sees what it can parse. A checker that reads digits cannot object to "चौतिस", just as a spell-checker cannot object to a wrong but correctly spelled word.
- **Fail closed, and its cost:** when unsure, reject. A wrong fee is never served, but some correct answers are refused too (a false rejection).
- **Word-sense collision:** one string with two meanings. "छ" is the number 6 and also the verb "is", which appears in almost every sentence. Treating it as a number would reject nearly everything.
- **Detection vs verification normalisation:** *verification* needs a strict normaliser (`_norm`) so that "this text is in the source" really means it. *Detection* ("does this look like a number word?") can use a sloppy, lossy fold, because a sloppy fold only makes us look at more words, never fewer.

## How it works
In `rag/answer.py`:
- A 138-word list: Nepali 1 to 100 (minus two exclusions), सय/हजार/लाख/करोड/अर्ब, and English zero to billion.
- **Tokenising:** split on whitespace and punctuation, not on regex `\W`. Python does not count Devanagari vowel signs as "word characters", so `\W` would cut words in the middle.
- **Fold (detection only):** ी to ि, ू to ु, ई to इ, ऊ to उ, and drop the nasal marks ँ and ं. Then चौँतीस, चौतिस and चौतीस all match one list entry, and so do चालीस and चालिस. The fold lives only in rule 7d and never in `_norm`. Rule 4's substring test and rules 5 and 7a–c therefore behave exactly as before.
- **The rule:** for each claim, any number word that is not also a whole token of its span is a violation. A word copied verbatim from the source is fine. The problem detail shows the word as the claim wrote it.

## Alternatives we didn't choose
- **Convert words to digits and then run the old rules.** "पाँच हजार" means 5000, which needs arithmetic on compounds. It also collides with ordinary words. A wrong conversion could let a wrong fee through, which is worse than a refusal.
- **Clever parsing to tell "छ" the number from "छ" the verb.** Fragile. We use a plain exclusion list with a documented reason per entry. Two words are removed: "छ" (6 / "is") and "सत्र" (17 / "session").
- **Accepted collisions:** "एक" (1, but also "a"), English "one" and "ten", and folds like तीन to तिन ("those"). Each can only cost an answer, never serve a wrong one.
- **Known limit:** inflected forms ("सातौं", "दुईवटा") are not matched, because matching is whole-token.

## Measured result
No model calls. We re-checked all 49 real claims from the 016b, 017b7, 017h and 017i answer runs, including rejected ones. No claim that was ever served is newly flagged. Only 017i's q03 is flagged: चौतिस (34), छैसट्टी (66), दश (10, "under 10 years", in claims 1 and 3 but not in their spans) and एक (1, claim 4).

**What this means for q03:** the validator now says why it refuses ("states a number in words"), but q03 is still not served. Even with digits, claim 0 pairs two fees (34 pages Rs 12,000 and 66 pages Rs 20,000). That is 4 numbers, which rule 7b rejects by design (one pairing per claim). Serving q03 needs the **prompt** to ask for digits copied from the source and one pairing per claim.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest -q tests/test_answer.py -k number_word
```
Expect the 7 new tests to pass. To see they matter, comment out the 7d check and re-run: they fail.

## Problems we hit
None blocking. The reviewer's teaching point: keep the lossy fold used for detection separate from the strict normaliser used for verification, because the fold can only widen what is checked.

## What's next
A new prompt version that asks for digits copied from the source and one pairing per claim. We will measure it with an answer run and re-judging, as in 016c.

## Check your understanding
1. Why did the claim "चौतिस पृष्ठको रू. २०,०००" pass rules 5 and 7a–c?
2. Why are "छ" and "सत्र" excluded, but "एक" is kept despite also meaning "a"?
3. Why is the fold kept out of `_norm`?

<details>
<summary>Answers</summary>

1. Those rules only parse digits. The only digits it contains, २०,०००, are in the chunk, so the word चौतिस was invisible to them.
2. "छ" is a verb in nearly every sentence, so it would reject almost everything. "सत्र" (session) is an ordinary word. "एक" collisions are rarer and only cost an answer, never serve a wrong one, which we accepted.
3. `_norm` is used to verify that text really appears in the source. A lossy fold there could make different strings look equal and let wrong claims pass. In detection, the fold only makes the check stricter.
</details>
