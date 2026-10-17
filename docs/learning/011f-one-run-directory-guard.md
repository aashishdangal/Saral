# 011f – One run-directory guard for all nine processing CLIs

**Phase:** 1 · **Issue:** — · **PR:** — (straight to `main`) · **Date:** 2026-10-17

## What we did

Nine processing CLIs took a run directory as their one positional argument, used only its last two
parts (`<domain>/<run>`), and rebuilt their own output path under the configured processed root.
Pointed anywhere else, they silently worked on the *real* run of the same name. There is now one
shared guard, `processing/run_paths.py` → `resolve_out_dir()`, and all nine go through it:
`classify_run`, `extract_run`, `extract_docs_run`, `routing_run`, `unicode_damage_run`,
`preeti_run`, `ocr_run`, `tables_run`, `dedup_run`. Each refuses a directory it would neither read
nor write, with exit 1 and both acceptable paths named.

## Why we did it

The mistake this prevents is quiet, and it already happened. During step 010b a CLI rewrote real
output while the operator believed it was pointed at a scratch copy. Nothing warned, because from
the CLI's point of view nothing was wrong: it had a domain, it had a run name, and it had a
configured root. The path it was *given* simply played no part in the answer.

That was survivable then. It is not survivable now: `data/processed` holds nothing, and processing
this corpus means running all nine CLIs over 18,537 pages and 4,467 documents of which **there is
no second copy**. The crawl took three attempts and roughly nine hours of request time to rebuild
after the drive failure.

`metadata_run.py` already had the guard, added when 010b was fixed. The other nine did not, and
the review's advice was explicit: one shared helper, applied to all nine in a single commit with
one test — not nine separate judgements that can drift apart.

## New concepts

- **Only the tail of the argument is used.** `data/raw/moest.gov.np/2026-10-16T165127Z` contributes
  exactly two facts: the domain and the run name. Everything before them is discarded. This is a
  deliberate convenience — it lets you paste either the raw or the processed path — and it is also
  precisely what makes a wrong path invisible.
- **A guard that names the alternatives.** Refusing is only half of it. The error prints what you
  gave, where the work *would* have happened, and the two paths that would have been accepted, so
  the fix is visible without reading the source.
- **Two roots, independently configured.** `SARAL_RAW_DIR` and `SARAL_PROCESSED_DIR`. CLAUDE.md
  puts raw data on another drive, so neither can be derived from the other — which is why the
  guard takes the raw root as a parameter rather than guessing it from the processed one.

## How it works

- `processing/run_paths.py` → `resolve_out_dir(run_dir, processed, raw=None)`: resolves the
  argument, builds `out_dir` from the processed root plus `<domain>/<run>`, builds `raw_dir` the
  same way from the raw root, and accepts the argument only if it *is* one of those two. Returns
  `out_dir`. Writes nothing and creates nothing.
- Two refusals, deliberately distinct:
  - `out_dir == raw_dir`, or `out_dir` nested inside the argument — the processed root is
    configured as the raw tree, so a step would write inside the crawl. `data/raw` is never
    modified, so this keeps its own louder message, the one eight of the nine already had.
  - the argument is neither path — the 010b case. This is the new one.
- Each CLI calls `resolve_out_dir(run_dir, out_root or processed_root(), raw_root_dir)`. Passing
  `out_root or processed_root()` rather than letting the helper call `processed_root()` keeps each
  module's own `processed_root` reference as the one consulted, which is what the tests monkeypatch.
- `ExtractionError` moved from `extract_run.py` into `run_paths.py`, and `extract_run` re-exports
  it. A path check should not have to import an HTML extractor to report a bad path, and nine
  modules plus nine test files import that name from `extract_run`, so the re-export keeps them
  working. `RunDirError` subclasses it, so every CLI's existing `except ExtractionError` still
  turns a bad path into a clean exit 1 rather than a traceback.
- In `extract_run`, `extract_docs_run` and `dedup_run.main`, the guard was moved **above** the
  settings lookup. Otherwise a wrong path is answered with "no `[sites."x".dedup]` table" — a
  complaint about a domain the operator never meant to name.

## Alternatives we didn't choose

- **Accept only the raw run directory.** Simpler, and it would have broken `dedup_run`, whose own
  docstring offers either path because it reads nothing from the crawl. The guard accepts both and
  the docstring stays true.
- **Derive the raw root as `processed.parent / "raw"`.** It happens to be correct in the repo and
  in every test, and it needs no new parameter — which is what makes it dangerous. CLAUDE.md puts
  raw data on another drive, and there the derivation is silently wrong, which is the same class of
  bug this step exists to remove.
- **An autouse pytest fixture setting `SARAL_RAW_DIR` for the whole suite.** One edit instead of
  about forty. It also mutates the environment of every test invisibly, including the crawler tests
  that manage that variable themselves. The call sites now state the fact they were relying on.
- **Check the directory's contents instead of its location** (e.g. "does it hold a manifest?").
  Fuzzy, and it fails on the exact case that matters: a scratch *copy* of a raw run has a manifest
  and would pass.
- **Nine separate guards.** What the review warned against, and the reason eight CLIs had a check
  that looked right and missed this case.

## Try it yourself

```powershell
.venv\Scripts\Activate.ps1

# The 010b mistake, on every one of the nine. Each exits 1 and writes nothing.
$scratch = "$env:TEMP\scratch-copy\moest.gov.np\2026-10-16T165127Z"
New-Item -ItemType Directory -Force $scratch | Out-Null
foreach ($m in 'classify_run','extract_run','extract_docs_run','routing_run',
               'unicode_damage_run','preeti_run','ocr_run','tables_run','dedup_run') {
    .venv\Scripts\python.exe -m processing.$m $scratch 2>&1 | Select-Object -First 1
    "  $m exit $LASTEXITCODE"
}

# Nothing was created under the real processed root:
Get-ChildItem data\processed -Recurse -ErrorAction SilentlyContinue

.venv\Scripts\python.exe -m pytest tests/test_run_paths.py -q
```

Expect each CLI to print `ERROR: the run directory you gave is …, which this step would neither
read nor write: only its last two parts (moest.gov.np/2026-10-16T165127Z) are used, so the work
would happen in … instead -- on data you did not name.` and exit 1, `data\processed` to stay empty,
and 14 tests to pass.

## Problems we hit

**Eight of the nine already had a guard, and it was the wrong one.** They checked
`out_dir == run_dir or run_dir in out_dir.parents` — "would I write inside the directory I was
given?" That catches a misconfigured root and misses a scratch copy entirely, because a scratch
copy is not where the output goes. Finding this took reading all nine rather than trusting that a
check named "refusing to write inside the raw run directory" covered the case. `classify_run` and
`dedup_run` had no check at all, and `classify_run` is the *first* step — the one whose paths every
later step inherits.

**The guard broke 98 tests, and that was the honest cost.** Every CLI test built its run under
`tmp_path / "raw"` while the real raw root was the repo's, so the guard correctly refused. Adding
`raw_root_dir=` to about forty call sites is diff noise, but the alternative was a guess at the raw
root, which is the bug class being removed. A test that calls `main()` instead of `run()` needed
`SARAL_RAW_DIR` in the environment too, since `main()` takes no roots.

**One test is not about a single CLI.** `test_all_nine_clis_take_raw_root_dir_and_go_through_the_guard`
reads each `run()` with `inspect.getsource` and asserts the old arithmetic (`processed_root()) /`)
is gone and `resolve_out_dir(` is present. The point of the chore was uniformity, so uniformity is
what is pinned; a tenth CLI added without the guard fails this test rather than being discovered
by rewriting real output.

## What's next

**012, chunking** — the first step that needs the corpus rather than the crawler. The two things
that came before it are now done: this guard, and the launcher work in
[011e](011e-continuing-a-killed-crawl.md). The remaining open question is the **depth limit**,
which is the one coverage gap that is our own setting rather than a site's: it cut 533 URLs on
`dofe`, 172 on `ird` and 134 on `moest`.

## Check your understanding

1. A CLI is given `C:\tmp\copy\moest.gov.np\2026-10-16T165127Z`. Before this step, which files did
   it read, and which did it write?
2. Why does the guard accept *two* different directories instead of insisting on one?
3. Why was `ExtractionError` moved to a new module instead of leaving it where it was?

<details>
<summary>Answers</summary>

1. It read nothing from the path given — only `moest.gov.np` and `2026-10-16T165127Z` were taken
   from it. It then read its inputs from, and wrote its outputs to,
   `data/processed/moest.gov.np/2026-10-16T165127Z`: the real run. The scratch copy was never
   touched, and nothing said so. That is what happened during 010b.
2. Because the nine steps do not all read the same tree. The steps that read the crawl (006, 007a,
   007b) are given the raw run directory; the steps that read only derived files — 010a most
   clearly — may be given either, and `dedup_run`'s docstring says so. Insisting on one would have
   made the guard wrong for some steps, which is how a guard gets removed instead of fixed.
3. To avoid a circular import. The guard lives beside `processed_root()`, which `extract_run`
   imports; if the guard raised a class defined in `extract_run`, the two modules would import each
   other. Moving the error to a leaf module both breaks the cycle and puts it where it belongs —
   every step raises it, so it should not live in the HTML extractor. `extract_run` re-exports it
   so the eighteen existing imports keep working.
</details>
