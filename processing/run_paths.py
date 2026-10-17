r"""Where one processing step reads and writes, and the guard that keeps the answer honest.

    data\raw\<domain>\<run>        the crawl, never modified
    data\processed\<domain>\<run>  everything the pipeline derives from it

THE SHAPE OF THE MISTAKE THIS PREVENTS. Every processing CLI takes a run directory as its one
positional argument, but uses only the LAST TWO PARTS of it -- `<domain>/<run>` -- and rebuilds
its own output path under the configured processed root. So a path that points anywhere else is
neither read nor written: the step silently works on the REAL run of the same name instead, and
says nothing. During step 010b a CLI rewrote real output while the operator believed it was
pointed at a scratch copy. There is no second copy of this corpus.

Only two directories can be meant by that argument:

  * the RAW run directory -- what the steps that read the crawl are given (006, 007a, 007b);
  * the PROCESSED run directory -- what the steps that read only derived files may be given
    (010a's own docstring offers both, since it reads nothing from the crawl).

Anything else is a mistake worth stopping for, and `resolve_out_dir` stops for it, naming both
acceptable paths rather than guessing which was meant.

One case looks similar and is a different fault: the processed root CONFIGURED to be the raw
tree, so that a step would write its output inside `data/raw`. That is refused separately and
more loudly, because `data/raw` is never modified (CLAUDE.md).

`ExtractionError` lives here rather than in `extract_run.py` because it is raised by every step,
including this guard, and a path check must not have to import an HTML extractor to report a bad
path. `processing/extract_run.py` re-exports it, so the many `from processing.extract_run import
ExtractionError` lines elsewhere keep working.
"""

from __future__ import annotations

import os
from pathlib import Path

from crawler.pipelines import raw_root


class ExtractionError(RuntimeError):
    """The inputs do not reconcile or the settings do not fit; nothing should be trusted."""


class RunDirError(ExtractionError):
    """The run directory argument names a place this step would neither read nor write.

    An ExtractionError, so every CLI's existing `except ExtractionError` still turns it into a
    clean exit 1 rather than a traceback, and a caller that wants to tell this apart from a bad
    input file still can.
    """


def processed_root() -> Path:
    configured = os.getenv("SARAL_PROCESSED_DIR")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / "data" / "processed"


def resolve_out_dir(run_dir: Path, processed: Path, raw: Path | None = None) -> Path:
    """Return where this step writes, having checked that `run_dir` is a run it works on.

    `processed` is the processed root the caller will use -- each CLI passes
    `out_root or processed_root()` so that its own module-level `processed_root` is the one
    consulted, which is what the tests monkeypatch. `raw` defaults to the configured raw root;
    it is a parameter because CLAUDE.md puts raw data on another drive, so the two roots are
    independent and neither can be derived from the other.

    Raises RunDirError, and writes and creates nothing.
    """
    run_dir = run_dir.resolve()
    domain, run_name = run_dir.parent.name, run_dir.name
    out_dir = (Path(processed).resolve() / domain / run_name).resolve()
    raw_dir = (
        (Path(raw) if raw is not None else raw_root()).resolve() / domain / run_name
    ).resolve()

    # The loud case first: output would land in the crawl itself. Reached when the processed root
    # is configured as the raw tree, so out_dir and the raw run are one directory.
    if out_dir == raw_dir or run_dir in out_dir.parents:
        raise RunDirError(f"refusing to write inside the raw run directory: {out_dir}")

    if run_dir not in (raw_dir, out_dir):
        raise RunDirError(
            f"the run directory you gave is {run_dir}, which this step would neither read nor "
            f"write: only its last two parts ({domain}/{run_name}) are used, so the work would "
            f"happen in {out_dir} instead -- on data you did not name. Pass {raw_dir} (the crawl) "
            f"or {out_dir} (the derived files), or point SARAL_RAW_DIR / SARAL_PROCESSED_DIR at "
            f"the trees you mean."
        )
    return out_dir
