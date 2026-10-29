# 017b-4 – Romanized transliteration: built, measured once, not shipped

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29 · Nothing committed; code reverted

## What we did
We built a transliterator that turns Romanized Nepali ("passport kasari banaune") into Devanagari ("राहदानी कसरी बनाउने"), and used it to add one more search variant for questions classified as Romanized. We measured it once, under rules written down beforehand. It gained +1 question out of 47, which is noise, so the developer decided **not to ship it**. The code was reverted from the repo. A copy is archived outside git at `E:\Projects\_saral_017b4_attempt` (`romanize.py`, `build_romanized_map.py`, `romanized_map.json`, `test_romanize.py`, `tracked-changes.diff`).

A negative result is still a result. This note records what we learned from it.

## Why we did it
[017b-2](017b2-romanized-misses.md) found "cause A": Romanized questions miss because bge-m3 does not understand Latin-spelled Nepali function words ("kasari", "garna", "lagcha"). [017b-3](017b3-max-score-fusion.md) fixed "cause B" (fusion) and its "What's next" proposed this step. Pipeline position: query -> **query rewriting** -> embed -> retrieve.

## New concepts
- **Transliteration vs translation.** Transliteration maps letters/sounds, not meaning: "kasari" -> "कसरी" (same word, different script). No dictionary of meanings is needed, only of spellings.
- **Lossy phonetic key.** Romanized spelling is inconsistent ("lagcha", "lagchha", "laagcha"). `key()` squashes spellings to one form: lowercase, ch/chh -> c, sh -> s, w/v -> b, ph -> f, drop h after k g c j t d p b, aa -> a, ee -> i, oo -> u, strip one trailing a. Several spellings share one key, and the key looks up a Devanagari word. "Lossy" means you cannot go back from the key to the original, and different words can collide. Doubled consonants were deliberately not collapsed: the planner's probe showed collapsing made "kati" (how much) collide with कट्टी.
- **Corpus-generated word map.** Instead of hand-writing a dictionary, we took the 8,000 most frequent Devanagari words in the 29,827 kept chunks, computed each one's Latin form with `roman`, and keyed it: 6,621 keys. Why the corpus and never the eval questions: words picked by looking at the test questions would make the test look better than real life (overfitting).
- **Multiple-comparisons problem.** If you make many guesses, some will look good by luck. Ask a search system 4 questions instead of 3 and there is one more chance that some wrong chunk looks like the best match.
- **Pre-registered protocol.** Fix every rule before measuring, measure once, accept the answer.

## How it works (now archived)
- `romanize.py` -> `roman()`: fixed letter table, Devanagari -> Latin (danda excluded). `key()`: the lossy key above.
- `build_romanized_map.py`: counts words in the corpus, builds `romanized_map.json` (341 KB). Latin words seen 20 or more times in the corpus (8,450, e.g. "passport", "visa") stay as typed; tokens of 2 letters or fewer stay as typed.
- Alias mode got one extra variant for Romanized questions: the whole question transliterated, appended last, merged by max cosine ([017b-3](017b3-max-score-fusion.md)).

Translations were mostly good: "visa extend garna kati paisa lagchha" -> "भिसा extend गर्न कति पैसा लाग्छ". Gaps: harayo, kaha, bhatta, nagarpalika were not in the map; ma/ko/ke/ra survived untouched via the 2-letter rule; one wrong mapping (sim -> सीमा).

## Results (alias mode, frozen 017-2 labels, ef_search 400)
| | before | after |
|---|---|---|
| hit@5 (47) | 30 | 31 |
| precision@1 | 18 | 19 |
| MRR | 0.494 | 0.509 |
| rn hit@5 | 8/16 | 9/16 |
| holdout (22) / tune (25) | 11 / 19 | 12 / 19 |

en and ne unchanged; `--exact` identical. Underneath the +1: 9 Romanized questions moved, **5 up** (q07 miss->3, q27 miss->1, q30 miss->1, q39 miss->3, q08 3->1) and **4 down** (q11 1->miss, q62 2->miss, q64 3->miss, q36 1->5).

## The finding: more variants are not free
017b-3 argued that max-score fusion makes extra variants safe because a variant "only helps where it matches better". **That was wrong.** Max fusion admits whichever chunk scores highest from *any* variant. Each variant brings its own top chunks, so each is one more chance for an irrelevant chunk (for example generic "कति दिन" passages) to outscore the right document. The 4 regressions are this. RRF's requirement that several lists agree was protection against exactly this; max fusion trades that protection for rescuing a lone good variant. Neither rule makes extra variants free.

Second lesson, protocol over outcome. +1 net is a 5-up/4-down swing on 16 questions, noise, at the cost of another query embedding per question. The holdout is now spent: tweaking rules and re-measuring would be fitting the test, giving a better number and a worse model. One caveat we stated up front: the planner's earlier probe had seen some eval tokens, which is why a single holdout run was the real test.

## Alternatives we didn't choose
- **Ship it anyway** for the +1: rejected, evidence is noise and costs latency.
- **Tune the map or rules and re-run:** rejected, the holdout is used up.
- **Hand-written dictionary from eval questions:** leaks the test into the model.

## Try it yourself
Nothing runs from the repo. To see the ranking baseline it was measured against:
```powershell
.venv\Scripts\Activate.ps1
python -m eval.score_urls --mode alias --out-dir $env:TEMP\saral-try
```
Expect `hit@5 30/47 (0.638) | p@1 18/47 (0.383) | MRR@5 0.494`. To inspect the attempt: `Get-Content E:\Projects\_saral_017b4_attempt\tracked-changes.diff`.

## Problems we hit
Spelling collisions ("kati" vs कट्टी) forced the "don't collapse doubled consonants" rule. Otherwise none; the main surprise was the result itself.

## What's next
The translation may be more useful for **keyword search** than as another vector variant. [015b-3](015b3-measuring-fusion.md) found the keyword leg dead for Romanized input, since no chunk contains Latin spellings (`nagarikta` matches 0 chunks, `नागरिकता` 712). A Devanagari keyword query adds precision without adding another embedding's spurious neighbours. Measuring that honestly needs a **fresh held-out set**, because this one has been used for 017b-2, 017b-3 and 017b-4.

## Check your understanding
1. Why was the word map built from the corpus and not from the eval questions?
2. Why does max-score fusion not make extra variants "safe"?
3. Hit@5 went 30 -> 31. Why did we not ship?

<details>
<summary>Answers</summary>

1. Words chosen from the test questions would leak the answers into the method and inflate the score; corpus words are independent of the test.
2. Every variant brings its own top chunks, and max fusion lets any of them win, so each variant is another chance for an irrelevant chunk to outrank the right one (multiple comparisons). 4 questions got worse.
3. The net +1 hid 5 improvements and 4 regressions on 16 questions, which is noise; it costs an extra embedding per query; and the holdout was spent, so re-tuning would be fitting the test.
</details>
