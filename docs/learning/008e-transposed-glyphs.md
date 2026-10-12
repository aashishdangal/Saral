# 008e – Repairing transposed glyphs in the source

**Phase:** 1 · **Date:** 2026-10-12 · Committed straight to `main` (no issue, no PR)

## What we did
We added `repair_transposed_signs()` in `processing/legacy_text.py`. It runs on the Preeti **source**, before conversion, and moves one misplaced `]` (े) or `{` (reph) back one position. It acts only where the converted result is provably illegal Devanagari and the single move cures it. The repair is opt-in (`repair_transpositions=True`), and `processing/preeti_apply.py` turns it on for the passport directive. Eight words were repaired, and `नपे ाल` no longer appears. The document is still quarantined, for the reasons below. The coder's report gives 82 tests in `tests/test_legacy_text.py` and 662 passed across the full suite.

## Why we did it
008d's record was quarantined because 008b found `नपे ाल` in the converted law. 008d blamed 008a's matra placement for it. **That diagnosis was wrong.** We tested the converter directly on seven words we know: `g]kfn` → नेपाल, `g]kfnL` → नेपाली, `b]xfosf` → देहायका, `/x]sf` → रहेका, `ul/g]` → गरिने, `;/sf/n]` → सरकारले, `lgb]{lzsf` → निर्देशिका. All seven came out right. Testing took about a minute.

The real cause is in the PDF. Its text extraction emits some Preeti glyphs out of order: the `]` (े) lands one position too far right. The same document contains both `g]kfn` (correct) and `gk] fn` (scrambled), so this is extraction noise, not a different spelling. The same pattern shows up as `bx]` for `b]x`, `/xs]` for `/x]s`, and a `{` out of place in `lgb]l{zsf`.

This is the lesson 008b warned about: **a hypothesis that explains one vivid example is not thereby the general cause.** `नपे ाल` really is a misplaced matra, so "the matra placement is broken" fit the symptom perfectly. It was still wrong about *where* the break was.

## New concepts

- **Dependent vowel signs (matras) need a consonant in front.** The signs ा (U+093E) to ौ (U+094C) attach to a consonant. `नपे` is legal: न, then प, then े. But a sign straight after another sign is not legal Devanagari. In `नपे ाल` the ा follows the े. `find_illegal_signs("नपे ाल")` returns `[4]`, the position of that ा.

- **Detecting damage by provable illegality, not by guessing.** `gk]` on its own converts to नपे, which is a legal word, so the code leaves it alone. Only `gk] fn`, which converts to `नपे ाल`, is flagged, because no Nepali word puts ा straight after े. This is the same rule as 008a's "never guess a mapping": a repair fires only when the damage can be proved.

- **A repair needs a trigger and a post-condition.** The *trigger* decides that a piece of text is broken. The *post-condition* decides that the repaired text is acceptable. They are different questions, and the first version used the same narrow definition for both.

- **Fuzzing.** Fuzzing feeds a function many generated inputs and checks an invariant (a rule that must always hold). Here the invariant was "a repair never leaves the text worse". Fuzzing found `k|]f;`. Converted as it stands, it gives `प्रेास`, which already has the illegal ा after े. The old repair moved `]` left across `|`, giving `पे्रास`. That passed the narrow test, because no sign now follows a sign. But े is now followed by a halant (्, which removes a consonant's inherent vowel), and a halant may only follow a consonant. The illegal count dropped, and the text got a different invalid pattern. The old code logged this as a success.

- **Why not widen the trigger?** It would have been the wrong fix. The trigger defines what counts as damage everywhere, including the `illegal_signs_remaining` counts that feed the reports. Widening it would silently shift those numbers and send more windows into the repair path. The bug was in *acceptance*, so the fix went there: a separate, stricter `_is_well_formed()` post-condition. `find_illegal_signs()` stays exactly as it was.

- **Tests that cannot fail.** A test that would still pass with the code broken proves nothing. Review found two of them. A "gate-skipped lines are not repaired" test used a fixture that converts to legal text, so nothing would be repaired even without the gate. A "protected tokens are never edited" test had no repairable word beside the e-mail. The rule: before trusting a test, break the thing it guards (remove the gate, remove the mask) and check that the test turns red. Both tests now use fixtures that do.

## How it works
- `processing/legacy_text.py` → `find_illegal_signs()`: the trigger. It lists the positions of vowel signs that do not follow a consonant.
- `_is_well_formed()`: the post-condition. No illegal sign, and every halant follows a consonant.
- `_edits()`: the candidate moves for one glyph. The plain move swaps it with its left neighbour. Where the extractor left a stray space (`gk] fn`), a second candidate also removes that space (`g]kfn`).
- `_repair_line()`: for each `]` or `{`, take the surrounding whole words, convert them, and if the result is illegal (and not a doubled sign), try each move. A move is accepted only if the post-condition holds **and** it adds no new unmapped key. That second rule rejects moving `{` to a word start, which would leave a reph with no consonant to attach to. Protected tokens (e-mails, URLs, dates) are masked first, so no edit can touch them.
- `_repeated_signs()`: skips windows where a sign is doubled with itself. In `;/sf/n] ]` ("सरकारले े"), moving the first `]` gives `सरकारेले`, which is legal but **wrong**. A doubled glyph is a different defect, so the window is left alone.
- `_repair_line()` also checks rival moves. If two different moves each cure the same window, neither is applied and both are reported as `ambiguous`.
- `repair_transposed_signs()`: runs `_repair_line()` on every line and returns `text`, `repairs` and `ambiguous`.
- `processing/legacy_text.py` → `preeti_to_unicode(..., repair_transpositions=True)`: repairs each line **after** the gates, so a line the gates refused stays raw. It reports `repairs`, `ambiguous_repairs` and `illegal_signs_remaining`.
- `processing/preeti_apply.py` → `convert_page()`: passes the flag on. `quarantine()` still runs 008b's detector and the misplaced-matra scan.

`_WINDOW_CONTEXT = 2` (how many characters either side the check looks at) was **chosen, not measured**, as were the thresholds in 008b and 008c.

## Alternatives we didn't choose
- **Fix the mapping tables.** Wrong place. The tables are correct, and the source is scrambled. Changing a table would mean deciding what `gk]` means everywhere, including places where the reading is already right.
- **Widen the trigger.** Rejected, for the reason above.
- **Use a dictionary to pick the right reading.** There is no Nepali word list in the project yet. Rejected for now, because a dictionary lookup would turn the repair into a guess.
- **Turn repair on by default.** Rejected for this step. Opt-in means 008a's behaviour and its tests are unchanged, and no existing assertion had to be relaxed.

## Try it yourself
`PYTHONUTF8` makes Python print Nepali correctly in PowerShell (see [008a](008a-preeti-conversion.md)).

```powershell
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m pytest tests/test_legacy_text.py -q

$env:PYTHONUTF8 = "1"
.venv\Scripts\python.exe -c "from processing.legacy_text import repair_transposed_signs as r; print(r('gk] fn')['text']); print(r('k|]f;')['text'])"

.venv\Scripts\python.exe -m processing.preeti_run data\raw\nepalpassport.gov.np\2026-10-12T032237Z
.venv\Scripts\python.exe -c "import json; r = json.load(open(r'data\processed\nepalpassport.gov.np\2026-10-12T032237Z\preeti\2582817bd6e27762df8d192873586ab70d34817d5de5c23900ba7af6976b9c2d.json', encoding='utf-8')); t = '\n'.join(p['text'] for p in r['pages']); print(t.count('नपे ाल'), t.count('नेपाल'))"
```

Expect `82 passed`. The one-liner prints `g]kfn`, then `k|]f;` unchanged. The CLI prints `008e source repair: 8 transposed glyph(s) repaired; 15 provably illegal vowel sign(s) remain`, then `008b damage check: clean`, then `QUARANTINED (safe_to_chunk=false)`. The last command prints `0 19`: no `नपे ाल`, and 19 `नेपाल`.

## Problems we hit
- **The wrong diagnosis** (see the correction in [008d](008d-preeti-applied.md)). The cause was the source, not the converter.
- **The fuzzing find.** The first version's post-condition was the same as its trigger, so `k|]f;` passed as a repair. Fixed by the stricter `_is_well_formed()`.
- **Two tests that could not fail**, and the doubled-sign case, which would have produced legal but wrong text. Each is now covered by a fixture that breaks when its guard is removed.

## Honest limits
- **The document is still quarantined.** The CLI reports at least 11 misplaced-matra words and 15 provably illegal signs still in the text. `clean` from 008b means "no evidence found", not "correct".
- **A plausible but unprovable reading is still produced.** `;/sf/n] f` gives `सरकारेला`. It is legal, and nothing in the text shows it is wrong. A test documents this floor on purpose.
- **Doubled-sign damage stays.** The CLI output still shows words like `सरकारले े`, `जिल्ल्ाा` and `प्रवेषाा1ा`. These are deliberately skipped, because moving one glyph would invent text.
- **One real line stays raw.** `;lsg ] 5 .` is refused by the gates. Forced conversion gives `सकिन े छ ।`, which still has the stray matra. It is kept verbatim rather than blanked.
- **A second hypothesis is open and unverified.** The output has `प्रमाणापत्र`, `विशेषा` and `कारणावश`, with a spurious ा after ण and ष. This suggests `0f` → ण and `if` → ष should be pairs, as `If` → क्ष already is. The public Preeti charts conflict on where ष sits, so nothing was changed. The question is recorded in `processing/preeti_map.py`. These errors are legal Devanagari, so neither the repair nor 008b can see them. That is probably why the document is still untrustworthy despite `clean`.

## What's next
**010 (dedup and metadata tagging)** on the OCR'd text. The Preeti document needs the `0f`/`if` question settled, and a human comparison against the PDF, before it can be chunked. **009b** (fee tables) is done as a cross-check worksheet.

## Check your understanding
1. `gk]` on its own is left alone, but `gk] fn` is repaired. Why does the same glyph get different treatment?
2. Why was widening `find_illegal_signs()` the wrong fix for `k|]f;`?
3. Moving one `]` in `;/sf/n] ]` gives a legal word, yet the repair leaves it alone. Why?

<details>
<summary>Answers</summary>

1. `gk]` converts to नपे, which is legal Devanagari, so nothing is provably wrong. `gk] fn` converts to `नपे ाल`, which has ा straight after े, and no Nepali word does that. The repair acts only on provable illegality.
2. The trigger defines what counts as damage everywhere, including the reported counts. Widening it would shift those numbers silently and send more windows into the repair. The actual bug was that the *acceptance* check was too weak, so the stricter post-condition `_is_well_formed()` is where the fix belongs.
3. Moving the first `]` gives `सरकारेले`. That is legal, but it is the wrong word. A sign doubled with itself is a different defect (a stray or duplicated glyph), and moving one copy would invent text, so the window is skipped.
</details>
