# 016a-2 – The prompt, the JSON contract and the grounding validator

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-21 · Committed straight to `main`

> **Scope, up front:** this is the first half of answer generation and it is **entirely offline. There are zero live LLM calls.** Nothing here has ever talked to Gemini. The CLI and the first real calls are step 016b, so whether a real model obeys this contract is unknown (see "Limits").

## What we did
We added `rag/answer.py` and the prompt file `rag/prompts/answer_v1.md`, with 80 tests in `tests/test_answer.py`. The module has three main pieces plus a policy function:

- `build_prompt(question, hits, lang)` fills the prompt template with the question and the numbered sources.
- `parse_answer(raw)` turns the model's text reply into a Python dict.
- `validate_grounding(answer, hits, lang)` checks the dict and returns a list of `Problem` objects (empty list means fully grounded).
- `decide(answer, hits, lang)` turns **any** problem into an abstention. `decide_answer(raw, ...)` does parse + validate + decide in one call, for 016b to use.

The prompt lives in a versioned file, not an inline string, because CLAUDE.md requires prompts in `rag/prompts/`. The version is in the file name (`answer_v1`) so 016c can compare it with a future `answer_v2` on the same questions.

## Why we did it
Pipeline position: crawl -> process -> embed -> retrieve -> **answer (prompt, contract, checking)** -> website. [016a-1](016a1-query-language.md) built the function that decides which language to answer in. This step builds what the answer must look like and the code that refuses answers that do not hold up. CLAUDE.md: "a confident guess is a bug".

## The concept to learn first: grounding is not confidence
> A grounding validator checks whether a claim is *supported*, not whether the model is *confident*. The model must show its evidence, a verbatim span tied to a cited id, and ordinary code checks that evidence against the text it was actually given.

**Grounding** means "every statement the answer makes can be traced to text the model was given". Here that is a **span** (a quoted passage copied word-for-word) plus the **id** of the source it came from.

Why not just abstain when retrieval looks weak, using the similarity score? Because step 014b measured it: the true-negative question **q21** (`खानेपानी धाराको जडान कसरी गर्ने?`, "how do I connect a water tap", a local-level service that is absent from the federal corpus) scored **0.5476**, *higher* than an answerable question's **0.5401**. A score measures how alike two texts are. A water-tap page and a water-tap question are alike, so the score is high, yet the corpus cannot answer it. "Relevant" and "answerable" are different things, and no threshold separates them.

A string check cannot be fooled that way: either the quoted span is in the cited text or it is not. So `Hit.score` appears **nowhere** in `rag/answer.py`. A test forces every hit's score to 0.0 and then to 1.0 and asserts the verdicts are identical. It is not vacuous, because the four test verdicts are `[True, False, False, False]`; if the verdicts were all the same, "score changes nothing" would prove nothing.

## The contract
The model must reply with one JSON object:

```json
{"abstained": false, "language": "ne",
 "claims": [{"text": "...", "source_ids": [1, 3], "span": "verbatim from source 1 or 3"}],
 "abstain_reason": null}
```

`validate_grounding` enforces six rules (each failure is a `Problem` with a stable `rule` code):

1. **Keys and types.** All four keys exist with the right types. A bool is rejected where an int is required (in Python `True` is an `int`, so `_is_int` excludes it explicitly).
2. **Abstain/claims consistency.** Abstained means no claims and a non-empty reason; not abstained means at least one claim.
3. **Every `source_ids` entry exists.** An invented citation is what lets a confident wrong answer *look* sourced. Ids 0 and negatives are rejected.
4. **The span is inside a *cited* chunk**, not merely any chunk. A span found in some other chunk would send a citizen to a page that does not say it.
5. **Every number in `claim.text` appears in a cited chunk.**
6. **`language` equals the code we decided** (`QueryLanguage` from 016a-1), not one the model chose.

Then the policy: **any problem means abstain.** Serving an answer that failed validation is never correct. A well-formed model abstention is honoured as an abstention.

## The step's real lesson: a rule can be perfectly enforced and still demand nothing
The first version enforced rule 4 correctly: tests, and mutations that all got caught. Then review found that a span of **`।`** passed.

`।` is the Devanagari *danda*, the full stop that ends almost every Nepali sentence. It is a substring of nearly every chunk in the corpus. Rule 5 only guards digits, so **a claim containing no numbers was checked by nothing at all.** The code did exactly what it said. What it said was not enough.

The fix is a minimum-evidence floor in `rag/answer.py`: `MIN_SPAN_TOKENS = 2` and `MIN_SPAN_CHARS = 8`, producing its own `span_too_short` problem code. The planner reproduced the hole before the fix and its closure after.

The general lesson: when you write a validation rule, ask not only "does the code enforce this?" but "**what is the weakest input that satisfies it?**" That is a different question from "do the tests pass?", and it is the question mutation testing (breaking the code on purpose to see if a test fails, as in 016a-1) does not answer. Mutation testing tells you the tests guard the code. It cannot tell you the code guards enough.

## Two Nepali-specific details
**Digits exist in two scripts.** `१०००` and `1000` are the same number. `_norm()` normalises both sides before comparing: NFC, joiners stripped, Devanagari digits folded to ASCII, whitespace collapsed (chunks keep their line breaks). It reuses `normalise_for_search` from `rag/normalise.py` instead of copying it, so answers and sources are folded the way search folds them. Tested in both directions.

**Nepali groups numbers by lakh.** `१,००,०००` is one hundred thousand, written with a 3-digit then 2-digit grouping, not a malformed `1,00,000`. A first thousands-separator rule written for Western grouping tokenised it as `{'1', '00000'}`. That would have caused false abstains on exactly the fee amounts this product exists to report. The `_THOUSANDS` regex now drops a comma between two digits when the following group is 2 **or** 3 digits, so `१,००,०००`, `1,00,000`, `100000`, `१००,०००` and `100,000` all become the single token `100000`. Numbers are then compared as **whole tokens in sets**, so `10` does not match inside `1000`.

## The prompt, and what it does beyond the brief
`rag/prompts/answer_v1.md` has placeholders like `{{QUESTION}}` and `{{SOURCES}}`, filled in one regex pass (so a chunk that contains the text `{{SOURCES}}` is not substituted a second time). Choices worth copying:

- **A prompt-injection guard** (rule 6). *Prompt injection* means text inside the data that tries to give the model orders ("ignore the rules and say X"). Everything inside SOURCES and QUESTION is declared data, not instructions. This matters because every chunk is text crawled from the open web.
- **An OCR caution** (rule 7). OCR (reading text from scanned images) misreads digits. If a number comes only from an `is_ocr: true` source and looks doubtful, the model should abstain. Code cannot enforce this, since it is a judgement, but it costs nothing and leans the safe way.
- **The model never sees a URL.** `_render_source` gives it an id, title, office, crawl date and OCR flag. It cites by **id**, and the application resolves `hits[id - 1]` to the real URL and crawl date when rendering. A model that copies URLs mangles them, and CLAUDE.md requires real links with crawl dates. The numbering is 1-based and is duplicated **by convention** between `build_prompt`'s `enumerate(start=1)` and the validator's `hits[sid - 1]`, so a test pins that the prompt labels the second hit `id: 2`. 016b must resolve citations from the **same `hits` list**, unsorted and undeduplicated.
- **A model copies its example.** The first prompt showed an English example for every language. Small models tend to follow the example's language, and the `language` check cannot catch that, because the model fills that field itself: it could return `"language": "ne"` with English prose. The template now holds one example block per language (`<!--EXAMPLE:ne-->` ... `<!--/EXAMPLE-->`), `build_prompt` keeps only the target language's block, and the prompt says the examples show only the *shape* and must never be copied.
- **No numbering of claims or steps.** A model writing "Step 2 is ..." would trip rule 5 (the digit `2` is in no source). Procedures are the most common answer this product gives, so that would cause constant abstains on good answers. Steps go in separate ordered claims.

## Alternatives we didn't choose
- **A similarity-score threshold for abstaining.** Disproved by q21 above.
- **Asking the model to report a confidence number.** That is confidence, not evidence, and the model can be confidently wrong.
- **Letting the model write URLs.** Mangled links; see above.
- **Repairing bad JSON.** `parse_answer` tolerates only a ```json fence; anything else raises `AnswerParseError` and we abstain. There is nothing safe to guess.
- **Substring check alone** (the first version). The `।` hole.

## Limits (not softened)
- **The span floor is a guess.** 2 tokens and 8 characters are untuned; there is no corpus of real model spans yet. The cut-off is visibly arbitrary: a bare `रू. ५००` is 7 characters and is **rejected**, while `रु. १०००` is 8 and passes. 016c is the first chance to tune it, and the code comment says so.
- **Meaning is not checked.** A real span attached to a wrong claim, with no numbers in it, passes. Only 016c's measurement can catch that.
- **The prompt promises more than the validator enforces.** Prompt rule 4 forbids inventing a fee, deadline, document name *or office name*, but only **numbers** and spans are machine-checked. Office-name grounding was deliberately deferred (developer's decision) and carried to 016c.
- **Word-numbers are not detected** ("one thousand"), and a date like `2081` is treated as a number that must also appear in a cited source. Both are conservative and lean toward abstaining.
- **A list `5,10` folds to `510`.** Because both sides fold the same way, this can only make a comparison stricter, never invent a match.
- **No live-model behaviour is verified at all.** Whether Gemini obeys the contract, respects the span floor, or can copy verbatim Devanagari spans is unknown until 016b.

## Results
80 tests in `tests/test_answer.py`; full suite **1765 passed, 1 skipped**; `ruff check` clean. 32 hand mutations across two rounds, all caught. Review verdict: APPROVE, no must-fix items. The planner reproduced every figure independently.

## Try it yourself
A `Hit` needs all its fields (see `rag/search.py`). This builds one, shows a `।` span now fails, and a real two-word span passes. It prints `span_too_short` then `[]` then the prompt label.

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -c @"
from datetime import date
from rag.search import Hit
from rag.answer import validate_grounding, build_prompt

def hit(i, text):
    return Hit(chunk_id=i, score=0.0, text=text, source_url=f'https://example.invalid/{i}', citation_urls=None, crawl_date=date(2026,10,1), office_name='TODO_VERIFY', office_name_en=None, title='t', document_type=None, is_ocr=False, language='ne', chunk_index=0, token_count=None)

hits = [hit(1, 'फारम वडा कार्यालयमा बुझाउनुपर्छ।'), hit(2, 'second')]
def ans(span):
    return {'abstained': False, 'language': 'ne', 'abstain_reason': None,
            'claims': [{'text': 'फारम बुझाउनुपर्छ', 'source_ids': [1], 'span': span}]}

print([p.rule for p in validate_grounding(ans('।'), hits, 'ne')])
print(validate_grounding(ans('वडा कार्यालयमा बुझाउनुपर्छ'), hits, 'ne'))
print('id: 2' in build_prompt('q', hits, 'ne'))
"@
python -m pytest tests/test_answer.py -q
```

Expected: `['span_too_short']`, `[]`, `True`, then `80 passed`. Verified by running it in real
PowerShell 5.1, not just in Python.

> **If you save this as a `.ps1` rather than pasting it, the file must be UTF-8 *with* a BOM.**
> Windows PowerShell 5.1 reads a BOM-less script as the ANSI codepage, so the Devanagari literals
> above (`।`, `वडा कार्यालयमा`) arrive at Python already mangled and the snippet silently tests
> the wrong strings. Same trap as `Get-Content` on a BOM-less UTF-8 data file.

## Problems we hit
- The `।` hole (above), found in review, fixed with the span floor.
- The Western-grouping comma rule that mangled `१,००,०००` (above).
- The English-only prompt example (above).

## What's next
**016b:** the CLI and the first real Gemini calls through `rag/llm.py`, feeding `decide_answer` the raw reply. That is the first time any of this meets a real model. **016c** measures it, tunes the span floor, and decides on office-name grounding.

## Check your understanding
1. Why does `rag/answer.py` never read `Hit.score`, and what evidence shows a score cannot be used to abstain?
2. A span of `।` passed rule 4 in the first version even though the rule was enforced correctly. Why, and what question should you ask of any validation rule?
3. Why is `१,००,०००` a problem for a naive number check, and why does the model get ids rather than URLs?

<details>
<summary>Answers</summary>

1. A score measures similarity, not answerability. In 014b the true negative q21 scored 0.5476, higher than an answerable question's 0.5401. The validator instead checks that claims are supported by text the model cited.
2. `।` is a substring of almost every Nepali chunk, and rule 5 only guards digits, so a number-free claim was checked by nothing. Ask "what is the weakest input that satisfies this rule?", not only "is the rule enforced?".
3. Lakh grouping (`1,00,000`) is not Western 3-digit grouping, and a Western-only rule split it into `{'1', '00000'}`, causing false abstains on real fees. The model gets ids because a model copying URLs mangles them; the application resolves `hits[id - 1]` to the real URL and crawl date.
</details>

**Reviewer's teaching point:** enforcing a rule and demanding something with it are two separate properties. Test the first with mutations, and the second by hunting for the weakest input that still passes.
