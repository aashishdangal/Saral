# 017f – Keeping other people's personal data out of the index

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this step changes what gets *selected for the index*. It does not change the prompt or the answer code. The git-history half of 017f (four committed eval reports that carry the same data) is **not done here**. It is handled separately and is the developer's decision.

## What we did
We added a fifth selection rule to `rag/selection.py`, `document_personal_data` (rule name `RULE_PERSONAL_DATA = "personal_data"`). It finds documents that are rosters of named individuals (passport lists) or sanctions lists, and removes **every chunk of those documents** from the index. It cut 69 documents and 443 chunks. The index went from 30,894 to 30,451 chunks and the database from 363.3 to 357.7 MB, and `db.check_db` is clean.

## Why we did it
[016c](016c-answer-quality.md) judged the answers to the 21 eval questions and found that q10's rank-1 retrieved chunk was a roster: name, gender, passport number, father's name for real people. CLAUDE.md says "never send personal data to the LLM" (Nepal's Individual Privacy Act, 2075) and notes that free-tier providers may use inputs to improve their models. The 016b live run had already sent one such chunk to Gemini's free tier. Pipeline position: crawl -> process -> **what reaches the index** -> embed -> retrieve -> answer. The cheapest place to stop personal data is before it is ever indexed, because then no later stage can leak it.

## New concepts
- **Personal data (third-party).** Information that identifies a specific private person who is not the user asking. Example: a table row `Ram Bahadur Thapa | M | PA1234567 | father: Hari Thapa`. A roster published by a government office is still someone's passport number.
- **Unit of removal.** The thing a filter deletes: a chunk, or the whole document the chunk came from. Choosing it is a design decision, not a detail (lesson 1 below).
- **Distinct tokens vs occurrence count.** `["PA1234567", "PA1234567", "PA1234567"]` is one distinct token seen three times. In Python, `len(set(tokens))` counts distinct; `len(tokens)` counts occurrences.
- **Precision.** Of everything a rule flags, how much really is what you meant to flag. A rule can catch all the bad chunks and still be bad if it also catches good ones.
- **Sanctions list.** A published list of people or groups under international restrictions (for example a UN list). Entries have lines like `DOB: 12 Mar 1970` (date of birth) and `POB: Kabul` (place of birth).

## How it works
All in `rag/selection.py`, applied last, after rule 4 (raw Preeti), keyed on `source_url`:
- `PASSPORT_TOKEN = re.compile(r"PA\d{7}")`: a Nepali passport number is `PA` plus seven digits.
- `document_roster(chunks)`: a document is a **roster** if any one chunk holds `MIN_ROSTER_TOKENS = 3` or more **distinct** passport tokens. Measured: 64 documents.
- `document_sanctions(chunks)`: a document is a **sanctions list** if any one chunk contains both `DOB:` and `POB:` (`SANCTIONS_MARKERS`), case-sensitive. Measured: 5 documents.
- `document_personal_data(chunks)`: the union of the two sets.
- `select()` ends by collecting those URLs from the chunks that survived rules 1-4, then marks **every** surviving chunk of each such URL as dropped with `RULE_PERSONAL_DATA`. Chunks already dropped by an earlier rule keep their original reason.
- It overrides a damage hold and a `keep` verdict from [017a](017a-corpus-cleanup.md). Those are rulings about *damage*, not privacy, so there is no escape hatch.
- `rag/embed_run.py` -> `_print_selection()`: prints a `dropped, personal data:` line so the report adds up (lesson 2).

### Lesson 1: decide the unit of removal first
The obvious rule is chunk-level: drop any chunk that contains passport numbers. That would drop about 240 chunks. But a roster is long, and chunking cuts it into slices. A slice might list names and parents' names with no passport number in view. That slice identifies people just as well, and a chunk-level rule would keep exactly those. So the rule is *triggered* by a chunk but *removes by document*, which costs 443 chunks rather than 240. When a filter protects people, a few hundred extra chunks is a fair price, and here it cost nothing in retrieval (see Results).

Compare [017c-2](017c2-raw-preeti-floor.md), where the opposite choice was right: sparse Preeti documents lose only the bad chunks, because the clean chunks are verifiably clean. A clean-looking roster slice is not verifiably safe.

### Lesson 2: a "the report must add up" test
The first implementation passed every test in `tests/test_selection.py` but forgot to add rule 5 to `_print_selection`, so the printed subtotals no longer summed to the kept count. This is the **third** time a new rule went missing from the printed summary: 017c-2 did the same and left subtotals 413 short. The logic was right; the bookkeeping was broken.

What caught it: `test_selection_report_subtotals_add_up_to_kept` builds its expectations from every `RULE_*` constant found in `vars(selection)`. Add a rule, forget the report line, and the test fails without anyone remembering to update a list. A hand-written list of rules would have been forgotten too. **Green logic and broken bookkeeping is a real failure mode**, so test the totals, and derive the expected set from the code rather than from memory.

### Lesson 3: precision is a choice
The sanctions detector was sized before it shipped. A loose version (`DOB:` or `POB:` or `a.k.a.`, case-insensitive) matched 190 chunks in 14 documents and swept up ordinary prose containing "a.k.a.". The shipped version, case-sensitive `DOB:` **and** `POB:`, matched 36 chunks in 5 documents and reproduced the figure already recorded in PROGRESS. Measure a pattern before acting on it, as in [017c-1](017c1-raw-preeti-audit.md). The code comment says not to add `re.IGNORECASE`.

### Lesson 4: an unpinned edge in the regex
`PA\d{7}` has no trailing boundary. The string `PA12345678` (eight digits) matches as `PA1234567`. Eight-digit numbers that share their first seven digits collapse into **one** distinct token, so three of them would not reach the threshold of 3. Today's corpus is entirely seven-digit, so nothing is missed. But if the passport format ever changes, this fails silently. A test pins the current behaviour so a change has to be deliberate.

## Recorded developer decisions (2026-10-22)
- **The 8 documents with only 1-2 passport tokens are deliberately kept.** The 3-distinct-token threshold is what spares them. The residual risk, stated plainly: one or two passport numbers can still be one real person's record. The developer accepted that rather than widen the rule.
- **All of 017f was done as one step**, exceeding CLAUDE.md's ~5 files / ~200 lines guidance at the developer's request, as 016c also did.

## Results
- Cut exactly 69 documents (64 roster + 5 sanctions) and 443 chunks. After reload: 0 roster chunks and 0 strict-rule sanctions chunks remain.
- **Retrieval cost: zero.** The smoke set's top-5 source URLs are byte-identical before and after, and none of the 54 documents it retrieves was quarantined. Unlike 017a there was no accuracy-versus-coverage trade to weigh: a roster cannot answer a service question.
- Suite 1904 passed, 1 skipped. `ruff` is clean apart from a pre-existing `BLE001` in `processing/extract_docs_run.py`. Review verdict: APPROVE, no must-fix.

## An honest loose end: the original sighting was not reproduced
The planner could **not** reproduce 016c's observation that q10's rank-1 chunk was a roster. `eval/reports/016b-answers.jsonl` records only *cited* sources, and q10 abstained, so it has none. The 016c worksheet records structured source lines only for the 11 served claims. Neither artifact keeps the full top-5 for an abstention. So a privacy problem in a chunk that was retrieved but not cited is currently **un-auditable after the fact**. That is a tooling gap for step 017 to close. The fix was verified by other means (0 rosters remain in the index), not by reproducing the original finding. Say that out loud when you describe this step.

## Alternatives we didn't choose
- **Chunk-level removal:** keeps the name-only slices (lesson 1).
- **Loose sanctions detector:** 190 chunks, 14 documents, prose over-matched (lesson 3).
- **Redact the passport numbers and keep the text:** names and parents' names would still identify people, and redaction has to be perfect to be safe.
- **Allow a review override, as damage has:** rejected; there is no legitimate reason to keep personal data in.
- **Lower the threshold to 1 token:** would catch the 8 kept documents, but the developer chose the narrower rule.

## Try it yourself
From the repo root (needs the crawled data under `data/processed`; your local copy may differ after the drive-failure recovery):

```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -c "from pathlib import Path; from rag.embed_run import load_chunks; from rag.selection import select, kept_chunks, RULE_PERSONAL_DATA; dec = select(load_chunks(Path('data/processed'))); print(len(kept_chunks(dec)), 'kept'); print(sum(1 for d in dec if not d.kept and d.rule == RULE_PERSONAL_DATA), 'personal_data drops')"
python -m pytest tests/test_selection.py -q
python -c "import re; p = re.compile(r'PA\d{7}'); print(p.findall('PA12345671 PA12345672 PA12345673'))"
```

Expect `30451 kept` and `443 personal_data drops` with the original data. The last line prints three identical `PA1234567` matches, so the set has size 1: the edge from lesson 4.

## Problems we hit
- The first implementation omitted rule 5 from the printed summary while every logic test passed (lesson 2).
- The original q10 observation could not be reproduced (loose end above).

## What's next
Step 017 should preserve the full top-5 for abstentions so retrieval-time privacy problems can be audited. The git-history clean-up of the four committed eval reports remains the developer's decision. Reloading and re-evaluating the live index stays the developer's call.

## Check your understanding
1. Why does the rule remove a whole document when only some chunks contain a passport number?
2. Why did the first implementation pass its tests while the printed report was wrong, and what makes the new test catch this for future rules?
3. Three eight-digit numbers `PA12345671`, `PA12345672`, `PA12345673` appear in one chunk. Is the document dropped, and why?

<details>
<summary>Answers</summary>

1. Chunking slices a roster; some slices hold names and parents' names but no passport number. They identify people equally well, and a chunk-level rule would keep them. It costs 443 chunks instead of 240.
2. The tests checked which chunks were kept, not that the printed subtotals sum to the kept count. The new test builds its expected rules from every `RULE_*` constant in `vars(selection)`, so adding a rule without a report line fails automatically.
3. No. With no trailing boundary all three match as `PA1234567`, which is one distinct token, below the threshold of 3. Today's corpus has only seven-digit numbers, so nothing is missed, and a test pins this.

**Reviewer's teaching point:** when a filter protects people, decide the unit of removal first: remove the document, not just the matching chunks. And make the report prove its own bookkeeping: derive the expected rule list from the code so a forgotten line fails a test instead of relying on memory.
</details>
