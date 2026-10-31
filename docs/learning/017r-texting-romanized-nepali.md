# 017r – Texting spellings of Romanized Nepali

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-31

## What we did
We taught the language classifier in `rag/language.py` a few more texting spellings of Nepali ("kk", "chainxa", ...), so Romanized Nepali questions are no longer mistaken for English. Every added word has evidence and passes a measured collision check. Suite: 2263 passed.

## Why we did it
The developer asked "passport banauna kk chainxa?" (roughly "what is needed to make a passport?") and got an **English** refusal. Saral should answer in the user's language. The classifier (see [016a-1](016a1-query-language.md)) works like this:
- Nepali: at least 50% of letters are Devanagari.
- Romanized Nepali: any Latin word from a small set of Nepali function words (or a known spelling from the alias table).
- English: everything else.

"kk" (के के, "what all") and "chainxa" (चाहिन्छ, "is needed") were not in the 14-word set, so the question fell through to English.

## New concepts
- **Vocabulary as data with evidence:** the word set is a list we maintain. Each entry must point to a real question where we saw it, not a guess.
- **Collision:** a word that is Nepali-in-Latin-letters but also ordinary English. "ma" appears in "M.A." and "line" is English. If we add it, an English question gets a Nepali answer.
- **Precision over recall:** a missed Romanized word means a wrong-language answer to one user. A wrong entry means wrong-language answers to every English question containing it. So we accept missing some words to avoid false matches.

## How it works
A word is added only if it has **evidence**: the developer's two questions, Latin words in the eval set's Romanized questions, or a direct spelling variant of an evidenced word (chainxa -> chaincha/chainchha/chahinxa; lagcha -> lagxa; parcha -> parxa; huncha -> hunxa; banauna -> banaunu; garna -> garnu).

It must also pass a **collision guard**, measured against real text: at most 0.3 standalone occurrences per 100k Latin tokens in the corpus's 8,074 English-language chunks (1.8M tokens), and 0 in the English eval questions.

Rejected by the guard: "k" (60.8 per 100k), "line" (24.7), "ko" (1.9), "ma" (1.1), "ho" (0.7), "cha" (0.5). Rejected by judgement: names ("lina", "jane") and "din".

A first pass also added ke, kina, kaile, kahile, linu, lai and lagne. They had no real question behind them, so we removed them ("ke" also had 4 English hits).

## Alternatives we didn't choose
- **Add every plausible Nepali word.** More recall, but each guess risks English false positives.
- **A trained language-ID model.** Short texting queries ("kk chainxa") are too short and too noisy for it, and it is a heavy dependency for a 14-word problem.

## Measured result
Both developer questions now classify as Romanized Nepali. All 91 labelled questions in the eval, smoke and passport sets keep their labels. One older mismatch remains: q47 "NID card को लागि online appointment कसरी लिने?" is labelled Nepali but classified English (Devanagari share under 0.5, no marker word). That is a separate threshold issue, recorded, not fixed.

Re-asked live, both still **abstain**, but now in Nepali. The passport question abstains because retrieval returns Passport Rules sections, not the documents page. The driving-licence one abstains because the corpus lacks DoTM's licence procedure. That is a coverage gap.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -c "from rag.language import classify_query_language as d; print(d('passport banauna kk chainxa?'), d('how do I make a passport?'))"
python -m pytest -q tests/test_language.py
```
If the import name differs on your copy, open `rag/language.py` and use its public classify function.

## Problems we hit
The first pass over-added words without evidence. Teaching point: measure a rule's side effects on real text before shipping it.

## What's next
Curated service pages and a targeted gap crawl for the missing coverage (licence procedure, passport documents).

## Check your understanding
1. Why is "k" not in the word set even though people text "k" for "के"?
2. Why did we remove "ke" and "kina" from the first pass?
3. After the fix the answers still abstained. Is the fix useless?

<details>
<summary>Answers</summary>

1. It occurs 60.8 times per 100k tokens in English text, so English questions would be misclassified as Nepali.
2. No real question contained them, so there was no evidence, and "ke" also appeared in English text.
3. No. The refusal now comes in the user's language. The remaining failures are retrieval and coverage problems, which are separate fixes.
</details>
