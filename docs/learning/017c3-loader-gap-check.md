# 017c-3 - Teaching the loader that a gap can be legitimate

**Phase:** 1 - **Issue:** n/a - **PR:** n/a - **Date:** 2026-10-21 - Committed straight to `main`

## What we did
The database loader refused to run after [017c-2](017c2-raw-preeti-floor.md), because one of its integrity checks assumed every document's chunks are numbered `0..n-1` with no holes. We made the check aware of which chunks were *deliberately* dropped, so an explained hole passes and an unexplained one still fails. Files: `db/load_chunks.py` and `tests/test_load_chunks.py`.

## Why we did it
017c-2 made selection drop **individual chunks** from sparse Preeti documents (for example a Preeti title page followed by clean text). The next step, reloading the database, stopped with:

```
Phase A FAILED, nothing was written:
  - 8 document(s) whose chunk_index is not exactly 0..n-1: ...
```

Those 8 documents were exactly the sparse ones. Pipeline position: process -> select -> **load** -> search.

## New concepts
- **Invariant.** A statement that is supposed to always be true about your data, such as "each document's `chunk_index` values are `0, 1, 2, ... n-1`". Checking it in code catches bugs early.
- **Hidden assumption.** The reason an invariant holds, when nobody has written the reason down. Here: selection used to be all-or-nothing, so a kept document was always complete. The check was correct, but only *because of* that unnamed fact.
- **Identity vs position.** `chunk_index` looks like a position ("third chunk of this PDF"). But `rag/search.py`, `rag/fuse.py`, the eval reports and the human verdicts in `eval/verdicts/` all use `(source_url, chunk_index)` to mean *which chunk*. Position is something you can recompute. Identity is a promise other data depends on.

## The lesson
When a check suddenly fails after an unrelated change, ask: **is the data broken, or did the check's unstated assumption just stop holding?** Here the corpus was healthy. Chunk 4 was missing because chunk 4 was Preeti.

## The decision: do not renumber
The tempting fix is to renumber survivors back to `0..n-1`, which makes the check pass. That would be silent corruption. A stored verdict saying "(that URL, chunk 5) is a correct answer" would now point at what used to be chunk 6. The point of this reload was to re-measure the eval baseline, so the damage would land exactly where it is hardest to notice. **Once a value identifies a thing, it is no longer free to change, whatever it originally meant.** A gap is simply the truth.

## How it works
- `dropped_indices(decisions)` in `db/load_chunks.py`: walks the result of `select()` and returns `source_url -> {chunk_index, ...}` for every chunk a rule dropped. It uses the same `select()` result that produced `kept`, so the two cannot disagree.
- `verify_chunks(kept, dropped=None)`: per document, sorts kept indices plus dropped indices and requires them to equal `0..n-1`. Explained gap: silent. Unexplained gap, repeated kept index, or a kept index also in the dropped set: fails with "UNEXPLAINED ... a chunk went missing between chunking and loading".
- `phase_a(kept, cache, dropped)` and `main()` pass the dropped set through.

Nothing else needed to change: `document_rows` uses `min(chunk_index)`, the self-match probe selects by `(source_url, chunk_index)`, and the schema only has `UNIQUE (document_id, chunk_index)`.

## Alternatives we didn't choose
- **Renumber:** corrupts identity, above.
- **Relax to "unique and increasing":** passes, but then a chunker that really loses a chunk goes unnoticed. That is the check's whole job.
- **Delete the check:** same loss, more so.

The general move: when an invariant stops holding, you can often give the check the information it was missing and keep its protection.

## Try it yourself
```powershell
.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python -m db.load_chunks --target local --dry-run
python -m pytest tests/test_load_chunks.py -q
```
Expect `Phase A PASS: 30894 chunks, 8495 documents, all vectors cached` (needs your local `data/processed` and vector cache). To call the functions directly:

```python
from pathlib import Path
from rag.embed_run import load_chunks
from rag.selection import select, kept_chunks
from db.load_chunks import dropped_indices, verify_chunks

dec = select(load_chunks(Path("data/processed")))
print(verify_chunks(kept_chunks(dec), dropped=dropped_indices(dec)))   # [] -- no problems
print(verify_chunks(kept_chunks(dec)))   # without the dropped set: the 8 sparse documents fail
```

## Problems we hit
Besides the original failure: the first attempt to mutation-test the guard (break the data on purpose and confirm the check notices) gave a **false alarm**. It deleted an arbitrary chunk. That either removed a single-chunk document entirely, or removed the *last* index, and `0..n-2` is still contiguous, so nothing was detected and the guard looked useless. **A negative result from a test whose shape you have not checked is not evidence.** Deleting a *middle* chunk of a document with at least three chunks does raise `UNEXPLAINED`, and the same gap explained by a drop stays silent.

## Results
8 sparse documents reconstruct `0..n-1` exactly from kept plus dropped, with zero overlap. 5 new tests; suite 1685 passed, 1 skipped, 0 failed; `ruff check` clean.

## What's next
Reload the database with the new selection and re-run the eval, which moves the baseline. That remains the developer's call.

## Check your understanding
1. Why is renumbering the surviving chunks worse than it looks?
2. Why not relax the check to "indices are unique and increasing"?

<details>
<summary>Answers</summary>

1. `(source_url, chunk_index)` identifies a chunk in search, fusion, eval reports and stored verdicts. Renumbering repoints those at different chunks, silently, in the very eval you are trying to re-measure.
2. It would no longer catch a chunker that loses a chunk between chunking and loading. Giving the check the dropped set keeps that protection and still allows explained gaps.
</details>
