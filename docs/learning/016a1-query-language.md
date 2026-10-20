# 016a-1 – Query language: telling the answer step which language to reply in

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Committed straight to `main` (no issue, no PR)

> **The honest shape of this step:** the classifier is small and passes its gate, but the gate is weaker than "21/21" sounds, and the first version of the tests would have let real bugs through. Both are covered below.

## What we did
We added `rag/language.py` with one function, `classify_query_language(query)`, that labels a question `ne` (Devanagari Nepali), `rn` (Romanized Nepali, meaning Nepali typed in Latin letters) or `en` (English). The tests are in `tests/test_language.py`. Nothing calls it yet: step 016a-2 will.

## Why we did it
Pipeline position: crawl -> process -> embed -> retrieve -> **answer (language decided here)** -> website. CLAUDE.md says "respond in the language the user asked in", but for Romanized Nepali it said "Nepali or English, matching the user", which left a choice open. The developer settled it on 2026-10-21:

| query is | answer is |
|---|---|
| `ne` | Nepali |
| `rn` | Nepali in **Devanagari** |
| `en` | English |

The reason is accuracy. Sources and office names are in Devanagari. If we asked the LLM to write a Romanized answer, it would have to transliterate real office names, and models invent plausible-looking spellings. CLAUDE.md forbids inventing office names. So the answer step is **told** the language by a plain function instead of letting Gemini guess. A guess can differ between two runs of the same question; a function cannot.

## New concepts
- **Romanized Nepali.** Nepali words in the Latin alphabet, e.g. `passport kasari banaune` ("how to make a passport"). It is not English, but a script check alone sees only Latin letters.
- **Script versus vocabulary.** *Script* is which alphabet the letters come from (Devanagari or Latin). *Vocabulary* is which words appear. Script can be counted with no word list. Vocabulary needs a list, and lists can be wrong.
- **Deterministic / pure function.** Same input gives the same output, and nothing outside is read or written during the call. That makes it trivially testable and safe to cache.
- **Mutation testing (by hand).** Deliberately break the code (change a constant, empty a loader) and check that a test fails. If every test still passes, the tests were not really checking that part. See "The lesson" below.
- **`(str, Enum)`.** An enum whose members are also strings, so `QueryLanguage.NE == "ne"` is true and it serialises to JSON as `"ne"`. It is the house style, matching `ErrorKind` in `rag/llm.py`.

## How it works
`classify_query_language()` applies three rules **in this order, and the order is the lesson**:

1. **Script.** Compute the Devanagari share of the query's letters. If it is `>= DEVANAGARI_THRESHOLD` (0.5), return `NE`.
2. **Romanized marker.** Otherwise look for evidence of Romanized Nepali: one of 14 function words in `_RN_FUNCTION_WORDS` (`kasari`, `kati`, `lagi`, `parchha` ...), or an `rn` spelling from `rag/aliases.toml` found as a run of tokens. If found, return `RN`.
3. **Otherwise** return `EN`.

Empty, whitespace-only and digits-only queries have no letters to judge, so they return `EN` without raising.

Files and functions:
- `rag/language.py` -> `QueryLanguage`, `DEVANAGARI_THRESHOLD`, `_RN_FUNCTION_WORDS`.
- `_alias_rn_spellings()`: loads every `rn` spelling from the alias table ([015c-1](015c1-alias-table.md)) once, turns each into a tuple of tokens with `extract_terms`, and returns a `frozenset`. It is wrapped in `lru_cache`, so the TOML is read once. Returning an immutable frozenset means no caller can change the cached value, so the function stays pure.
- `_has_rn_marker()`: checks function words first, then slides each spelling over the query's tokens. `("janma", "darta")` must appear as two neighbouring tokens, which is what "matched as a sequence" means.

### Why script is checked before vocabulary
Script needs no word list, and for nearly every real query the share is 0.0 or 1.0. So only the ambiguous remainder (Latin letters: English or Romanized?) needs vocabulary. The consequence is a nice safety property: **a wrong word-list entry can only turn an English query into a Romanized one. It can never affect a Devanagari query**, because those are decided before the list is consulted. Cheap, independent signals go first; fallible ones only where needed.

### Why 0.5 and not 0.6
`processing/metadata.py` uses 0.6 to judge whole documents of hundreds of words, where a few English phrases are noise. A query is a handful of words, so a single Latin word like "PAN" swings the share a lot. `devanagari_share()` is called with `min_letters=1` for the same reason (the document-sized minimum would reject a short query). 0.5 reads simply as "most of the letters are Devanagari". It is a starting value; step 017's real questions can tune it.

### Reuse, and its trade-off
We import `devanagari_share` from `processing.metadata` instead of copying the Devanagari Unicode range, so there is one definition. The honest trade-off: `rag` importing from `processing` is a fine direction (rag consumes processed data), and the reverse would be an import cycle. But if the API image ever ships without `processing/`, that two-line helper must move to a shared module.

## Verification, with the real numbers
- **The gate:** the classifier reproduces all **21** developer-assigned `lang` labels in `eval/questions/smoke.jsonl` (10 `ne`, 5 `rn`, 6 `en`). The test reads that file and reports the ids that mismatch.
- 16 tests pass; `ruff check` is clean; the full suite is **1620 passed, 1 skipped**.
- **Mutation tests, measured:** `DEVANAGARI_THRESHOLD` to 0.3 fails 1 test; to 0.7 fails 1 test; making the alias-spelling loader return an empty set fails 3. The restored file passes all 16.

## Limitations (these matter more than the successes)
- **The `rn` half of the gate is partly circular.** All 5 Romanized smoke questions are caught by function words, and those words overlap the very questions they are tested against. The alias-spelling path is covered only by unit tests. So 21/21 reads stronger than it is; step 017's real questions are the first non-circular test.
- **Private access.** `_alias_rn_spellings()` reads `AliasTable._concepts` because the class has no public accessor. Carried forward: add `AliasTable.rn_spellings()`.
- **Only `rn` spellings are read, on purpose.** `matched_concepts()` matches `ne`, `en` and `rn` alike, so using it would make an English "passport" look Romanized.
- **A latent false positive.** `sulk`/`shulk` are `rn` spellings in `aliases.toml`, and "sulk" is an English word. That is recorded as a data issue in the TOML, not a code bug.
- **Not wired in.** Nothing in the pipeline uses the result yet.

## The lesson: the third surviving mutation
Three tests were **added after review**. The first version passed with the threshold at 0.3, and the "janma darta" test passed through the single-word alias `darta` without ever exercising sequence matching. This is the third time in this project a test has survived a mutation (after 015b-2's sort key and 015c-1's empty TOML table). General lesson: **a passing test shows the code agrees with the test, not that the test can fail.** For any constant, loader or ordering rule, break it once on purpose and confirm something goes red. Pick test inputs that only the feature under test can satisfy (here, a multi-word spelling whose single words are not aliases themselves).

## Alternatives we didn't choose
- **Ask the LLM to detect the language.** Costs a call, is non-deterministic, and is the very guessing we wanted to remove.
- **A language-detection library** (e.g. langdetect). Rejected without measuring it: it adds a dependency, and the script test needs no model at all. Whether such a library handles short queries and Romanized Nepali well is untested here - do not repeat it as fact.
- **Vocabulary first, script second.** Then a bad list entry could flip a Devanagari query.
- **Copy the Devanagari range** into `language.py`. Simpler imports, but two copies can drift.
- **Answer Romanized questions in Romanized Nepali.** Rejected for the transliteration risk above.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
python -m pytest tests/test_language.py -q
python -c "from rag.language import classify_query_language as c; print(c('passport kasari banaune').value, c('how to renew a passport').value, c('नेपाल').value, c('123').value)"
```
Expected: `16 passed`, then `rn en ne en`. For a mutation test, change `DEVANAGARI_THRESHOLD` in `rag/language.py` to `0.3`, rerun the tests, see one fail, then change it back.

## Problems we hit
The review found that the first tests were too weak (see the lesson above). Fixed by adding the three tests that pin the threshold and the sequence matching.

## What's next
**016a-2:** the answer prompt, the JSON contract (`answer`, `used_chunk_ids`, `enough_information`, `conflict`) and the grounding validator. Its abstain rule must **not** be a score threshold: in 014b the true negative scored 0.5476 against an answerable question's 0.5401, so scores cannot separate them.

## Check your understanding
1. Why does the classifier check script before vocabulary, and what does that guarantee about a bad word-list entry?
2. Why is the threshold 0.5 here when `processing/metadata.py` uses 0.6?
3. Why does "21/21 on the smoke set" overstate how well the `rn` rule is proven?

<details>
<summary>Answers</summary>

1. Script needs no word list and is 0.0 or 1.0 for nearly all queries, so only Latin-script queries need vocabulary. A wrong list entry can only turn an English query into Romanized; it can never change a Devanagari query.
2. Documents have hundreds of words, so a few English phrases barely move the share. A query has a handful of words, so one Latin word like "PAN" moves it a lot, and 0.5 ("most letters are Devanagari") is the simpler fit.
3. All 5 Romanized smoke questions are caught by function words that overlap those same questions, and the alias-spelling path is only unit-tested. Step 017's real questions are the first independent test.
</details>
