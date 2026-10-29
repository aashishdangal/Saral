# 017g-1 – Auditing for personal data that rule 5 missed

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-29 · Committed straight to `main`

> **Scope, up front:** this step only *finds and lists* candidates. It changes no selection behaviour: `select()` still keeps 30,451 chunks and drops 443 as `personal_data`. Deciding what to remove is 017g-2, after the developer rules on each document.

## What we did
We added three detector functions to `rag/selection.py` (`document_sanctions_labelled`, `title_keyword_hit`, `personal_data_signals`) that are deliberately **not** called by `select()`. We also added a read-only script, `scripts/personal_data_candidates.py`, that prints a list of suspicious documents. It found **145 candidate documents (1,801 chunks)** out of the 30,451-chunk index. There are 6 new synthetic tests, and the suite is at 2004 passed, 1 skipped, with ruff clean.

## Why we did it
[017f](017f-personal-data.md) added rule 5 to keep rosters of named people out of the index. Then the 017-2 eval runs showed it had holes. The query "nagarikta" (q65) retrieved a moha PDF titled "Amendment_to_the_list_of_Designated_Persons...", and q09 retrieved donidcr's `shortlistfinal_compressed_vzyckkw.pdf`. Both are lists of real people, and rule 5 missed both:

- **The moha list** uses Nepal's domestic layout: `Name: / DOB: / Place of Birth: / PP. No: / NIC: / Citizenship:`. It has 354 `DOB:` lines and **zero** `POB:`. Rule 5 needs `DOB:` *and* `POB:` in one chunk, so it could never fire.
- **The shortlist** is an OCR'd scan of a 2020 candidate shortlist. Its rows look like `serial | roll number | name (Latin and Devanagari) | parent/grandparent | district, municipality`. It has no passport number at all, so `PA\d{7}` can never see it.

Pipeline position: crawl -> process -> **what reaches the index** -> embed -> retrieve -> answer. CLAUDE.md says never send personal data to the LLM, so we have to find these before they get retrieved.

## New concepts
- **Audit vs enforcement.** Enforcement is a rule that acts (rule 5 deletes chunks). An audit only reports. Example: a smoke detector versus a sprinkler.
- **False positive / false negative.** A false positive flags something harmless (a real service document is flagged). A false negative misses something harmful (a list of people is not flagged).
- **Signal count.** Instead of a yes/no test, we count evidence per document: `tabular_rows=40`, `relative_labels_max=2`. A human or a threshold then decides.
- **Form field vs data.** The label `जन्म मिति` ("date of birth") in a regulation is a blank on a form. In a list it sits beside a real person's value. Same word, opposite meaning.
- **OCR scan.** A picture of a page turned into text by Tesseract. The text is noisy, so exact patterns (`PA#######`, `DOB:`) often fail. Names may not even be recognised: 4 of the SSF notices are scans whose names did not OCR.

## How it works
- `rag/selection.py` -> `document_sanctions_labelled(chunks)`: URLs where any one chunk has `DOB:` plus one of `PP. No`, `NIC:`, `Place of Birth:`. This covers the domestic layout rule 5 missed.
- `title_keyword_hit(chunk)`: does the title or decoded URL contain a list-like word (`shortlist`, `result`, `designated`, `छनौट`, `नतिजा`, ...)? This is the weakest signal. It exists to surface unlabelled lists.
- `personal_data_signals(chunks)`: returns `source_url -> counts` only: `tabular_rows` (lines shaped like `१ | 70000 | RAM EXAMPLE | ...`, matched by `TABULAR_PERSON_ROW`), `local_level_words`, `relative_labels_max` (the most distinct labels like father's-name or roll-no inside ONE chunk), `birth_date_labels`, `sanctions_labelled_chunks`, `roster_chunks`, `title_keyword`.
- `scripts/personal_data_candidates.py` -> `build_candidates()`: runs `select()`, takes only the *kept* chunks (what rules 1-5 let through), computes the signals, and keeps documents where any threshold trips (`MIN_TABULAR_ROWS = 10`, `MIN_RELATIVE_LABELS_IN_CHUNK = 2`, 1 labelled-sanctions chunk, or a title keyword). `render_md` prints URL, title, office, chunk count, reasons and counts. **It never prints chunk text.** A test asserts that no chunk text reaches the report.

### Why the document is the unit
Same reasoning as [017f](017f-personal-data.md) lesson 1: a list gets sliced by chunking, and a slice with names but no label still identifies people. So the audit groups by `source_url` and a human rules on the whole document.

### Why the report never prints text
Its output gets pasted into chat and into docs. If it printed chunks, the audit for personal data would itself spread personal data. Output is limited to public things: URL, title, office, counts.

## Central lesson: audit and enforcement are tuned in opposite directions
- **Enforcement must avoid false positives.** A wrongly-deleted chunk is real service content users can no longer find. So rule 5 is strict (case-sensitive, `DOB:` AND `POB:`, 3 distinct tokens).
- **An audit must avoid false negatives.** A document the audit misses is never reviewed by anyone. So its thresholds are deliberately low, and it over-flags on purpose.

Evidence of over-flagging: 95 of the 145 are false positives, and that is acceptable. The Police Regulations 2071, Citizenship Regulations 2063 and some directives trip the relative-label threshold of 2 *exactly*, because their form fields include `जन्म मिति` and `बाबुको नाम`. The audit keeps them visible so a human can say "form, keep it". That is also why these signals stay **out of `select()`**: wiring a low-threshold detector into enforcement would delete core service documents.

And why rule 5 failed silently: it was keyed to one label set. A different layout of the same hazard passed straight through, and nothing told us. The 017f memory lesson applies: "0 `PA#######` tokens remain" is a claim about a *pattern*, not about the *hazard*.

## Results (read locally by the planner; nothing copied out)
- **50 documents / 624 chunks are lists of people** (proposal, awaiting the developer): 7 sanctions lists; 22 exam, interview and intern candidate lists; 9 SSF recommended-candidate notices; 9 police and moha staff transfer lists (already a Skip category in CLAUDE.md); and others, such as a scholarship list with phone numbers, a list of individuals with payment amounts, a police seizure log, and selected police-dog adopters.
- **95 false positives:** regulations and directives (form fields), the sanctions directive (policy text), firm shortlists (companies, not people), IRD staff-directory pages (office contact info is a Keep category), and 43 moha navigation-boilerplate pages.
- These verdicts will become `rag/personal_data_reviewed.toml` in 017g-2, matched by `source_url`.

## Alternatives we didn't choose
- **Widen rule 5 directly.** Would act on unreviewed guesses and delete the 95 harmless documents.
- **Redact names with a model or regex.** Redaction must be perfect to be safe, and OCR'd names are not reliably detectable.
- **Print sample chunks so the reviewer can see.** Spreads the data we are trying to contain. The reviewer reads locally.

## Honest limit
The audit only sees what its detectors flag. A list of people with no table shape, no column labels and no telling title would not appear. Treat the 145 as "what these detectors can see", not "all there is".

## Try it yourself
Needs your local `data/processed`.

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python scripts/personal_data_candidates.py --out candidates.md
python scripts/personal_data_candidates.py --format json --out candidates.json
python -m pytest tests/test_selection.py -q
```

Expect the first line of `candidates.md` to say `145 candidate documents, 1801 chunks` with the original data (your recovered copy may differ). Then open it: only URLs, titles, offices and counts. Confirm `select()` is unchanged by running the 017f "Try it yourself" command: still `30451 kept` and `443 personal_data drops`.

## Problems we hit
- A known flaky test, `tests/test_api.py::test_ask_cache_works_from_two_threads`, failed 1 of 3 runs with no code change. It is pre-existing and unrelated to this step.

## What's next
The developer approves (or edits) the verdict list. Then 017g-2 writes `rag/personal_data_reviewed.toml`, makes rule 5 consume it plus the widened sanctions detector, reloads the local index, and reruns the eval on the frozen 017-2 labels. The hosted Neon DB still holds these documents and needs the same reload before step 023.

## Check your understanding
1. Why did rule 5 miss the moha designated-persons PDF?
2. The audit flags 95 harmless documents. Why is that acceptable here but would be a bug in `select()`?
3. A report prints "0 candidates". What can and can't you conclude?

<details>
<summary>Answers</summary>

1. It requires `DOB:` and `POB:` in one chunk. The domestic layout has 354 `DOB:` but zero `POB:` (it uses `Place of Birth:`), so the rule could never fire.
2. In an audit a false positive costs a human a few seconds of review; a false negative means a list is never looked at. In `select()` a false positive deletes real service content from the index.
3. Only that none of these detectors fired. An unlabelled, untabulated, untitled list would still be invisible. Zero matches is a claim about patterns, not about the hazard.

**Reviewer's teaching point:** an audit detector and an enforcement rule are tuned in opposite directions. Enforcement avoids false positives; an audit avoids false negatives. So audit signals are low-threshold counts, kept out of `select()`, with a human ruling on each document.
</details>
